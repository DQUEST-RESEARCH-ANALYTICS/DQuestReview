# Launching the hosted version of DQuestReview

This guide turns a DQuestReview server into a **public online service** at an address such as `https://app.dquestreview.com` (DQuestReview's own hosted service), so researchers can sign up and use DQuestReview in their browser with nothing to install.

It builds on [SERVER_SETUP.md](SERVER_SETUP.md), which installs the software. Read that first.

## What you need

| Item | Recommendation |
|---|---|
| Server | Contabo **Cloud VPS 6** (6 vCPU, 12 GB RAM, 100 GB NVMe), **Ubuntu 24.04**, located in the European Union (Germany) |
| Domain | Your main domain, with a `review` subdomain for the app |
| Email | Addresses for support and privacy requests: `support@dquestreview.com` and `privacy@dquestreview.com` (Zoho Mail), and `no-reply@dquestreview.com` for automatic emails (sent through Brevo) |
| Pages | A privacy policy and terms of use published at `dquestreview.com/privacy.html` and `dquestreview.com/terms.html` |

## 1. Install DQuestReview on the server

Follow [SERVER_SETUP.md](SERVER_SETUP.md) steps 1 to 5 with your subdomain:

```bash
sudo bash /opt/dquest/packaging/server/setup.sh app.dquestreview.com
```

The script sets up HTTPS, invite-only sign-up, sign-ins that expire after 30 days, a 100 MB upload limit, nightly database backups and **30-day server log retention**, and creates the administrator account.

## 2. Choose who can sign up

Edit the settings file:

```bash
sudo nano /etc/dquest/dquest.env
```

| Stage | Setting | Effect |
|---|---|---|
| Private beta (recommended first) | `DQUEST_REGISTRATION=invite` | People need an invite link from you |
| Public launch | `DQUEST_REGISTRATION=open` | Anyone can create an account |
| Pause new accounts | `DQUEST_REGISTRATION=closed` | Existing users carry on; nobody new can join |

Start invite-only with your own students and clients, then open sign-up once things run smoothly.

For password-reset emails, set the sender in the same file (the Brevo SMTP settings are in [SERVER_SETUP.md](SERVER_SETUP.md#email-for-password-resets)):

```
DQUEST_PUBLIC_URL=https://app.dquestreview.com
DQUEST_MAIL_FROM="DQuestReview <no-reply@dquestreview.com>"
```

## 3. Link your privacy policy and terms

When these are set, the sign-up page shows the links and new users must tick **I agree** before creating an account. The date they agreed is recorded.

```
DQUEST_PRIVACY_URL=https://dquestreview.com/privacy.html
DQUEST_TERMS_URL=https://dquestreview.com/terms.html
```

The privacy policy and terms of service are drafted separately (not in this repository). Have a lawyer review them, then publish them at those two addresses before you open sign-up. The older draft on the `draft/support-privacy` branch is out of date.

## 4. Set fair-use limits

A free service needs limits so a few large reviews cannot fill the server. All are optional.

| Setting | Suggested value | Meaning |
|---|---|---|
| `DQUEST_REVIEW_QUOTA_MB` | `500` | PDF storage per review |
| `DQUEST_MAX_REVIEWS` | `10` | Reviews one person can create |
| `DQUEST_MAX_UPLOAD_MB` | `100` | Largest single file |
| `DQUEST_SESSION_DAYS` | `30` | Sign-ins expire after this many days |
| `DQUEST_LOGIN_LIMIT` | `10` | Failed sign-ins per address and username in 15 minutes before a 15-minute pause |
| `DQUEST_SIGNUP_LIMIT` | `20` | New accounts per internet address per hour (high enough for a class on one network) |

With 100 GB of disk, a 500 MB quota per review supports about 150 full reviews, leaving room for backups. Watch the disk with `df -h` and raise or lower the quota as you learn how people use it.

After editing, restart:

```bash
sudo systemctl restart dquest
```

## 5. Claude features (optional)

By default, people use the Claude features with their **own** Claude subscription (the charting pack) or their own API key. Do not put your own `ANTHROPIC_API_KEY` on a public server unless you are prepared to pay for everyone's usage.

## 6. Protect the data

Do all of these **before** opening sign-up. Step-by-step instructions are in [SERVER_SETUP.md, "Backups"](SERVER_SETUP.md#backups).

- **Encrypted off-server backups:** set up the off-server copy (Backblaze B2 or similar). Every night the database and a mirror of the PDFs are encrypted on the server and uploaded, and kept 14 days, matching the privacy policy. Save the two encryption passwords and `/etc/dquest/rclone.conf` in your password manager.
- **Backup alerts:** add a healthchecks.io check so you are emailed if a backup fails or does not run.
- **Practise a restore** every three months with `packaging/server/restore.sh`.
- **Snapshots:** in my.contabo.com → Snapshots, take a snapshot before every update. Contabo does not include automatic backups, so the encrypted off-server backups above are essential, not optional.
- **Password reset by email:** set up email sending ([SERVER_SETUP.md, "Email for password resets"](SERVER_SETUP.md#email-for-password-resets)) so people can reset forgotten passwords themselves.
- **Passwords and browser protection (built in, nothing to set up):** passwords are stored as Argon2id hashes, the current standard; accounts made with older versions are upgraded automatically the next time each person signs in. Every page carries a Content-Security-Policy that only lets the browser run DQuestReview's own scripts, plus headers that stop other sites from framing the app. Servers set up before beta.6 had a Caddy setting that blocked the PDF viewer; `update.sh` fixes it automatically.
- **Data processing agreements:** accept Contabo's in your customer panel, and those of your backup storage provider (for example Backblaze) and email provider (for example Brevo). Name both providers in the privacy policy.
- **Updates:** apply new versions with the update script, which backs up first:

```bash
sudo bash /opt/dquest/packaging/server/update.sh
```

## 7. Watch that it stays up

Add `https://YOUR-DOMAIN/api/health` to a free UptimeRobot **keyword** monitor that looks for `"status":"ok"` every 5 minutes (details in [SERVER_SETUP.md, "Uptime monitoring"](SERVER_SETUP.md#uptime-monitoring)). You are alerted if the site is down, the database fails, the disk is nearly full or backups have stopped.

To check the server yourself:

```bash
systemctl status dquest caddy
```

```bash
journalctl -u dquest -n 50
```

```bash
journalctl -t dquest-backup -n 30
```

## 8. Legal checklist before opening sign-up

- [ ] Privacy policy completed, reviewed by a lawyer and published
- [ ] Terms of use published (acceptable use, no patient-identifiable data, no warranty, how accounts can be closed)
- [ ] Contabo data processing agreement accepted
- [ ] Firewall (`ufw`) turned on, and off-server backups tested with a restore
- [ ] Checked with the Nigeria Data Protection Commission (NDPC) whether DQuest must register as a data controller
- [ ] Support and privacy email addresses working

## 9. Announce it

- On the DQuestReview website, add a **Use online** button next to **Download beta**, pointing to `https://app.dquestreview.com`.
- Tell testers and course participants.

## What users can do themselves

- Create an account (if sign-up is open or they have an invite).
- **Delete their account**: click their name in the top bar → *Delete my account*. Reviews nobody else uses are deleted with their PDFs. In shared reviews their decisions stay, shown as "Former team member".
- Export everything at any time from the **Export** tab.

- **Reset a forgotten password** with *Forgot your password?* on the sign-in page, once they have added and confirmed an email address under *Your account*. Set up email sending first: [SERVER_SETUP.md, "Email for password resets"](SERVER_SETUP.md#email-for-password-resets).

For someone without a confirmed email, the administrator resets the password:

```bash
sudo dquest-admin set-password USERNAME
```
