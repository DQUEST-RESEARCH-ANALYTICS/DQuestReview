# Putting DQuestReview online

This guide puts DQuestReview on a small Linux server so your team can use it from anywhere at an address like `https://review.yourdomain.com`.

## What you need

- **A VPS (virtual private server) running Ubuntu 24.04 or 22.04.** For example a Contabo **Cloud VPS 6** (6 vCPU, 12 GB RAM, 100 GB NVMe); any provider's Ubuntu VPS works. Ordinary "web hosting" or "WordPress hosting" plans **cannot** run DQuestReview: it is a Python program that runs all the time and keeps a database and PDFs on disk.
- **A domain or subdomain** (recommended), for example `review.yourdomain.com`. Without one the site works only over plain HTTP, so passwords are not encrypted.
- About 15 minutes.

## Step 1. Create the server

1. Buy the VPS and choose **Ubuntu 24.04** as the operating system, with no control panel or apps.
2. Set a root password (or add your SSH key) and note the server's **IP address**.

On **Contabo** (contabo.com → Cloud VPS):

- Choose **Cloud VPS 6** (or Cloud VPS 4 for a small team), a **European Union (Germany)** region for good speed from Africa and Europe, **100 GB NVMe** storage rather than the larger SSD option, and the **Ubuntu 24.04** image.
- Skip the paid Auto Backup add-on if you set up the off-server copy in [Backups](#backups), which protects your data better.
- Contabo emails the IP address and login details when the server is ready. This can take from a few minutes to several hours, and new customers are sometimes asked to verify their identity.
- Snapshots, reinstalling and the emergency console (VNC) are in the customer panel at **my.contabo.com**.

## Step 2. Point your domain at the server

In your domain's DNS settings, at the company that manages your domain, add:

| Type | Name | Points to | TTL |
|---|---|---|---|
| A | `review` (or `@` for the bare domain) | the server's IP address | default |

DNS changes can take from a few minutes to a few hours.

If your DNS is on **Cloudflare**, set this record to **DNS only** (grey cloud), not proxied, so the server can get its HTTPS certificate.

## Step 3. Connect to the server

On Windows, open **PowerShell**. On Mac or Linux, open **Terminal**. Then type (with your IP address):

```bash
ssh root@YOUR_SERVER_IP
```

Type `yes` the first time, then the root password. Nothing appears while you type a password; that is normal.

**Turn on the firewall.** Some providers, including Contabo, leave every port open on a new server. Turn on Ubuntu's firewall now; the setup script opens the web ports in it for you. Run the first command before the second, or you will lock yourself out of SSH (if that happens, use your provider's web console, such as Contabo's VNC console):

```bash
ufw allow OpenSSH
```

```bash
ufw enable
```

**Install security updates and brute-force protection:**

```bash
apt-get update && apt-get install -y unattended-upgrades fail2ban
```

```bash
dpkg-reconfigure -plow unattended-upgrades
```

Choose **Yes**. `fail2ban` blocks addresses that keep guessing SSH passwords; it works without further setup.

## Step 4. Download DQuestReview

```bash
apt-get update && apt-get install -y git
```

```bash
git clone https://github.com/DQUEST-RESEARCH-ANALYTICS/DQuestReview.git /opt/dquest
```

If the repository is private, GitHub asks for your username and a **personal access token** (GitHub → Settings → Developer settings → Personal access tokens) instead of your password.

## Step 5. Run the setup script

```bash
sudo bash /opt/dquest/packaging/server/setup.sh review.yourdomain.com
```

The script:

1. installs Python and the **Caddy** web server, which gets and renews the HTTPS certificate automatically;
2. creates a `dquest` system account that runs the app, and the data folder `/srv/dquest`;
3. installs DQuestReview's Python packages (a few minutes the first time);
4. writes the settings file `/etc/dquest/dquest.env` with **invite-only sign-up**, and a system service that starts DQuestReview automatically, also after a reboot;
5. connects Caddy to the app for your domain and opens ports 80 and 443 if the firewall is on;
6. adds a nightly database backup at 02:17 (the last 14 are kept in `/srv/dquest/backups`);
7. asks you for an **administrator username and password**.

When it finishes, open `https://review.yourdomain.com` and sign in with the administrator account.

## Step 6. Invite your team

Sign-up is invite-only, so strangers who find the address cannot create accounts.

1. Sign in as the administrator. The home page shows an **Invite people** panel.
2. Type who the invite is for (optional), for example "Jane, second reviewer", and click **Create invite**.
3. Click **Copy link** and send the link to that person by email or chat. Each link works **once** and expires after **14 days**. **Revoke** cancels an unused one.
4. The person opens the link. The **Create an account** page opens with the code already filled in. They choose a username and password.
5. Add them to a review: open the review → **Settings** → **Team**, type their username, choose **Reviewer** or **Owner**, click **Add**.

## Moving your desktop reviews to the server (optional)

1. In the desktop app: **Settings → Your account**, set a password for the `owner` account, then click **Quit** in the control window.
2. From PowerShell on your PC:

```bash
scp "$env:APPDATA\DQuestReview\dquest.db" root@YOUR_SERVER_IP:/srv/dquest/
```

```bash
scp -r "$env:APPDATA\DQuestReview\pdfs" root@YOUR_SERVER_IP:/srv/dquest/
```

3. On the server, give the files to the service account and restart:

```bash
chown -R dquest:dquest /srv/dquest && systemctl restart dquest
```

4. Sign in as `owner` with the password from step 1. To make it the administrator: `sudo dquest-admin make-admin owner`.

Do this **before** your team starts working on the server, because it replaces the server's database.

## Everyday administration

| Task | Command (on the server) |
|---|---|
| Update to the latest version (backs up first) | `sudo bash /opt/dquest/packaging/server/update.sh` |
| Create an invite code without the website | `sudo dquest-admin invite Jane` |
| Reset a forgotten password (for someone without a confirmed email) | `sudo dquest-admin set-password USERNAME` |
| List accounts (with confirmed emails) | `sudo dquest-admin users` |
| Check that the server can send email | `sudo dquest-admin test-email you@example.com` |
| Give someone admin rights | `sudo dquest-admin make-admin USERNAME` |
| Back up the database now | `sudo dquest-admin backup` |
| See whether the app is running | `systemctl status dquest` |
| See the app's recent log | `journalctl -u dquest -n 50` |

## Settings

Edit `/etc/dquest/dquest.env` (for example `sudo nano /etc/dquest/dquest.env`), then run `sudo systemctl restart dquest`.

| Setting | Meaning |
|---|---|
| `DQUEST_REGISTRATION=invite` | New accounts need an invite code (default on servers). `closed`: no new accounts. `open`: anyone can sign up (not recommended on the internet). |
| `ANTHROPIC_API_KEY=...` | Turns on Claude features for **all** users, billed to this key. Leave it out and people can still use the charting pack with their own Claude subscription. |
| `DQUEST_MODEL=...` | The Claude model to use. |
| `DQUEST_SESSION_DAYS=30` | Sign-ins expire after this many days. |
| `DQUEST_MAX_UPLOAD_MB=100` | Largest file a user can upload. |
| `DQUEST_PUBLIC_URL=https://...` | The site's address, set by the setup script. Links in emails are built from it. |
| `DQUEST_HASH_CONCURRENCY=4` | How many sign-ins are checked at the same moment. Each check uses 64 MB of memory for about a tenth of a second, so 4 is right for a 2 GB server. Others wait their turn. |
| `DQUEST_SMTP_HOST=...` and the other `DQUEST_SMTP_*` / `DQUEST_MAIL_FROM` settings | Turn on password reset by email (next section). |
| `DQUEST_OIDC_ISSUER=...` and the other `DQUEST_OIDC_*` settings | Let people sign in with their university or company account ([Single sign-on](#single-sign-on)). |

Wrap any value that contains spaces, `<`, `>`, `$`, `&` or quotes in quotes: `"..."` for text such as `DQUEST_MAIL_FROM`, and `'...'` for passwords and keys.

Opening the site to the public (anyone can sign up)? Read [HOSTED_SERVICE.md](HOSTED_SERVICE.md) first: it covers terms and privacy links, storage quotas, rate limits and the legal checklist.

## Email for password resets

With email set up, people can add an email address to their account (it is used only after they confirm it through a link) and reset a forgotten password themselves with **Forgot your password?** on the sign-in page. The reset link works once and expires after 30 minutes. People are also emailed when their password or email address changes. Without email settings, these options are hidden and the administrator resets passwords with `dquest-admin set-password`.

DQuestReview sends email through any email service that offers SMTP. These steps use **Brevo** (free for up to 300 emails a day); Postmark, Amazon SES, Mailjet and Zoho Mail work the same way.

1. Create a Brevo account at brevo.com.
2. Under **Senders, domains & dedicated IPs → Domains**, add your domain and add the DNS records Brevo shows (DKIM, and a DMARC record if you have none) at your domain registrar. This stops the emails landing in spam. Wait until Brevo shows the domain as authenticated.
3. Under **SMTP & API → SMTP**, note the **SMTP server**, **port** and **login**, and click **Generate a new SMTP key**. Copy the key.
4. Add these lines to `/etc/dquest/dquest.env` (`sudo nano /etc/dquest/dquest.env`), with your own values:

```
DQUEST_SMTP_HOST=smtp-relay.brevo.com
DQUEST_SMTP_PORT=587
DQUEST_SMTP_USER=your-brevo-login@smtp-brevo.com
DQUEST_SMTP_PASSWORD='your-smtp-key'
DQUEST_MAIL_FROM="DQuestReview <no-reply@yourdomain.com>"
```

Check that `DQUEST_PUBLIC_URL` is your site's address, for example `https://review.yourdomain.com`.

5. Restart the app and send yourself a test email:

```bash
sudo systemctl restart dquest
```

```bash
sudo dquest-admin test-email you@example.com
```

6. On the site, open **Your account** (click your name), add your email under **Email for password reset**, and confirm it from the email you receive.

Problems sending are written to the app's log (`journalctl -u dquest -n 50`); the person asking for a reset is never told, so the site does not reveal which accounts exist. Requests are limited to 10 an hour from one network address (`DQUEST_MAIL_LIMIT`) and 3 reset emails an hour for one account.

## Single sign-on

People can sign in with their university or company account through any OpenID Connect provider: Microsoft Entra ID (Microsoft 365), Google Workspace, Okta, Keycloak and others.

1. In your provider, register a new web application. Set its redirect (callback) address to your site's address followed by `/api/sso/callback`, for example `https://review.yourdomain.com/api/sso/callback`. Note the **issuer**, **client ID** and **client secret**.
   - Microsoft Entra ID: **App registrations → New registration**. The issuer is `https://login.microsoftonline.com/<your tenant ID>/v2.0`.
   - Google Workspace: **Google Cloud console → APIs & Services → Credentials → OAuth client ID** (web application). The issuer is `https://accounts.google.com`.
2. Add these lines to `/etc/dquest/dquest.env`:

```
DQUEST_OIDC_ISSUER=https://login.microsoftonline.com/your-tenant-id/v2.0
DQUEST_OIDC_CLIENT_ID=your-client-id
DQUEST_OIDC_CLIENT_SECRET='your-client-secret'
DQUEST_OIDC_NAME="your university account"
DQUEST_OIDC_DOMAINS=yourdomain.edu
```

`DQUEST_OIDC_NAME` is shown on the button (**Sign in with your university account**). `DQUEST_OIDC_DOMAINS` (optional, comma-separated) limits sign-in to those email domains; with Google, always set it, or any Google account can sign in. `DQUEST_PUBLIC_URL` must be set.

3. Run `sudo systemctl restart dquest`. The sign-in page now shows the button.

The first time someone signs in this way, DQuestReview creates their account from their name and email address, whatever `DQUEST_REGISTRATION` says, because your provider has already checked who they are. If an existing account has already confirmed the same email address, the two are linked. Username and password sign-in keeps working.

## API

Every action in the app is available through a REST API, listed at `https://<your site>/docs`. People create personal API keys on their account page and send them as `Authorization: Bearer <key>`. Only a hash of each key is stored, keys are never accepted in a web address, and a key has exactly the rights of the person who made it.

## Backups

Every night at 02:17 the server runs `packaging/server/backup.sh`, which:

1. copies the **database** safely into `/srv/dquest/backups` and checks the copy is not corrupt (14 days kept);
2. once you set up an **off-server copy** (below), sends an encrypted copy of the database and a mirror of the **PDFs** to cloud storage, so a lost or broken server does not lose your reviews;
3. once you set up an **alert** (below), tells a monitoring service when a backup succeeds, so you are emailed if one fails or does not run.

Run it by hand at any time, and see the last runs:

```bash
sudo bash /opt/dquest/packaging/server/backup.sh
```

```bash
journalctl -t dquest-backup -n 30
```

Also take a snapshot with your provider before each update (Contabo: my.contabo.com → Snapshots; Cloud VPS 6 includes two, so delete the oldest to keep one free). Snapshots are kept with the server, so they do not replace the off-server copy.

### Set up the off-server copy (about 15 minutes, once)

The copy is encrypted on the server before it is uploaded, so the storage company cannot read it. These steps use **Backblaze B2** (first 10 GB free, then a few US dollars per terabyte a month). Cloudflare R2, Amazon S3, Wasabi and others work the same way through rclone.

1. Create a Backblaze account at backblaze.com and open **B2 Cloud Storage**.
2. **Create a bucket**: a unique name such as `dquest-backups-yourcompany`, files **Private**. Under **Lifecycle settings** choose **Keep only the last version of the file**.
3. Under **Application Keys**, **Add a New Application Key** with access to that bucket only, **Read and Write**. Copy the **keyID** and **applicationKey** (the key is shown only once).
4. On the server, store the key and create the encrypted remote. The commands ask for the keys, so they never appear on screen or in your command history:

```bash
read -r -p "B2 keyID: " B2_ID; read -rs -p "B2 applicationKey: " B2_KEY; echo
```

```bash
sudo rclone config create b2 b2 account "$B2_ID" key "$B2_KEY" hard_delete true --config /etc/dquest/rclone.conf
```

5. Create two long passwords for the encryption and **save both in your password manager now**. Without them the backups cannot be read, by you or anyone else:

```bash
P1=$(openssl rand -base64 24); P2=$(openssl rand -base64 24); echo "Password 1: $P1"; echo "Password 2: $P2"
```

```bash
sudo rclone config create dquest-offsite crypt remote "b2:YOUR-BUCKET-NAME/dquest" password "$P1" password2 "$P2" --obscure --config /etc/dquest/rclone.conf
```

6. Tell DQuestReview to use it: add this line to `/etc/dquest/dquest.env` (`sudo nano /etc/dquest/dquest.env`):

```
DQUEST_BACKUP_REMOTE=dquest-offsite:
```

7. Test it, then look at what was uploaded (decrypted view):

```bash
sudo bash /opt/dquest/packaging/server/backup.sh
```

```bash
sudo rclone ls dquest-offsite: --config /etc/dquest/rclone.conf
```

In the Backblaze website the same files show only scrambled names.

What is kept off-server: compressed database copies for 14 days (`db/`), a mirror of the PDFs (`pdfs/current/`), and PDFs that were deleted or replaced on the server, in a folder per day, for 14 days (`pdfs/removed/`). Change the 14 days with `DQUEST_BACKUP_KEEP_DAYS`; keep it in line with your privacy policy.

Also save a copy of `/etc/dquest/rclone.conf` and `/etc/dquest/dquest.env` in your password manager: you need them to reach the backups from a new server.

### Set up backup alerts (5 minutes)

1. Create a free account at healthchecks.io and **Add Check**: name it "DQuestReview backup", **Period 1 day**, **Grace 2 hours**. Alerts go to your email by default; you can add SMS, WhatsApp or Telegram.
2. Copy the check's ping URL and add it to `/etc/dquest/dquest.env`:

```
DQUEST_BACKUP_PING_URL=https://hc-ping.com/your-check-id
```

3. Run the backup by hand once; the check turns green. From now on you are alerted if a backup fails, or if none arrives within a day.

### Restore

Show what is available, here and off-server:

```bash
sudo bash /opt/dquest/packaging/server/restore.sh list
```

Put a database backup back (the app stops for a moment; the current database is kept beside it as `dquest.db.before-restore-<time>`):

```bash
sudo bash /opt/dquest/packaging/server/restore.sh db dquest-20261214-0217.db.gz
```

Bring the PDFs back from the off-server mirror (adds missing files, never deletes):

```bash
sudo bash /opt/dquest/packaging/server/restore.sh pdfs
```

**Rebuilding on a new server:** run the setup script as in Steps 1–5, copy your saved `rclone.conf` to `/etc/dquest/rclone.conf` (`sudo chmod 600` it) and add your `DQUEST_BACKUP_*` lines to `/etc/dquest/dquest.env`, then run `restore.sh list`, `restore.sh db <newest>` and `restore.sh pdfs`.

**Practise a restore every three months** on a spare VPS or a snapshot, so you know it works before you need it.

### Uptime monitoring

The address `https://YOUR-DOMAIN/api/health` reports whether the site is working. It answers `"status":"ok"` when all is well, `"status":"degraded"` when the disk is over 90% full or the newest backup is more than 36 hours old, and an error when the database cannot be read. It shows no names, paths or counts.

1. Create a free account at uptimerobot.com and **Add New Monitor**.
2. Monitor type **Keyword**, URL `https://YOUR-DOMAIN/api/health`, keyword `"status":"ok"`, alert when the keyword **does not exist**, every 5 minutes.
3. Choose who is alerted (email, plus the mobile app or SMS if you like).

You are then alerted if the site is down, the database fails, the disk fills up or backups stop. Change the thresholds with `DQUEST_HEALTH_MIN_FREE_PCT` (default 10) and `DQUEST_HEALTH_BACKUP_HOURS` (default 36).

## Troubleshooting

- **The site does not open.** Check the DNS record points to the server (`ping review.yourdomain.com` shows the server's IP). Check the services: `systemctl status dquest caddy`.
- **"Your connection is not private".** Caddy could not get a certificate yet, usually because DNS is not pointing at the server. Wait for DNS, then run `systemctl restart caddy`.
- **Something broke after an update.** `journalctl -u dquest -n 50` shows the error. Database backups are in `/srv/dquest/backups`.
- **Privacy.** Your review data now lives on a rented server. Check this is acceptable for your institution if you hold unpublished or sensitive material.

## Licence note

DQuestReview is proprietary software (see `LICENSE`). Running it on your organisation's own server
needs written permission from DQuest: email info@dquestanalytics.com.
