# Launching the hosted version of DQuestReview

This guide turns a DQuestReview server into a **public online service** at an address such as `https://review.yourdomain.com`, so researchers can sign up and use DQuestReview in their browser with nothing to install.

It builds on [SERVER_SETUP.md](SERVER_SETUP.md), which installs the software. Read that first.

## What you need

| Item | Recommendation |
|---|---|
| Server | Hostinger **KVM 2** VPS (2 vCPU, 8 GB RAM, 100 GB disk), **Ubuntu 24.04**, located in the United Kingdom or France |
| Domain | Your main domain, with a `review` subdomain for the app |
| Email | An address for support and privacy requests, e.g. `support@yourdomain.com` (from your Hostinger email plan) |
| Pages | A privacy policy and terms of use published on your website |

## 1. Install DQuestReview on the server

Follow [SERVER_SETUP.md](SERVER_SETUP.md) steps 1 to 5 with your subdomain:

```bash
sudo bash /opt/dquest/packaging/server/setup.sh review.yourdomain.com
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

## 3. Link your privacy policy and terms

When these are set, the sign-up page shows the links and new users must tick **I agree** before creating an account. The date they agreed is recorded.

```
DQUEST_PRIVACY_URL=https://yourdomain.com/privacy.html
DQUEST_TERMS_URL=https://yourdomain.com/terms.html
```

The draft privacy policy is on the `draft/support-privacy` branch (`site/privacy.html`). Fill in its placeholders, have a lawyer review it, and publish it before you open sign-up.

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

- **Snapshots:** in hPanel → VPS → Snapshots & Backups, take a snapshot before every update and keep the weekly backups on. The nightly job backs up only the database; snapshots also cover the PDFs.
- **Off-site copy:** once a month, copy everything to your computer:

```bash
scp -r root@YOUR_SERVER_IP:/srv/dquest ./dquest-server-backup
```

- **Hostinger data processing agreement:** accept it in your Hostinger account. The privacy policy says one is in place.
- **Updates:** apply new versions with the update script, which backs up first:

```bash
sudo bash /opt/dquest/packaging/server/update.sh
```

## 7. Watch that it stays up

Add the address to a free uptime monitor (for example UptimeRobot) so you get an email if the site goes down.

To check the server yourself:

```bash
systemctl status dquest caddy
```

```bash
journalctl -u dquest -n 50
```

## 8. Legal checklist before opening sign-up

- [ ] Privacy policy completed, reviewed by a lawyer and published
- [ ] Terms of use published (acceptable use, no patient-identifiable data, no warranty, how accounts can be closed)
- [ ] Hostinger data processing agreement accepted
- [ ] Checked with the Nigeria Data Protection Commission (NDPC) whether DQuest must register as a data controller
- [ ] Support and privacy email addresses working

## 9. Announce it

- On the DQuestReview website, add a **Use online** button next to **Download beta**, pointing to `https://review.yourdomain.com`.
- Tell testers and course participants.

## What users can do themselves

- Create an account (if sign-up is open or they have an invite).
- **Delete their account**: click their name in the top bar → *Delete my account*. Reviews nobody else uses are deleted with their PDFs. In shared reviews their decisions stay, shown as "Former team member".
- Export everything at any time from the **Export** tab.

Forgotten passwords are reset by the administrator for now:

```bash
sudo dquest-admin set-password USERNAME
```
