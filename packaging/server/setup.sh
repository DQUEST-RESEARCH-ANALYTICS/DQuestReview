#!/usr/bin/env bash
# DQuestReview server setup for Ubuntu 22.04 / 24.04 (for example a Contabo Cloud VPS).
#
#   git clone https://github.com/DQUEST-RESEARCH-ANALYTICS/DQuestReview.git /opt/dquest
#   sudo bash /opt/dquest/packaging/server/setup.sh review.example.com
#
# Safe to run again: it keeps your data, settings and accounts, and updates everything else.
# What it does:
#   1. installs Python, git and the Caddy web server (automatic HTTPS certificates)
#   2. creates a 'dquest' system account that runs the app, and the data folder /srv/dquest
#   3. installs the Python packages into /opt/dquest/.venv
#   4. writes /etc/dquest/dquest.env (sign-up is invite-only) and a systemd service
#   5. points Caddy at the app for your domain, opens ports 80/443 if the ufw firewall is on
#   6. adds a nightly backup (14 days kept in /srv/dquest/backups; off-server copy and alerts once set up,
#      see docs/SERVER_SETUP.md)
#   7. asks you to create the administrator account the first time
set -euo pipefail

DOMAIN="${1:-}"
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DATA_DIR="${DQUEST_DATA_DIR:-/srv/dquest}"
ENV_DIR=/etc/dquest
ENV_FILE="$ENV_DIR/dquest.env"
SVC_USER=dquest
PORT=8000

say()  { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m!! %s\033[0m\n' "$*"; }
die()  { printf '\033[1;31mError: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "run this with sudo (or as root)."
[ -f "$APP_DIR/dquest/main.py" ] || die "run the script from inside the DQuestReview folder (expected $APP_DIR/dquest/main.py)."
command -v apt-get >/dev/null || die "this script is for Ubuntu or Debian."

if [ -z "$DOMAIN" ]; then
  read -r -p "Domain name for the site (e.g. review.example.com; leave empty to use the server's IP without HTTPS): " DOMAIN || true
fi
if [ -n "$DOMAIN" ] && ! [[ "$DOMAIN" =~ ^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]]; then
  die "'$DOMAIN' does not look like a domain name."
fi

say "1/7 Installing system packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip git caddy sqlite3 rclone curl >/dev/null

say "2/7 Creating the service account and data folder"
id -u "$SVC_USER" >/dev/null 2>&1 || useradd --system --home "$DATA_DIR" --shell /usr/sbin/nologin "$SVC_USER"
mkdir -p "$DATA_DIR"
chown -R "$SVC_USER:$SVC_USER" "$DATA_DIR"
chmod 750 "$DATA_DIR"

say "3/7 Installing DQuestReview's Python packages (a few minutes the first time)"
[ -d "$APP_DIR/.venv" ] || python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install -q --upgrade pip
"$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"
"$APP_DIR/.venv/bin/python" -m compileall -q "$APP_DIR/dquest" >/dev/null || true

say "4/7 Writing settings and the system service"
PUBLIC_URL="http://$(hostname -I | awk '{print $1}')"
[ -n "$DOMAIN" ] && PUBLIC_URL="https://$DOMAIN"
mkdir -p "$ENV_DIR"
if [ ! -f "$ENV_FILE" ]; then
  cat > "$ENV_FILE" <<EOF
# DQuestReview server settings. After editing: sudo systemctl restart dquest
DQUEST_DATA=$DATA_DIR
# Who can create an account: invite (needs a code from the admin), closed (nobody), open (anyone)
DQUEST_REGISTRATION=invite
# Sign-ins expire after this many days
DQUEST_SESSION_DAYS=30
# Largest file accepted for an import or a PDF, in MB
DQUEST_MAX_UPLOAD_MB=100
# The site's address: links in password-reset emails are built from it
DQUEST_PUBLIC_URL=$PUBLIC_URL
# Email for password resets (see docs/SERVER_SETUP.md, "Email for password resets"):
# DQUEST_SMTP_HOST=smtp-relay.brevo.com
# DQUEST_SMTP_PORT=587
# DQUEST_SMTP_USER=
# DQUEST_SMTP_PASSWORD='put-the-key-here-in-single-quotes'
# DQUEST_MAIL_FROM="DQuestReview <no-reply@yourdomain.com>"
# For a public service, also consider (see docs/HOSTED_SERVICE.md):
# DQUEST_PRIVACY_URL=https://yourdomain.com/privacy.html
# DQUEST_TERMS_URL=https://yourdomain.com/terms.html
# DQUEST_REVIEW_QUOTA_MB=500
# DQUEST_MAX_REVIEWS=10
# Off-server backups and alerts (see docs/SERVER_SETUP.md, "Backups"):
# DQUEST_BACKUP_REMOTE=dquest-offsite:
# DQUEST_BACKUP_PING_URL=https://hc-ping.com/your-check-id
# DQUEST_BACKUP_KEEP_DAYS=14
# Optional: Claude features for all users, billed to this key
# ANTHROPIC_API_KEY=
# DQUEST_MODEL=claude-opus-5-5
EOF
  echo "Created $ENV_FILE"
else
  echo "Keeping your existing $ENV_FILE"
  grep -q '^DQUEST_REGISTRATION=' "$ENV_FILE" || echo 'DQUEST_REGISTRATION=invite' >> "$ENV_FILE"
  grep -q '^DQUEST_SESSION_DAYS=' "$ENV_FILE" || echo 'DQUEST_SESSION_DAYS=30' >> "$ENV_FILE"
  grep -q '^DQUEST_PUBLIC_URL=' "$ENV_FILE" || echo "DQUEST_PUBLIC_URL=$PUBLIC_URL" >> "$ENV_FILE"
fi
chown root:"$SVC_USER" "$ENV_FILE"
chmod 640 "$ENV_FILE"

cat > /etc/systemd/system/dquest.service <<EOF
[Unit]
Description=DQuestReview
After=network-online.target
Wants=network-online.target

[Service]
User=$SVC_USER
Group=$SVC_USER
WorkingDirectory=$APP_DIR
EnvironmentFile=$ENV_FILE
ExecStart=$APP_DIR/.venv/bin/uvicorn dquest.main:app --host 127.0.0.1 --port $PORT --proxy-headers --forwarded-allow-ips=127.0.0.1
Restart=always
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$DATA_DIR

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable dquest >/dev/null 2>&1
systemctl restart dquest

say "5/7 Configuring the web server"
SITE="${DOMAIN:-:80}"
if [ -f /etc/caddy/Caddyfile ] && ! grep -q "written by packaging/server/setup.sh" /etc/caddy/Caddyfile; then
  cp /etc/caddy/Caddyfile "/etc/caddy/Caddyfile.before-dquest.$(date +%Y%m%d%H%M%S)"
  echo "Saved the previous Caddy configuration next to /etc/caddy/Caddyfile"
fi
cat > /etc/caddy/Caddyfile <<EOF
# DQuestReview (written by packaging/server/setup.sh)
$SITE {
    encode gzip
    request_body {
        max_size 110MB
    }
    reverse_proxy 127.0.0.1:$PORT
    header {
        Strict-Transport-Security "max-age=31536000"
        X-Content-Type-Options nosniff
        X-Frame-Options SAMEORIGIN
        Referrer-Policy same-origin
        Permissions-Policy "camera=(), microphone=(), geolocation=()"
        -Server
    }
}
EOF
systemctl enable caddy >/dev/null 2>&1
systemctl restart caddy
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow OpenSSH >/dev/null; ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null
  echo "Firewall: opened ports 80 and 443"
fi

# Keep server logs, which include visitors' IP addresses, for 30 days (as the privacy policy says)
mkdir -p /etc/systemd/journald.conf.d
cat > /etc/systemd/journald.conf.d/dquest.conf <<EOF
[Journal]
MaxRetentionSec=30day
EOF
systemctl restart systemd-journald 2>/dev/null || true

say "6/7 Scheduling the nightly backup"
cat > /etc/cron.d/dquest <<EOF
# Nightly DQuestReview backup at 02:17: database copy in $DATA_DIR/backups, plus the off-server copy
# and alert ping when DQUEST_BACKUP_REMOTE / DQUEST_BACKUP_PING_URL are set. Log: journalctl -t dquest-backup
17 2 * * * root bash $APP_DIR/packaging/server/backup.sh 2>&1 | logger -t dquest-backup
EOF
chmod 644 /etc/cron.d/dquest
[ -f "$ENV_DIR/rclone.conf" ] || install -m 600 /dev/null "$ENV_DIR/rclone.conf"
chmod 600 "$ENV_DIR/rclone.conf"
grep -q '^DQUEST_SMTP_HOST=' "$ENV_FILE" || warn "Password reset by email is off until you add email settings: see docs/SERVER_SETUP.md, \"Email for password resets\"."
grep -q '^DQUEST_BACKUP_REMOTE=' "$ENV_FILE" || warn "Backups stay on this server until you set up an off-server copy: see docs/SERVER_SETUP.md, \"Backups\"."

# helper so the admin tool runs as the service account with the right settings
cat > /usr/local/bin/dquest-admin <<EOF
#!/usr/bin/env bash
cd $APP_DIR && exec sudo -u $SVC_USER bash -c 'set -a; . $ENV_FILE; exec .venv/bin/python -m dquest.admin "\$@"' dquest-admin "\$@"
EOF
chmod 755 /usr/local/bin/dquest-admin

say "Checking that the app is running"
for _ in $(seq 1 30); do
  curl -fs "http://127.0.0.1:$PORT/api/registration" >/dev/null 2>&1 && break
  sleep 1
done
curl -fs "http://127.0.0.1:$PORT/api/registration" >/dev/null || die "the app did not start. See: journalctl -u dquest -n 50"
echo "OK"

say "7/7 Administrator account"
if dquest-admin has-admin; then
  echo "An administrator account already exists."
elif [ -t 0 ]; then
  echo "Create the administrator account. You will use it to sign in and to invite people."
  read -r -p "Admin username: " ADMIN_USER
  dquest-admin create-admin "$ADMIN_USER"
else
  warn "No administrator yet. Create one with:  sudo dquest-admin create-admin YOURNAME"
fi

URL="http://$(hostname -I | awk '{print $1}')"
[ -n "$DOMAIN" ] && URL="https://$DOMAIN"
say "Done. DQuestReview is at $URL"
cat <<EOF
- Sign in with the admin account. On the home page, use "Invite people" to create invite links.
- Settings file: $ENV_FILE  (then: sudo systemctl restart dquest)
- Data: $DATA_DIR   Backups: $DATA_DIR/backups (restore: sudo bash $APP_DIR/packaging/server/restore.sh list)
- Health check for an uptime monitor: ${DOMAIN:+https://$DOMAIN}/api/health
- Update to the latest version:  sudo bash $APP_DIR/packaging/server/update.sh
- Admin tool:  sudo dquest-admin help
EOF
if [ -n "$DOMAIN" ]; then
  echo "- If $URL does not open yet, check that the domain's DNS A record points to this server; Caddy gets the certificate automatically once it does."
else
  warn "Without a domain the site uses plain HTTP, so passwords travel unencrypted. Add a domain and run this script again."
fi
