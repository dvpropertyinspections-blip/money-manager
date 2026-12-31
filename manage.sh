#!/bin/bash
# Looks after Money manager. Run it with sudo:
#   sudo ./manage.sh install         make the folders, build and start (safe to run again)
#   sudo ./manage.sh password        a link, good once, to choose a new password
#   sudo ./manage.sh backup          make a backup now
#   sudo ./manage.sh backups         list the backups
#   sudo ./manage.sh restore NAME    put a backup back (what is there now is kept beside it)
#   sudo ./manage.sh update [ZIP]    newest version from GitHub, or a new app from a zip with index.html, core.js and app.js
#   sudo ./manage.sh status | logs | restart | stop | start
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
[ "$(id -u)" = 0 ] || { echo "Please run: sudo $0 $*"; exit 1; }
[ -f .env ] || { echo "There is no .env yet. Copy .env.example to .env first and fill it in."; exit 1; }
set -a; . ./.env; set +a
dc() { docker compose "$@"; }
ready() { for _ in $(seq 40); do [ "$(docker inspect -f '{{.State.Health.Status}}' "$(dc ps -q app)" 2>/dev/null)" = healthy ] && { echo "Running: $ADDRESS"; return; }; sleep 1; done; echo "It did not start. Look at: sudo $0 logs"; exit 1; }
as_owner() { local u; u=$(stat -c %U "$1"); if [ "$u" = root ]; then "${@:2}"; else runuser -u "$u" -- env HOME="$(getent passwd "$u" | cut -d: -f6)" "${@:2}"; fi; }  # files of the code stay yours, and GitHub knows you
case "${1:-}" in
  install)
    install -d -m700 -o "${APP_UID:-1000}" -g "${APP_GID:-1000}" "$DATA_DIR" "$BACKUP_DIR"
    [ -e "$BACKUP_DIR/.money-manager-backups" ] || install -m600 -o "${APP_UID:-1000}" -g "${APP_GID:-1000}" /dev/null "$BACKUP_DIR/.money-manager-backups"
    dc build -q; dc up -d; ready
    dc exec -T app python -c "import sqlite3;print('password' if sqlite3.connect('/data/auth.db').execute(\"select 1 from meta where k='password'\").fetchone() else 'none')" | grep -q none && { echo "Open this link to choose your password (good once, for 7 days):"; dc exec -T app python server/server.py setup-link; } || true ;;
  password) echo "Open this link to choose a new password (good once, for 7 days). Every device then signs in again:"; dc exec -T app python server/server.py setup-link ;;
  backup) dc exec -T app python server/server.py backup ;;
  backups) dc exec -T app python server/server.py backups ;;
  restore)
    [ -n "${2:-}" ] || { echo "Which one? These are there:"; dc exec -T app python server/server.py backups; exit 1; }
    dc stop app; dc run --rm -T --no-deps app restore "$2" || { dc start app; exit 1; }
    dc start app; ready ;;
  update)
    if [ -n "${2:-}" ]; then
      T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; python3 -I - "$2" "$T" <<'P'
import os, sys, zipfile
z, out, got = zipfile.ZipFile(sys.argv[1]), sys.argv[2], {}
for i in z.infolist():
    n = os.path.basename(i.filename)
    if n in ("index.html", "core.js", "app.js") and i.file_size < 5_000_000: got[n] = z.read(i)
if len(got) != 3: sys.exit("That zip does not hold index.html, core.js and app.js. Nothing was changed.")
for n, b in got.items(): open(os.path.join(out, n), "wb").write(b)
P
      as_owner app rm -rf app.before; as_owner app cp -r app app.before; chmod 755 "$T"; chmod 644 "$T"/*; for f in index.html core.js app.js; do as_owner app cp "$T/$f" app/; done; echo "The new app is in place. The one from before is in app.before. To save it on GitHub too: git add app && git commit -m 'New version of the app' && git push"
    else as_owner app git pull --ff-only; fi
    dc exec -T app python server/server.py backup || true; dc build -q; dc up -d; ready ;;
  status) dc ps; dc exec -T app python server/server.py backups | tail -3; du -sh "$DATA_DIR" "$BACKUP_DIR" ;;
  logs) dc logs --tail 60 app ;;
  restart) dc up -d --force-recreate; ready ;;
  start) dc up -d; ready ;;
  stop) dc stop ;;
  *) sed -n '2,11p' "$0" ;;
esac
