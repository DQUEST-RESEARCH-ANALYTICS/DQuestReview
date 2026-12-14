#!/usr/bin/env bash
# Nightly DQuestReview backup. Run by cron (see setup.sh) or by hand:
#   sudo bash /opt/dquest/packaging/server/backup.sh
#
# 1. Copies the database safely while the app is running into DATA/backups (kept KEEP_DAYS days)
#    and checks that the copy opens and is not corrupt.
# 2. If DQUEST_BACKUP_REMOTE is set, sends an off-server copy with rclone:
#      REMOTE/db/            compressed database copies, kept KEEP_DAYS days
#      REMOTE/pdfs/current/  a mirror of the PDFs folder
#      REMOTE/pdfs/removed/  PDFs deleted or replaced on the server, in a folder per day, kept KEEP_DAYS days
#    Use an rclone "crypt" remote so the storage provider cannot read the files (docs/SERVER_SETUP.md).
# 3. If DQUEST_BACKUP_PING_URL is set (for example a healthchecks.io check), reports success to it,
#    or URL/fail on any error, so you get an alert when a backup fails or does not run at all.
#
# Settings, all optional, in /etc/dquest/dquest.env:
#   DQUEST_BACKUP_REMOTE=dquest-offsite:        rclone remote (and folder) for the off-server copy
#   DQUEST_BACKUP_KEEP_DAYS=14                  days of backups to keep, here and off-server
#   DQUEST_BACKUP_PING_URL=https://hc-ping.com/your-check-id
# rclone reads its remotes from /etc/dquest/rclone.conf (readable by root only).
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ENV_FILE="${DQUEST_ENV_FILE:-/etc/dquest/dquest.env}"
SVC_USER=dquest

# shellcheck source=/dev/null
if [ -f "$ENV_FILE" ]; then set -a; . "$ENV_FILE"; set +a; fi
DATA_DIR="${DQUEST_DATA:-/srv/dquest}"
DB_FILE="${DQUEST_DB:-$DATA_DIR/dquest.db}"
KEEP_DAYS="${DQUEST_BACKUP_KEEP_DAYS:-14}"
REMOTE="${DQUEST_BACKUP_REMOTE:-}"
PING="${DQUEST_BACKUP_PING_URL:-}"
export RCLONE_CONFIG="${RCLONE_CONFIG:-/etc/dquest/rclone.conf}"
PY="$APP_DIR/.venv/bin/python"; [ -x "$PY" ] || PY=python3

log()  { echo "[$(date '+%F %T')] $*"; }
ping_url() { [ -n "$PING" ] && curl -fsS -m 10 --retry 3 -o /dev/null "$1" || true; }
fail() { log "BACKUP FAILED: $*"; ping_url "$PING/fail"; exit 1; }
trap 'fail "command failed on line $LINENO"' ERR

[[ "$KEEP_DAYS" =~ ^[0-9]+$ ]] && [ "$KEEP_DAYS" -ge 1 ] || fail "DQUEST_BACKUP_KEEP_DAYS must be a whole number of days"
[ -f "$DB_FILE" ] || fail "no database at $DB_FILE"

# one backup at a time
LOCK_DIR=/run/lock; [ -w "$LOCK_DIR" ] || LOCK_DIR="${TMPDIR:-/tmp}"
exec 9>"$LOCK_DIR/dquest-backup.lock"
flock -n 9 || { log "Another backup is still running; skipping."; exit 0; }

ping_url "$PING/start"

# run Python as the service account when it exists, so file owners stay right
as_app() {
  if [ "$(id -u)" -eq 0 ] && id -u "$SVC_USER" >/dev/null 2>&1; then
    runuser -u "$SVC_USER" -- env DQUEST_DATA="$DATA_DIR" ${DQUEST_DB:+DQUEST_DB="$DQUEST_DB"} "$@"
  else
    env DQUEST_DATA="$DATA_DIR" ${DQUEST_DB:+DQUEST_DB="$DQUEST_DB"} "$@"
  fi
}

# 1. local database copy + integrity check
log "Copying the database"
(cd "$APP_DIR" && as_app "$PY" -m dquest.admin backup "$DATA_DIR/backups" "$KEEP_DAYS")
NEWEST="$(ls -1t "$DATA_DIR"/backups/dquest-*.db | head -n 1)"
"$PY" - "$NEWEST" <<'PYEOF' || fail "the new copy $NEWEST failed the integrity check"
import sqlite3, sys
con = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
res = con.execute("PRAGMA quick_check").fetchone()[0]
con.execute("SELECT COUNT(*) FROM users").fetchone()
sys.exit(0 if res == "ok" else 1)
PYEOF
log "Database copy OK: $NEWEST"

# 2. off-server copy
if [ -n "$REMOTE" ]; then
  command -v rclone >/dev/null || fail "DQUEST_BACKUP_REMOTE is set but rclone is not installed (sudo apt install rclone)"
  [[ "$REMOTE" == *: || "$REMOTE" == */ ]] || REMOTE="$REMOTE/"
  TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
  GZ="$TMP/$(basename "$NEWEST").gz"
  gzip -c "$NEWEST" > "$GZ"
  log "Uploading the database copy to ${REMOTE}db/"
  rclone copyto "$GZ" "${REMOTE}db/$(basename "$GZ")"
  rclone delete "${REMOTE}db/" --min-age "${KEEP_DAYS}d"

  if [ -d "$DATA_DIR/pdfs" ]; then
    log "Mirroring PDFs to ${REMOTE}pdfs/current/"
    rclone sync "$DATA_DIR/pdfs" "${REMOTE}pdfs/current" --backup-dir "${REMOTE}pdfs/removed/$(date +%F)"
    CUTOFF="$(date -d "-$KEEP_DAYS days" +%F)"
    for d in $(rclone lsf --dirs-only "${REMOTE}pdfs/removed" 2>/dev/null || true); do
      d="${d%/}"
      if [[ "$d" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] && [[ "$d" < "$CUTOFF" ]]; then
        rclone purge "${REMOTE}pdfs/removed/$d" && log "Removed off-server folder of deleted PDFs from $d"
      fi
    done
  fi
  log "Off-server copy OK"
else
  log "No off-server copy: DQUEST_BACKUP_REMOTE is not set (see docs/SERVER_SETUP.md)"
fi

trap - ERR
ping_url "$PING"
log "Backup finished"
