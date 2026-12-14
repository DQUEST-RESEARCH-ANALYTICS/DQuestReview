#!/usr/bin/env bash
# Restore DQuestReview from a backup made by backup.sh.
#
#   sudo bash /opt/dquest/packaging/server/restore.sh list              show the database backups, here and off-server
#   sudo bash /opt/dquest/packaging/server/restore.sh db NAME_OR_FILE   put a database backup back (stops the app briefly)
#   sudo bash /opt/dquest/packaging/server/restore.sh pdfs              copy the PDFs back from the off-server mirror
#
# NAME_OR_FILE is a file in /srv/dquest/backups, a full path, or a name from the off-server list
# (dquest-YYYYMMDD-HHMM.db.gz). The current database is kept as dquest.db.before-restore-<time>.
# 'pdfs' adds missing PDFs and never deletes any. Add -y to skip the confirmation question.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ENV_FILE="${DQUEST_ENV_FILE:-/etc/dquest/dquest.env}"
SVC_USER=dquest
# shellcheck source=/dev/null
if [ -f "$ENV_FILE" ]; then set -a; . "$ENV_FILE"; set +a; fi
DATA_DIR="${DQUEST_DATA:-/srv/dquest}"
DB_FILE="${DQUEST_DB:-$DATA_DIR/dquest.db}"
REMOTE="${DQUEST_BACKUP_REMOTE:-}"
[ -z "$REMOTE" ] || [[ "$REMOTE" == *: || "$REMOTE" == */ ]] || REMOTE="$REMOTE/"
export RCLONE_CONFIG="${RCLONE_CONFIG:-/etc/dquest/rclone.conf}"
PY="$APP_DIR/.venv/bin/python"; [ -x "$PY" ] || PY=python3

die() { echo "Error: $*" >&2; exit 1; }
YES=0; ARGS=()
for a in "$@"; do [ "$a" = "-y" ] && YES=1 || ARGS+=("$a"); done
set -- "${ARGS[@]+"${ARGS[@]}"}"
confirm() { [ "$YES" -eq 1 ] && return 0; read -r -p "$1 [y/N] " r; [[ "$r" =~ ^[Yy] ]] || die "cancelled"; }
have_service() { command -v systemctl >/dev/null && systemctl list-unit-files dquest.service >/dev/null 2>&1 && systemctl cat dquest >/dev/null 2>&1; }
own() { if [ "$(id -u)" -eq 0 ] && id -u "$SVC_USER" >/dev/null 2>&1; then chown "$SVC_USER:$SVC_USER" "$@"; fi; }

case "${1:-}" in
  list)
    echo "On this server ($DATA_DIR/backups):"
    ls -1t "$DATA_DIR"/backups/dquest-*.db 2>/dev/null | sed 's|.*/|  |' || echo "  (none)"
    if [ -n "$REMOTE" ]; then
      echo "Off-server (${REMOTE}db/):"
      rclone lsf "${REMOTE}db/" | sort -r | sed 's/^/  /'
    else
      echo "Off-server: not set up (DQUEST_BACKUP_REMOTE is empty)"
    fi
    ;;
  db)
    WANT="${2:-}"; [ -n "$WANT" ] || die "say which backup, e.g.: restore.sh db dquest-20261214-0217.db (see: restore.sh list)"
    TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
    if [ -f "$WANT" ]; then SRC="$WANT"
    elif [ -f "$DATA_DIR/backups/$WANT" ]; then SRC="$DATA_DIR/backups/$WANT"
    elif [ -n "$REMOTE" ]; then
      echo "Downloading $WANT from ${REMOTE}db/"
      rclone copyto -q "${REMOTE}db/$WANT" "$TMP/$WANT" 2>/dev/null || die "no backup called $WANT off-server"
      SRC="$TMP/$WANT"
    else die "no backup called $WANT"; fi
    if [[ "$SRC" == *.gz ]]; then gunzip -c "$SRC" > "$TMP/restore.db"; SRC="$TMP/restore.db"; fi
    "$PY" - "$SRC" <<'PYEOF' || die "that backup failed the integrity check; choose another"
import sqlite3, sys
con = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
ok = con.execute("PRAGMA quick_check").fetchone()[0] == "ok"
n = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
p = con.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
print(f"Backup checked: {n} accounts, {p} reviews")
sys.exit(0 if ok else 1)
PYEOF
    confirm "Replace the live database with this backup? Changes made since it was taken will be lost."
    have_service && systemctl stop dquest
    STAMP="$(date +%Y%m%d-%H%M%S)"
    if [ -f "$DB_FILE" ]; then mv "$DB_FILE" "$DB_FILE.before-restore-$STAMP"; chmod 600 "$DB_FILE.before-restore-$STAMP"; fi
    rm -f "$DB_FILE-wal" "$DB_FILE-shm"
    cp "$SRC" "$DB_FILE"; own "$DB_FILE"; chmod 640 "$DB_FILE"
    have_service && systemctl start dquest
    echo "Restored. The previous database is $DB_FILE.before-restore-$STAMP"
    ;;
  pdfs)
    [ -n "$REMOTE" ] || die "DQUEST_BACKUP_REMOTE is not set, so there is no off-server PDF mirror"
    confirm "Copy PDFs back from ${REMOTE}pdfs/current into $DATA_DIR/pdfs? (missing files are added; nothing is deleted)"
    mkdir -p "$DATA_DIR/pdfs"
    rclone copy "${REMOTE}pdfs/current" "$DATA_DIR/pdfs" --ignore-existing
    own -R "$DATA_DIR/pdfs"
    echo "PDFs restored."
    ;;
  *)
    sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'
    exit 2
    ;;
esac
