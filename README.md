# Money manager

My bookkeeping app (books, transactions, receipts, bank files, invoices, T2125 figures) on my own server.
It runs in Docker, keeps everything in one folder on the server, and works on every device in the house.

- `app/` – the app itself: `index.html`, `core.js`, `app.js`. **These three files are the originals and are never changed here.**
- `server/server.py` – a small server (plain Python, nothing to install): sign-in, records (SQLite), receipts, live updates between devices, backups, AI.
- `server/claude-shim.js` – gives the app the functions it was built on (`db`, `assets`, `downloads`, `sample`, `dictation`), using this server.
- `manage.sh` – does everything below.

No records, passwords or keys are in this repository. They live in the folders named in `.env`, which stays on the server.

## Install

You need Docker with Compose, and a web server for https (the example is for Caddy).

```bash
git clone https://github.com/dvpropertyinspections-blip/money-manager.git
cd money-manager
cp .env.example .env        # then change the address and the folders in it
sudo ./manage.sh install    # builds, starts, and prints a link to choose your password
```

For https, put `deploy/money-manager.caddy` in `/etc/caddy/apps.d/` (or your Caddyfile), set your own address range in it, and reload Caddy. In a firewall, open port 8455 to the home network only.

Open the link from `install` and choose a password. The link works once and for 7 days. The password is stored only as a scrypt hash.
A new password later: `sudo ./manage.sh password`.

It starts by itself after a reboot, unless you stopped it with `sudo ./manage.sh stop`.

## Update

```bash
sudo ./manage.sh update                  # the newest version from this repository
sudo ./manage.sh update /path/to/new.zip # a new app: a zip with index.html, core.js and app.js
```

Both make a backup first. After a zip, the app from before is kept in `app.before/`, and this saves the new one on GitHub:

```bash
git add app && git commit -m "New version of the app" && git push
```

## Backup

Every night at 02:15 (`BACKUP_AT`), kept for 30 days (`KEEP_DAYS`). Each backup is a complete folder: `money.db`, `receipts/` and `info.json`. Receipts that did not change take no extra room.

```bash
sudo ./manage.sh backup     # make one now
sudo ./manage.sh backups    # list them
```

The backup folder must hold a file named `.money-manager-backups` (made by `install`). Without it nothing is written, so a drive that is not connected is noticed: the app shows it under Setup, "This server".
The password is not in the backups.

## Restore

```bash
sudo ./manage.sh backups              # find the name
sudo ./manage.sh restore 2026-01-31   # put it back
```

What was there before is not erased. It is kept in the data folder as `before-restore-DATE_TIME`. Open devices load everything again by themselves.

On a new server: install first, copy the backup folder into the new backup folder, then restore.

In the app itself, Setup also has "Download backup" and "Restore a backup" for one file with everything.

## AI (optional)

Reading receipts, suggesting categories and the assistant use Google Gemini. Put a key in a file and name that file in `.env` (`GEMINI_KEY_FILE`), then `sudo ./manage.sh restart`. The key stays on the server and never reaches a browser.
When a person uses one of these, that photo or question, with the transactions it is about, is sent to Google. Without a key, everything else works the same.

## Outside the house

Do not open a port on the router. Use a private network such as [Tailscale](https://tailscale.com): install it on the server and the phone, and add its address range (`100.64.0.0/10`) to the list in the Caddy file and to the firewall.

## What is different from the original while it is shown

The server makes these changes on the way to the browser; the files stay as they are:
`claude-shim.js` is loaded before `core.js`; the font and the two libraries for PDF and ZIP come from this server and not from other websites; the app can be put on the home screen; the word "Claude" is "AI", because Gemini answers. The shim adds "This server" (last backup, sign out) at the end of Setup.

## Check

```bash
python3 tests/test_server.py    # a practice copy with made-up records, about 15 seconds
```
