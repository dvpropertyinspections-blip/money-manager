#!/usr/bin/env python3
"""Money manager on your own server.

The app in ../app was written to run inside claude.ai and asks for what it needs with window.claude.use(name). Here
claude-shim.js answers those requests in the browser, and this program does the work behind it: records in SQLite,
receipts on disk, one owner with a password, live updates between devices, a backup every night, and (only if there is
a key) questions to Google Gemini. It needs nothing but Python itself.

  server.py            run
  server.py setup-link a link, good once and for 7 days, to choose the password
  server.py backup     make a backup now
  server.py backups    list the backups
  server.py restore X  put backup X back (stop the app first; what is there now is kept beside it)
  server.py health     used by Docker
"""
import base64
import datetime as dt
import hashlib
import hmac
import html
import http.client
import json
import os
import re
import secrets
import shutil
import signal
import socketserver
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, unquote, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
env = lambda k, d: os.environ.get(k) or d
APP, DATA, BACKUPS = env("APP_DIR", os.path.join(HERE, "../app")), env("DATA_DIR", "/data"), env("BACKUP_DIR", "/backups")
PORT, ADDRESS, KEY_FILE = int(env("LISTEN_PORT", "8000")), env("ADDRESS", "http://localhost:8000").rstrip("/"), env("GEMINI_KEY_FILE", "/run/secrets/gemini")
BACKUP_AT, KEEP_DAYS = env("BACKUP_AT", "02:15"), max(1, int(env("KEEP_DAYS", "30")))
AI_URL, AI_DAY = env("AI_URL", "https://generativelanguage.googleapis.com"), int(env("AI_REQUESTS_A_DAY", "300"))
MARK = ".money-manager-backups"  # shows that the backup folder is really there, and not an empty one because a drive is missing
DAYS, MAX_DOC, MAX_FILE, MIN_FREE = 90, 1024 * 1024, 64 * 1024 * 1024, 512 * 1024 * 1024
SEGMENT, BLOB, NAME = re.compile(r"[A-Za-z0-9_\-.~:@+]{1,200}"), re.compile(r"[a-f0-9]{32}"), re.compile(r"\d{4}-\d\d-\d\d(_\d{6})?")
say = lambda *a: print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


class Problem(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


# ---------- records ----------
def check_path(path, odd):
    p = path.split("/")
    if len(path) > 600 or len(p) % 2 != odd or p[0] != "books" or len(p) > 4 or any(not SEGMENT.fullmatch(x) or x in (".", "..") for x in p):
        raise Problem("invalid_argument", "bad path")
    return path


def sniff(b):
    """What a receipt really is, whatever the browser called it. Nothing else is kept."""
    if b[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "image/webp"
    if b[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if b[4:8] == b"ftyp" and b[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"heim", b"heis", b"hevc", b"avif"):
        return "image/avif" if b[8:12] == b"avif" else "image/heic"
    if b[:5] == b"%PDF-":
        return "application/pdf"
    raise Problem("invalid_argument", "Only photos and PDF files can be kept", 415)


class Store:
    def __init__(self):
        self.files = os.path.join(DATA, "receipts")
        os.makedirs(self.files, exist_ok=True)
        for f in os.listdir(self.files):  # an upload that was cut off
            if f.startswith("."):
                os.unlink(os.path.join(self.files, f))
        self.cond, self.log = threading.Condition(), deque(maxlen=20000)
        self.db = sqlite3.connect(os.path.join(DATA, "money.db"), check_same_thread=False, isolation_level=None, timeout=20)
        self.db.executescript("""
            PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;
            CREATE TABLE IF NOT EXISTS docs(path TEXT PRIMARY KEY, col TEXT NOT NULL, data TEXT NOT NULL, seq INTEGER NOT NULL, updated REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS docs_col ON docs(col);
            CREATE TABLE IF NOT EXISTS files(id TEXT PRIMARY KEY, type TEXT NOT NULL, size INTEGER NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT NOT NULL);
        """)
        r = self.db.execute("SELECT v FROM meta WHERE k='seq'").fetchone()
        self.seq = self.floor = int(r[0]) if r else 0

    def room(self):
        if shutil.disk_usage(DATA).free < MIN_FREE:
            raise Problem("quota_exceeded", "The drive is full", 507)

    def collection(self, col):
        with self.cond:
            rows = self.db.execute("SELECT path, data, seq FROM docs WHERE col=? ORDER BY path", (col,)).fetchall()
            return {"seq": self.seq, "docs": [{"id": p.rsplit("/", 1)[1], "seq": s, "data": json.loads(d)} for p, d, s in rows]}

    def write(self, path, data, patch=False):
        """data=None deletes."""
        if data is not None and not isinstance(data, dict):
            raise Problem("invalid_argument", "a record must be an object")
        with self.cond:
            if patch:
                row = self.db.execute("SELECT data FROM docs WHERE path=?", (path,)).fetchone()
                if not row:
                    raise Problem("invalid_argument", "no such record", 404)
                data = {**json.loads(row[0]), **data}
            text = None if data is None else json.dumps(data, separators=(",", ":"), ensure_ascii=False)
            if text is not None:
                if len(text.encode()) > MAX_DOC:
                    raise Problem("invalid_argument", "that record is too large", 413)
                self.room()
            seq = self.seq + 1
            self.db.execute("BEGIN IMMEDIATE")
            try:
                if text is None:
                    self.db.execute("DELETE FROM docs WHERE path=?", (path,))
                else:
                    self.db.execute("INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?)", (path, path.rsplit("/", 1)[0], text, seq, time.time()))
                self.db.execute("INSERT OR REPLACE INTO meta VALUES('seq',?)", (str(seq),))
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            self.seq = seq
            if len(self.log) == self.log.maxlen:
                self.floor = self.log[0][0]
            self.log.append((seq, path))
            self.cond.notify_all()
            return {"seq": seq, "data": data}

    def wait(self, since, timeout=25):
        """Answers as soon as something changed on another device."""
        end = time.monotonic() + timeout
        with self.cond:
            while self.seq == since and not STOP.is_set() and (left := end - time.monotonic()) > 0:
                self.cond.wait(min(left, 5))
            if since < self.floor or since > self.seq:
                return {"seq": self.seq, "all": True}
            out = []
            for path in {p for s, p in self.log if s > since}:
                r = self.db.execute("SELECT data, seq FROM docs WHERE path=?", (path,)).fetchone()
                out.append({"p": path, "seq": r[1] if r else self.seq, "data": json.loads(r[0]) if r else None})
            return {"seq": self.seq, "docs": out}

    def add_file(self, stream, size):
        if not 0 < size <= MAX_FILE:
            raise Problem("too_large", "That file is too big (64 MB limit)", 413)
        self.room()
        fid = secrets.token_hex(16)
        tmp, first, left = os.path.join(self.files, "." + fid), b"", size
        try:
            with open(tmp, "xb") as f:
                while left:
                    b = stream.read(min(left, 1 << 16))
                    if not b:
                        raise Problem("invalid_argument", "the upload was cut off")
                    first, left = first or b, left - len(b)
                    f.write(b)
                f.flush()
                os.fsync(f.fileno())
            kind = sniff(first)
            os.replace(tmp, os.path.join(self.files, fid))
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
        with self.cond:
            self.db.execute("INSERT INTO files VALUES(?,?,?,?)", (fid, kind, size, time.time()))
        return {"id": fid, "url": "/_blob/" + fid}

    def file(self, fid):
        with self.cond:
            r = self.db.execute("SELECT type, size FROM files WHERE id=?", (fid,)).fetchone() if BLOB.fullmatch(fid) else None
        if not r:
            raise Problem("invalid_argument", "not found", 404)
        return os.path.join(self.files, fid), r[0], r[1]

    def drop_file(self, fid):
        path = self.file(fid)[0]
        with self.cond:
            self.db.execute("DELETE FROM files WHERE id=?", (fid,))
        if os.path.exists(path):
            os.unlink(path)


# ---------- the owner's password ---------- in a file of its own, so it is never part of a backup
class Auth:
    def __init__(self):
        self.lock, self.slow, self.tries = threading.RLock(), threading.BoundedSemaphore(2), {}
        self.db = sqlite3.connect(os.path.join(DATA, "auth.db"), check_same_thread=False, isolation_level=None, timeout=20)
        self.db.executescript("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT NOT NULL); CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, seen REAL NOT NULL);")
        os.chmod(os.path.join(DATA, "auth.db"), 0o600)

    def get(self, k):
        with self.lock:  # one at a time: two sign-ins at the same moment must not share one answer
            r = self.db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r[0] if r else None

    put = lambda s, k, v: s.db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, v)) if v is not None else s.db.execute("DELETE FROM meta WHERE k=?", (k,))
    digest = staticmethod(lambda t: hashlib.sha256(t.encode()).hexdigest())
    stretch = staticmethod(lambda p, salt: hashlib.scrypt(p.encode(), salt=salt, n=2 ** 15, r=8, p=1, maxmem=64 * 1024 * 1024))

    def link(self):
        code = secrets.token_urlsafe(24)
        with self.lock:
            self.put("setup", f"{self.digest(code)}:{int(time.time()) + 7 * 86400}")
        return f"{ADDRESS}/setup?code={code}"

    def setup_ok(self, code):
        with self.lock:
            kept, until = ((self.get("setup") or ":0").split(":") + ["0"])[:2]
        return bool(kept) and time.time() < int(until) and hmac.compare_digest(kept, self.digest(code))

    def choose(self, code, password):
        if not 8 <= len(password) <= 200:
            raise Problem("refused", "The password needs at least 8 characters.", 422)
        salt = secrets.token_bytes(16)
        with self.slow:
            kept = f"{salt.hex()}:{self.stretch(password, salt).hex()}"
        with self.lock:
            if not self.setup_ok(code):
                raise Problem("refused", "This link has already been used, or is too old.", 403)
            self.put("password", kept)
            self.put("setup", None)
            self.db.execute("DELETE FROM sessions")  # every device signs in again

    def check(self, password, ip):
        """True or False, or None after too many wrong tries (8 for one device and 40 in all, in 15 minutes)."""
        now, kept = time.time(), self.get("password")
        with self.lock:
            self.tries = {k: [t for t in v if t > now - 900] for k, v in self.tries.items()}
            if len(self.tries.get(ip, ())) >= 8 or sum(map(len, self.tries.values())) >= 40:
                return None
            self.tries.setdefault(ip, []).append(now)  # counted before the slow part, so many at once do not slip through
        if not kept:
            return False
        salt, want = kept.split(":")
        with self.slow:
            good = hmac.compare_digest(self.stretch(password[:200], bytes.fromhex(salt)), bytes.fromhex(want))
        if good:
            with self.lock:
                self.tries.pop(ip, None)
        return good

    def start(self):
        t = secrets.token_urlsafe(32)
        with self.lock:
            self.db.execute("DELETE FROM sessions WHERE seen<?", (time.time() - DAYS * 86400,))
            self.db.execute("INSERT INTO sessions VALUES(?,?)", (self.digest(t), time.time()))
        return t

    def who(self, token):
        if not token:
            return False
        d, now = self.digest(token), time.time()
        with self.lock:
            r = self.db.execute("SELECT seen FROM sessions WHERE token=?", (d,)).fetchone()
            if not r or r[0] < now - DAYS * 86400:
                return False
            if r[0] < now - 86400:
                self.db.execute("UPDATE sessions SET seen=? WHERE token=?", (now, d))
        return True

    def end(self, token):
        with self.lock:
            self.db.execute("DELETE FROM sessions WHERE token=?", (self.digest(token or ""),))


# ---------- backups ---------- every backup is a complete folder: money.db, receipts/ and info.json
def backups():
    try:
        return sorted(d for d in os.listdir(BACKUPS) if NAME.fullmatch(d) and os.path.isfile(os.path.join(BACKUPS, d, "info.json")))
    except OSError:
        return []


def backup(name=None):
    if not os.path.exists(os.path.join(BACKUPS, MARK)):
        raise Problem("no_drive", f"the backup folder is not there (no {MARK} in it)")
    name = name or time.strftime("%Y-%m-%d_%H%M%S")
    final, part = os.path.join(BACKUPS, name), os.path.join(BACKUPS, ".part-" + name)
    shutil.rmtree(part, ignore_errors=True)
    os.makedirs(os.path.join(part, "receipts"))
    try:
        a, b = sqlite3.connect(f"file:{DATA}/money.db?mode=ro", uri=True, timeout=30), sqlite3.connect(os.path.join(part, "money.db"))
        a.backup(b)  # a clean copy, also while the app is being used
        a.close()
        b.execute("PRAGMA journal_mode=DELETE")
        if b.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise Problem("broken", "the copy of the database is not in order")
        docs, files, missing, old = b.execute("SELECT count(*) FROM docs").fetchone()[0], b.execute("SELECT id, size FROM files").fetchall(), 0, backups()
        b.close()
        for fid, size in files:
            src, dst, before = os.path.join(DATA, "receipts", fid), os.path.join(part, "receipts", fid), os.path.join(BACKUPS, old[-1], "receipts", fid) if old else ""
            try:  # receipts never change, so one that is in the last backup takes no extra room
                if before and os.path.isfile(before) and os.path.getsize(before) == size:
                    os.link(before, dst)
                else:
                    shutil.copyfile(src, dst)
            except FileNotFoundError:
                missing += 1  # deleted in this very moment
        with open(os.path.join(part, "info.json"), "w") as f:
            json.dump({"made": time.strftime("%Y-%m-%d %H:%M:%S"), "records": docs, "receipts": len(files) - missing, "missing": missing}, f)
        for r, _, fs in os.walk(part):
            for x in fs:
                fd = os.open(os.path.join(r, x), os.O_RDONLY)
                os.fsync(fd)
                os.close(fd)
        shutil.rmtree(final, ignore_errors=True)
        os.rename(part, final)
    except BaseException:
        shutil.rmtree(part, ignore_errors=True)
        raise
    limit, L = (dt.date.today() - dt.timedelta(KEEP_DAYS)).isoformat(), backups()
    for d in L[:-3]:  # if the backups ever stop, the last three stay whatever their age
        if d[:10] < limit:
            shutil.rmtree(os.path.join(BACKUPS, d))
    say("backup", name, docs, "records", len(files) - missing, "receipts")
    return name


def restore(name):
    src = os.path.join(BACKUPS, name)
    if not NAME.fullmatch(name) or name not in backups():
        sys.exit(f"There is no backup called {name}. These are there:\n  " + "\n  ".join(backups() or ["none"]))
    b = sqlite3.connect(f"file:{src}/money.db?mode=ro", uri=True)
    if b.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        sys.exit("That backup is damaged. Nothing was changed. Try an older one.")
    b.close()
    keep = os.path.join(DATA, "before-restore-" + time.strftime("%Y-%m-%d_%H%M%S"))
    os.makedirs(keep)
    for f in ("money.db", "money.db-wal", "money.db-shm", "receipts"):
        if os.path.exists(os.path.join(DATA, f)):
            os.rename(os.path.join(DATA, f), os.path.join(keep, f))
    shutil.copyfile(os.path.join(src, "money.db"), os.path.join(DATA, "money.db"))
    shutil.copytree(os.path.join(src, "receipts"), os.path.join(DATA, "receipts"))
    d = sqlite3.connect(os.path.join(DATA, "money.db"))  # a higher number than any device knows, so they all load everything again
    r = d.execute("SELECT v FROM meta WHERE k='seq'").fetchone()
    d.execute("INSERT OR REPLACE INTO meta VALUES('seq',?)", (str(max(int(r[0]) if r else 0, int(time.time()))),))
    d.commit()
    d.close()
    with open(os.path.join(src, "info.json")) as f:
        i = json.load(f)
    print(f"Put back: the backup of {i['made']} with {i['records']} records and {i['receipts']} receipts.\nWhat was there before is kept in {os.path.basename(keep)} inside the data folder.")


def nightly():
    """Every night at BACKUP_AT, and soon after a start if the last one is more than a day old."""
    began, told = time.time(), 0
    while not STOP.wait(30):
        try:
            L, now = backups(), dt.datetime.now()
            h, m = map(int, BACKUP_AT.split(":"))
            due = now.replace(hour=h, minute=m, second=0, microsecond=0)
            due = due if due <= now else due - dt.timedelta(1)
            done = any(not d[10:] and d >= due.date().isoformat() for d in L)
            if done or time.time() - began < 60:
                continue
            if not os.path.exists(os.path.join(BACKUPS, MARK)):
                if time.time() - told > 6 * 3600:
                    told = time.time()
                    say("NO BACKUP: the backup folder is not there. Is the drive connected?")
                    note = os.path.join(DATA, ".waited-for-drive")
                    if not os.path.exists(note) or time.time() - os.path.getmtime(note) > 6 * 3600:  # once: Docker starts the app again and then sees a drive that came late
                        open(note, "w").close()
                        os._exit(75)
                continue
            backup(due.date().isoformat())
        except Exception as e:  # noqa: BLE001 - try again tomorrow night at the latest, and say so on the Setup page
            BAD["backup"] = f"{type(e).__name__}: {e}"
            say("backup failed:", BAD["backup"])
            STOP.wait(1800)
        else:
            BAD.pop("backup", None)


# ---------- the AI (Google Gemini) ---------- the next model is tried when one is busy or used up
MODELS = {"read": ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-helium"], "quick": ["gemini-3.5-flash-lite", "gemini-helium", "gemini-3.8-flash"], "think": ["gemini-helium", "gemini-3.5-flash-lite", "gemini-3.8-flash"]}
PATIENCE, ANY = {"read": 40, "quick": 45, "think": 25}, {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False}
if env("AI_MODELS", ""):  # for a day when these names are no longer used
    MODELS = dict.fromkeys(MODELS, [m.strip() for m in env("AI_MODELS", "").split(",") if m.strip()])


def ai_key():
    try:
        with open(KEY_FILE) as f:
            t = f.read(4000).strip()
        k = json.loads(t).get("key", "") if t.startswith("{") else t
        return k if re.fullmatch(r"[A-Za-z0-9._\-]{20,300}", k) else None
    except (OSError, ValueError, AttributeError):
        return None


def ai_ask(b):
    kind, text, images = b.get("kind"), b.get("text"), b.get("images") or []
    if kind not in MODELS or not isinstance(text, str) or len(text) > 600000 or not isinstance(images, list) or len(images) > 6 or not all(isinstance(x, dict) and x.get("type") in ("image/jpeg", "image/png", "image/webp") and isinstance(x.get("data"), str) for x in images):
        raise Problem("invalid_argument", "That could not be sent to the AI")
    key = ai_key()
    if not key:
        raise Problem("not_granted", "The AI is not switched on", 403)
    with AI_LOCK:
        now = time.time()
        while AI_LOG and AI_LOG[0] < now - 86400:
            AI_LOG.popleft()
        if len(AI_LOG) >= AI_DAY:
            raise Problem("rate_limited", "The AI has reached today's limit", 429)
        AI_LOG.append(now)
    parts = [{"type": "image", "data": x["data"], "mime_type": x["type"]} for x in images] + [{"type": "text", "text": text}]
    end = time.time() + 150
    order, busy = sorted(MODELS[kind], key=lambda m: AI_TIRED.get(m, 0) > time.time()), False  # one that was overloaded a moment ago comes last
    with AI_SLOTS:
        for turn, model in enumerate(order * 4):  # overload often lasts only seconds, so ask all of them again after a short wait
            if turn and turn % len(order) == 0:
                if not busy or end - time.time() < 25:
                    break
                time.sleep(min(4 * turn // len(order), 12))
                busy = False
            start = time.time()
            if end - start < 10:
                break
            try:
                q = urllib.request.Request(AI_URL + "/v1beta/interactions", json.dumps({
                    "model": model, "store": False, "system_instruction": str(b.get("system") or "You help with the bookkeeping of one person or a small business in Canada."), "input": parts,
                    "response_format": {"type": "text", "mime_type": "application/json", "schema": b.get("schema") if isinstance(b.get("schema"), dict) else ANY}, "generation_config": {"thinking_level": "low"}}).encode(),
                    {"x-goog-api-key": key, "Api-Revision": "2026-05-20", "Content-Type": "application/json"})
                with urllib.request.urlopen(q, timeout=min(PATIENCE[kind], end - start)) as r:
                    d = json.loads(r.read(20_000_000))
                out = "".join(c.get("text", "") for x in d.get("steps", []) if x.get("type") == "model_output" for c in x.get("content", []) if c.get("type") == "text")
                say("AI", kind, model, d.get("status"), f"{time.time() - start:.1f}s")
                if d.get("status") == "completed":
                    return json.loads(out)
            except urllib.error.HTTPError as e:
                said = e.read(2000).decode("utf-8", "replace").replace(key, "[key]")
                say("AI", model, "answered", e.code, " ".join(said.split())[:200])
                AI_TIRED[model] = time.time() + 600
                busy = busy or e.code in (429, 500, 502, 503, 504)
                if e.code in (401, 403) or "api key not valid" in said.lower():
                    raise Problem("not_granted", "The AI key is not accepted any more", 403) from None
            except (OSError, http.client.HTTPException, ValueError) as e:
                say("AI", model, "failed:", type(e).__name__)
                AI_TIRED[model] = time.time() + 600
                busy = True
    raise Problem("rate_limited", "The AI is busy. Try again in a few minutes", 429)


# ---------- the app's own files ---------- as they came, with four small changes made while they are served
def adapt(name, s):
    if name == "index.html":
        s, n = re.subn(r'(<script src="(?:\./|/)?core\.js"></script>)', r'<script src="/claude-shim.js"></script>\n\1', s)
        if n != 1:
            sys.exit("app/index.html does not load core.js the way it used to. Please check it by hand.")
        s = re.sub(r'<meta name="claude:[^>]*>\n?', "", s)
        s = re.sub(r'<link[^>]+href="https://fonts\.(?:googleapis|gstatic)\.com[^>]*>\n?', "", s)  # the same font, from this server
        s = s.replace("</head>", '<link rel="stylesheet" href="/vendor/figtree.css">\n<link rel="manifest" href="/manifest.webmanifest" crossorigin="use-credentials">\n<link rel="icon" href="/icon-192.png">\n<link rel="apple-touch-icon" href="/icon-180.png">\n<meta name="mobile-web-app-capable" content="yes">\n<meta name="theme-color" content="#1d5fbf">\n</head>', 1)
    if name == "app.js":
        s = re.sub(r"https://cdnjs\.cloudflare\.com/ajax/libs/[^'\"]+/(jspdf\.umd\.min\.js|jszip\.min\.js)", r"/vendor/\1", s)
        for a, b in (("<h3>Claude</h3>", "<h3>AI (Google Gemini)</h3>"), ("Claude is reading this…", "Reading this…"), ("Sign in to Claude and reload.", "Please reload the page."), ("Claude suggested categories", "Suggested categories"), (" with Claude'", " with AI'")):
            s = s.replace(a, b)
        s = re.sub(r"(['`>]|\. )Claude\b", r"\1The AI", s)  # the answers come from Gemini here
        s = re.sub(r"\bClaude\b", "the AI", s)
    return s


TYPES = {"html": "text/html; charset=utf-8", "js": "text/javascript; charset=utf-8", "css": "text/css; charset=utf-8", "woff2": "font/woff2", "png": "image/png", "webmanifest": "application/manifest+json"}
PAGES = {}


def load_pages():
    def add(url, path, change=None):
        with open(path, "rb") as f:
            b = f.read()
        b = adapt(change, b.decode()).encode() if change else b
        PAGES[url] = (TYPES[path.rsplit(".", 1)[1]], b, '"' + hashlib.sha256(b).hexdigest()[:20] + '"')
    for f in ("index.html", "core.js", "app.js"):
        add("/" + f, os.path.join(APP, f), f)
    PAGES["/"] = PAGES.pop("/index.html")
    for f in ("claude-shim.js", "manifest.webmanifest", "icon-180.png", "icon-192.png", "icon-512.png"):
        add("/" + f, os.path.join(HERE, f))
    for f in os.listdir(os.path.join(HERE, "vendor")):
        if f.rsplit(".", 1)[-1] in TYPES:
            add("/vendor/" + f, os.path.join(HERE, "vendor", f))
    inline = re.findall(r"<script>(.*?)</script>", PAGES["/"][1].decode(), re.S)
    sums = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(x.encode()).digest()).decode() + "'" for x in inline)
    return f"default-src 'none'; script-src 'self' {sums}; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' blob: data:; connect-src 'self' blob: data:; manifest-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"


OPEN = ("/icon-180.png", "/icon-192.png", "/icon-512.png", "/manifest.webmanifest", "/vendor/figtree.css", "/vendor/figtree-latin.woff2", "/vendor/figtree-latin-ext.woff2")
STYLE = """:root{color-scheme:light dark;--bg:light-dark(#fff,#0c1420);--ink:light-dark(#10151d,#e8eef7);--mut:light-dark(#566273,#9fb0c6);--line:light-dark(#dbe2ec,#24344a);--btn:light-dark(#1d5fbf,#2c6fd2);--red:light-dark(#b8322a,#ff8f86)}*{box-sizing:border-box}
body{margin:0;min-height:100dvh;display:grid;place-items:center;padding:20px;background:var(--bg);color:var(--ink);font:16px/1.5 Figtree,system-ui,sans-serif}main{width:min(380px,100%)}img{width:64px;height:64px;border-radius:16px}h1{font-size:30px;line-height:1.1;margin:14px 0 6px}p{margin:0 0 16px;color:var(--mut)}label{display:grid;gap:4px;margin-bottom:12px;font-size:14px;color:var(--mut)}
input{font:inherit;font-size:17px;min-height:48px;padding:8px 12px;border:1px solid var(--line);border-radius:10px;background:var(--bg);color:var(--ink);width:100%}button{font:inherit;font-weight:600;min-height:48px;width:100%;border:0;border-radius:10px;background:var(--btn);color:#fff;cursor:pointer}:focus-visible{outline:3px solid #7db2ff;outline-offset:2px}.err{color:var(--red);font-weight:600}"""
PAGE_CSP = "default-src 'none'; style-src 'self' 'sha256-" + base64.b64encode(hashlib.sha256(STYLE.encode()).digest()).decode() + "'; font-src 'self'; img-src 'self'; manifest-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"


def page(title, text, form="", error=""):
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>Money manager</title><link rel="stylesheet" href="/vendor/figtree.css"><link rel="icon" href="/icon-192.png"><link rel="apple-touch-icon" href="/icon-180.png"><link rel="manifest" href="/manifest.webmanifest"><style>{STYLE}</style></head>'
            f'<body><main><img src="/icon-192.png" alt=""><h1>{title}</h1><p>{text}</p>{f"<p class=err role=alert>{html.escape(error)}</p>" if error else ""}{form}</main></body></html>')


USER = '<input type="text" name="username" value="money-manager" autocomplete="username" hidden>'
login_page = lambda error="": page("Money manager", "Type your password to open your books.", f'<form method="post" action="/login">{USER}<label>Password<input type="password" name="password" autocomplete="current-password" required autofocus></label><button>Sign in</button></form>', error)
setup_page = lambda code, error="": page("Choose your password", "At least 8 characters. Every device asks for it once. It is stored scrambled, so nobody can read it back.", f'<form method="post" action="/setup"><input type="hidden" name="code" value="{html.escape(code)}">{USER}<label>New password<input type="password" name="password" autocomplete="new-password" minlength="8" required autofocus></label><label>The same again<input type="password" name="again" autocomplete="new-password" minlength="8" required></label><button>Save and open</button></form>', error)


class Handler(BaseHTTPRequestHandler):
    protocol_version, server_version, sys_version, timeout = "HTTP/1.1", "money-manager", "", 120

    def log_message(self, *a):
        pass

    def head(self, status, kind=None, size=0, *headers):
        self.send_response(status)
        for h in [("Content-Type", kind)] * bool(kind) + [("Content-Length", str(size)), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "same-origin")] + [("Connection", "close")] * bool(self.close_connection) + list(headers):
            self.send_header(*h)
        self.end_headers()

    def reply(self, obj, status=200):
        b = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode()
        self.head(status, "application/json; charset=utf-8", len(b), ("Cache-Control", "no-store"))
        self.wfile.write(b)

    def html(self, text, status=200, *headers):
        b = text.encode()
        self.head(status, TYPES["html"], len(b), ("Cache-Control", "no-store"), ("Content-Security-Policy", PAGE_CSP), *headers)
        self.wfile.write(b)

    def go(self, where, *headers):
        self.head(303, None, 0, ("Location", where), ("Cache-Control", "no-store"), *headers)

    def body(self, limit=2 * MAX_DOC):
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 <= n <= limit:
            self.close_connection = True
            raise Problem("too_large", "too large", 413)
        return self.rfile.read(n)

    # behind a web server that passes these on (only then are they believed)
    secure = property(lambda s: PROXY and s.headers.get("X-Forwarded-Proto") == "https")
    ip = property(lambda s: (PROXY and s.headers.get("X-Real-IP")) or s.client_address[0])
    cookie = property(lambda s: ("__Host-" if s.secure else "") + "money_manager")
    token = property(lambda s: (lambda m: m[1] if m else None)(re.search(r"(?:^|;\s*)" + s.cookie + r"=([A-Za-z0-9_\-]{20,100})", s.headers.get("Cookie") or "")))
    same_site = property(lambda s: bool(s.headers.get("Origin")) and urlsplit(s.headers["Origin"]).netloc == s.headers.get("Host"))

    def keep(self, token):
        return ("Set-Cookie", f"{self.cookie}={token or ''}; Path=/; HttpOnly; SameSite=Lax; Max-Age={DAYS * 86400 if token else 0}" + ("; Secure" if self.secure else ""))

    def handle_any(self):
        try:
            self.route(self.command, urlsplit(self.path))
        except Problem as e:
            if self.command != "GET":
                self.close_connection = True  # part of the request may be unread
            self.reply({"code": e.code, "message": str(e)}, e.status)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except Exception as e:  # noqa: BLE001 - keep serving, record what happened
            say(f"error: {type(e).__name__}: {e}")
            self.close_connection = True
            self.reply({"code": "unavailable", "message": "The server could not do that"}, 500)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = handle_any

    def route(self, m, u):
        path, q = unquote(u.path), parse_qs(u.query)
        if path == "/health":
            STORE.collection("books")
            return self.reply({"ok": True})
        if path in ("/login", "/setup"):
            return self.door(m, path, q)
        if path in OPEN and m == "GET":
            return self.static(path)
        if not AUTH.who(self.token):
            if m == "GET" and not path.startswith(("/api/", "/_blob/")):
                return self.go("/login")
            self.close_connection = m != "GET"
            return self.reply({"code": "signed_out", "message": "Please sign in"}, 401)
        if m == "GET" and path in PAGES:
            return self.static(path)
        if m != "GET" and self.headers.get("X-Money-Manager") != "1":  # another website cannot send this header
            self.close_connection = True
            raise Problem("not_granted", "missing header", 403)
        if path == "/logout" and m == "POST":
            AUTH.end(self.token)
            return self.head(204, None, 0, self.keep(None))
        if path.startswith("/_blob/"):
            if m == "DELETE":
                STORE.drop_file(path[7:])
                return self.reply({"ok": True})
            if m == "GET":
                return self.blob(path[7:])
        arg = q.get("p", [""])[0]
        if path == "/api/doc" and m in ("PUT", "PATCH", "DELETE"):
            check_path(arg, 0)
            try:
                data = json.loads(self.body() or b"null") if m != "DELETE" else None
            except ValueError:
                raise Problem("invalid_argument", "not valid JSON") from None
            if m != "DELETE" and not isinstance(data, dict):
                raise Problem("invalid_argument", "a record must be an object")
            return self.reply(STORE.write(arg, data, m == "PATCH"))
        if path == "/api/col" and m == "GET":
            return self.reply(STORE.collection(check_path(arg, 1)))
        if path == "/api/wait" and m == "GET":
            return self.reply(STORE.wait(int(q.get("since", ["0"])[0]) if q.get("since", ["0"])[0].isdigit() else 0))
        if path == "/api/files" and m == "POST":
            try:
                return self.reply(STORE.add_file(self.rfile, int(self.headers.get("Content-Length") or 0)))
            except Problem:
                self.close_connection = True
                raise
        if path == "/api/ai" and m == "POST":
            try:
                b = json.loads(self.body(24 * 1024 * 1024) or b"null")
            except ValueError:
                raise Problem("invalid_argument", "not valid JSON") from None
            return self.reply({"result": ai_ask(b if isinstance(b, dict) else {})})
        if path == "/api/status" and m == "GET":
            L = backups()
            last = json.load(open(os.path.join(BACKUPS, L[-1], "info.json"))) if L else None
            return self.reply({"seq": STORE.seq, "ai": bool(ai_key()), "backup": last, "backups": len(L), "keep": KEEP_DAYS, "drive": os.path.exists(os.path.join(BACKUPS, MARK)), "trouble": BAD.get("backup")})
        raise Problem("invalid_argument", "not found", 404)

    def static(self, path):
        kind, b, tag = PAGES[path]
        more = (("Cache-Control", "no-cache"), ("ETag", tag)) + ((("Content-Security-Policy", CSP),) if path == "/" else ())
        if self.headers.get("If-None-Match") == tag:
            return self.head(304, None, 0, *more)
        self.head(200, kind, len(b), *more)
        self.wfile.write(b)

    def blob(self, fid):
        path, kind, size = STORE.file(fid)
        with open(path, "rb") as f:
            self.head(200, kind, size, ("Cache-Control", "private, max-age=3600"), ("Content-Security-Policy", "default-src 'none'; img-src 'self'; object-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'"))
            shutil.copyfileobj(f, self.wfile)

    def door(self, m, path, q):
        if m == "GET":
            if path == "/setup":
                code = q.get("code", [""])[0][:100]
                return self.html(setup_page(code)) if AUTH.setup_ok(code) else self.html(page("This link does not work any more", "It was already used, or it is too old. Ask for a new one (see the README: manage.sh password)."), 403)
            if AUTH.who(self.token):
                return self.go("/")
            return self.html(login_page() if AUTH.get("password") else page("Almost ready", "No password has been chosen yet. Open the setup link that was made during the installation."))
        if m != "POST" or not self.same_site:
            self.close_connection = True
            raise Problem("not_granted", "not allowed", 403)
        f = parse_qs(self.body(4096).decode("utf-8", "replace"), max_num_fields=8)
        v = lambda k: f.get(k, [""])[0]
        if path == "/setup":
            if v("password") != v("again"):
                return self.html(setup_page(v("code")[:100], "Those two were not the same. Please type them again."), 422)
            try:
                AUTH.choose(v("code"), v("password"))
            except Problem as e:
                return self.html(setup_page(v("code")[:100], str(e)), e.status)
            say("a new password was chosen from", self.ip)
            return self.go("/", self.keep(AUTH.start()))
        good = AUTH.check(v("password"), self.ip)
        if not good:
            say("wrong password from", self.ip)
            return self.html(login_page("That password is not right." if good is False else "Too many wrong tries. Please wait 15 minutes."), 401 if good is False else 429)
        AUTH.end(self.token)
        return self.go("/", self.keep(AUTH.start()))


class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = allow_reuse_address = True
    request_queue_size = 128


AI_TIRED = {}
STOP, BAD, AI_LOG, AI_LOCK, AI_SLOTS, PROXY = threading.Event(), {}, deque(), threading.Lock(), threading.BoundedSemaphore(4), env("BEHIND_PROXY", "0") == "1"


def main():
    global STORE, AUTH, CSP
    os.umask(0o077)
    what = sys.argv[1] if len(sys.argv) > 1 else "run"
    if what == "health":
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=5) as r:
            sys.exit(r.status != 200)
    if what == "setup-link":
        return print(Auth().link())
    if what == "backup":
        return print("Made backup", backup())
    if what == "backups":
        for d in backups():
            with open(os.path.join(BACKUPS, d, "info.json")) as f:
                i = json.load(f)
            print(f"{d}   {i['records']} records, {i['receipts']} receipts")
        return
    if what == "restore":
        return restore(sys.argv[2] if len(sys.argv) > 2 else "")
    if what != "run":
        sys.exit(__doc__)
    STORE, AUTH, CSP = Store(), Auth(), load_pages()
    s = Server(("0.0.0.0", PORT), Handler)
    def stop(*_):
        STOP.set()
        threading.Thread(target=s.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    threading.Thread(target=nightly, daemon=True).start()
    say("Money manager is running. AI:", "on" if ai_key() else "off (no key)", "| backups every night at", BACKUP_AT)
    s.serve_forever(poll_interval=0.5)
    with STORE.cond:
        STORE.db.close()
    say("stopped")


if __name__ == "__main__":
    main()
