# DQuestReview

Evidence-synthesis software for systematic reviews, scoping reviews, meta-analyses and related reviews.
It runs as a Windows desktop app and can later move to a shared server without changes.

Website: https://dquest-research-analytics.github.io/DQuestReview/ (source in `site/`, published by `.github/workflows/site.yml`).

Each review type gets its own question framework, reporting guideline, flow-diagram wording and set of modules:

| Review type | Question | Reporting | Appraisal | GRADE | Meta-analysis | Evidence map |
|---|---|---|---|---|---|---|
| Systematic review | PICO | PRISMA 2020 | required (RoB 2, ROBINS-I, …) | required | optional | optional |
| Systematic review with meta-analysis | PICO | PRISMA 2020 | required | required | required | optional |
| Prevalence review | CoCoPop | PRISMA 2020 | required | required | required (pooled prevalence) | optional |
| Scoping review | PCC | PRISMA-ScR | optional ("critical appraisal") | off | off | required |
| Rapid review | PICO | PRISMA 2020 (+ stated shortcuts) | required | optional | optional | optional |
| Umbrella review | PICO | PRISMA 2020 | required (e.g. AMSTAR 2 as a custom tool) | optional | optional | optional |
| Qualitative evidence synthesis | PICo | PRISMA 2020 + ENTREQ | required (CASP qualitative) | off (GRADE-CERQual instead) | off | optional |

**New to DQuestReview? Read the step-by-step [User Manual](docs/USER_MANUAL.md).**

## Features

**Searching and importing**
- Search PubMed (E-utilities), OpenAlex, Semantic Scholar or Crossref inside the app and import the results. The query and date are stored for search-strategy reporting.
- Import RIS, BibTeX, PubMed/MEDLINE (.nbib), Web of Science (plain text and tab-delimited), Scopus CSV, CSV and Excel files, including Google Scholar results exported from Publish or Perish.
- **Move a review from another tool:** import ASReview, Rayyan or Covidence exports together with the screening decisions already made (labels and exclusion reasons are kept), then continue here.
- Remove duplicates automatically by DOI/PMID and fuzzy title matching, with a side-by-side review of uncertain pairs.

**Screening**
- **Records view:** a filter sidebar, a record list and a detail pane side by side.
  - Filter by your own decision, record status, label, highlight term (with match counts), year, journal, keyword, abstract or PDF.
  - Decide with I/M/E, move with J/K, and go to the next record automatically.
  - Tick records to include, exclude or label many at once. Bulk decisions count only as your own votes.
- **Labels** to organise records (for example "background" or "check with team"). They are separate from screening decisions.
- **Highlight terms:** select text in a record to add it as an inclusion or exclusion term. *Suggest terms* lists words that separate the records you included from those you excluded.
- **Hide authors and journals** while screening, to reduce bias.
- Fast title/abstract screening with keyboard shortcuts, highlighted terms and exclusion reasons.
- Blind dual (or triple) screening, with conflict resolution by the review owner.
- AI relevance ranking from a local model that retrains on your decisions. Claude relevance scores with reasons are optional and need an API key. AI output is advisory and never counts as a vote.
- **Stopping rules:**
  - a model-based estimate of relevant records still to find, and a count of excludes in a row;
  - the Callaghan & Müller-Hansen random-sample hypergeometric stopping test, at a target recall you choose.

**Full text**
- Upload PDFs, read them in the app, and screen full texts with reasons that feed the flow diagram.
- **Find open-access PDFs:** legal open-access copies are found through OpenAlex, and through Unpaywall if you save a contact email, then attached automatically.

**Appraisal, extraction and synthesis**
- Risk-of-bias templates: RoB 2, ROBINS-I, Newcastle–Ottawa, QUADAS-2, CASP qualitative and the Mixed Methods Appraisal Tool (MMAT 2018, one template per study category), or build your own. Each reviewer assesses independently, then a consensus is recorded.
- Custom extraction or charting forms, with starter templates per review type. Reviewers extract in duplicate before consensus, and Claude can suggest values.
- **Charting pack (Claude subscription, no API key):** download a zip with the included studies' PDFs, a CSV template with your field names and study IDs, and a ready-made prompt.
  Run it in Claude Code or claude.ai, then import the filled CSV. Values appear as *✦ to verify* with their quotes and count only after a reviewer checks and saves them.
- **Meta-analysis:**
  - Effect measures: OR, RR, RD, MD, SMD (Hedges' g), pooled proportions (logit, Freeman–Tukey, raw) and generic inverse variance.
  - Models: REML (default), DerSimonian–Laird or fixed effect, with optional Hartung–Knapp.
  - Statistics: I², τ², Q and a prediction interval.
  - Plots and checks: forest plot, funnel plot and Egger's test.
  - Sensitivity and subgroups: leave-one-out and subgroup analyses.
  - Validated against R metafor (BCG data).
  - Every analysis exports an **R (meta + metafor)** script and a **Stata** do-file.
- **GRADE** summary-of-findings tables, with ratings down and up and footnotes.
- **Qualitative evidence synthesis:** code passages from included studies, build a codebook of themes, view a framework matrix (themes × studies) and write review findings with GRADE-CERQual confidence ratings. Exports a summary-of-qualitative-findings table; ENTREQ reporting checklist.
- **Evidence mapping:** distributions (geography, study type, …), publications per year and an evidence-and-gap map (cross-tab heatmap with empty cells flagged as gaps).

**Reporting and export**
- Live PRISMA 2020 or PRISMA-ScR flow diagram, downloadable as SVG or PNG.
- Interactive reporting checklist (PRISMA 2020, 42 items; PRISMA-ScR, 22 items; ENTREQ, 21 items) that records where each item is reported.
- Exports: one Excel workbook with everything, plus CSV/Excel per module and RIS of included studies.

**Teams and organisations**
- Roles per review: owners, reviewers, and read-only viewers (supervisors, examiners, funders) who are not counted as reviewers.
- Disagreements: the owner resolves them, or, with 3 or more reviewers per record, the majority decides and only ties go to the owner.
- Bulk actions in the Records tab: votes, labels and owners' final decisions for many records at once.
- Organisations own reviews, so a department keeps its reviews when staff or students leave. Admins own every review in the organisation, viewers read them all, and a dashboard shows every review's progress.
- Single sign-on with any OpenID Connect provider (Microsoft Entra ID, Google Workspace, Okta, Keycloak) and personal API keys for the REST API (listed at `/docs`). See [docs/SERVER_SETUP.md](docs/SERVER_SETUP.md).
- Works on phones: the layout folds to one column, with large decision buttons.

## Windows desktop app

Download `DQuestReview-Setup-x.y.z.exe` from the repository's **Releases**, or from the latest **Actions → Windows build** run.
Install it, then start **DQuestReview** from the Start menu. The app opens in your browser and a small control window keeps it running.

- No sign-in on your own computer.
- Data is stored in `%APPDATA%\DQuestReview` (`dquest.db` plus a `pdfs` folder). Back up that folder.
- **Working with a team on the same network:** go to Settings → *Share on your network*, then restart. Teammates open the address shown, create an account, and you add them to the review. Set a password for the `owner` account if you also want to sign in from another computer.
- **Claude features:** set the environment variable `ANTHROPIC_API_KEY` before starting.

### Building the installer

Pushing a tag such as `v1.0.0` runs `.github/workflows/windows-build.yml`, which:
1. runs the tests;
2. builds the exe with PyInstaller (`packaging/DQuestReview.spec`) and smoke-tests it;
3. builds the Inno Setup installer (`packaging/DQuestReview.iss`) and a portable zip;
4. attaches them to a GitHub release.

To build locally on Windows:

```bat
pip install -r requirements.txt pyinstaller
pyinstaller packaging\DQuestReview.spec --noconfirm
iscc packaging\DQuestReview.iss
```

## Running from source (any OS)

```bash
pip install -r requirements.txt
python run_dquest.py              # desktop mode: opens the browser, no login on this computer
```

## Putting it online (server)

The same code runs as a multi-user website with accounts and HTTPS. On an Ubuntu VPS (for example a Contabo Cloud VPS):

```bash
git clone https://github.com/DQUEST-RESEARCH-ANALYTICS/DQuestReview.git /opt/dquest
sudo bash /opt/dquest/packaging/server/setup.sh review.yourdomain.com
```

The script installs everything, sets up automatic HTTPS (Caddy), a system service, nightly backups and invite-only sign-up, and asks for the administrator account.
Step-by-step guide, including moving desktop reviews to the server: [docs/SERVER_SETUP.md](docs/SERVER_SETUP.md).

Passwords are stored as Argon2id hashes (older hashes are upgraded when the person next signs in), and every page is sent with a Content-Security-Policy and other browser security headers.

On a server, people can add an email address (confirmed by link) to reset a forgotten password themselves, are told when their password or email changes, and can delete their own account. Email sending is set up in [docs/SERVER_SETUP.md](docs/SERVER_SETUP.md#email-for-password-resets).

Running a **public hosted version** (for example `review.yourdomain.com` for anyone to sign up, with nothing to install): see [docs/HOSTED_SERVICE.md](docs/HOSTED_SERVICE.md) for sign-up consent, upload and storage quotas, login rate limits, session expiry, self-service account deletion and the legal checklist.

**No server?** For short test sessions, the desktop app's home page has **Share online for testing**. It opens a free Cloudflare quick tunnel to your computer, with invite-only sign-up while it is on. Requests through the tunnel are never treated as the local user. Instructions for beta testers: [docs/TESTER_GUIDE.md](docs/TESTER_GUIDE.md).

## Configuration

| Variable | Purpose |
|---|---|
| `DQUEST_DATA` | Data folder (database and PDFs) |
| `DQUEST_REGISTRATION` | Who can create accounts: `open` (default; desktop), `invite` (needs an admin's invite code; set by the server setup script) or `closed` |
| `DQUEST_PORT` | Desktop port (default 8765; a free port is chosen if busy) |
| `ANTHROPIC_API_KEY` | Enables Claude screening suggestions and extraction |
| `DQUEST_MODEL` | Claude model (default `claude-opus-5-5`) |
| `DQUEST_MAX_UPLOAD_MB`, `DQUEST_REVIEW_QUOTA_MB`, `DQUEST_MAX_REVIEWS` | Upload size, PDF storage per review and reviews per user (hosted use) |
| `DQUEST_SESSION_DAYS`, `DQUEST_LOGIN_LIMIT`, `DQUEST_SIGNUP_LIMIT` | Sign-in expiry and rate limits (hosted use) |
| `DQUEST_TERMS_URL`, `DQUEST_PRIVACY_URL` | When set, sign-up requires agreeing to these pages |
| `DQUEST_HASH_CONCURRENCY` | Most password checks run at once (default 4; each uses 64 MB of memory for a moment) |
| `DQUEST_PUBLIC_URL`, `DQUEST_SMTP_HOST`, `DQUEST_SMTP_PORT`, `DQUEST_SMTP_USER`, `DQUEST_SMTP_PASSWORD`, `DQUEST_SMTP_TLS`, `DQUEST_MAIL_FROM` | Email for password resets (server; see docs/SERVER_SETUP.md) |
| `DQUEST_BACKUP_REMOTE`, `DQUEST_BACKUP_PING_URL`, `DQUEST_BACKUP_KEEP_DAYS` | Encrypted off-server backups with rclone, and a backup alert URL (server; see docs/SERVER_SETUP.md) |
| `DQUEST_HEALTH_MIN_FREE_PCT`, `DQUEST_HEALTH_BACKUP_HOURS` | When `/api/health` reports "degraded" for uptime monitors |

Your contact email (Settings → Your account) is optional. It is sent only to PubMed, OpenAlex and Unpaywall, as their polite-use contact.

## Tests

```bash
python -m pytest -q                 # offline tests
DQUEST_LIVE=1 python -m pytest -q   # + live PubMed and OpenAlex searches and OA PDF lookup
DQUEST_LIVE=1 DQUEST_LIVE_PDF=1 python -m pytest -q   # + downloading and attaching OA PDFs (needs open internet)
```

**Browser tests** (`tests/e2e`) start a real DQuestReview server and use it in Chromium the way a reviewer does: importing a search, merging duplicates, screening with the keyboard, uploading and viewing a PDF, the PRISMA diagram and its downloads, the exports, every screen of every review type, sign-up with consent, email confirmation, password reset by email, two reviewers resolving a conflict, account deletion, and checking that the Content-Security-Policy blocks injected scripts. A test fails on any JavaScript error, blocked content or failed request, and saves a screenshot in `test-results/`. They are skipped unless Playwright is installed:

```bash
pip install -r tests/e2e/requirements.txt
python -m playwright install chromium
python -m pytest -q tests/e2e
```

GitHub Actions runs them on every push and pull request; the Windows installer is built only when they pass.

## Methods references

- Page MJ et al. PRISMA 2020 statement. *BMJ* 2021;372:n71.
- Tricco AC et al. PRISMA-ScR. *Ann Intern Med* 2018;169:467–73.
- Sterne JAC et al. RoB 2. *BMJ* 2019;366:l4898.
- Sterne JAC et al. ROBINS-I. *BMJ* 2016;355:i4919.
- Hong QN et al. The Mixed Methods Appraisal Tool (MMAT) version 2018 for information professionals and researchers. *Educ Inf* 2018;34(4):285–91.
- Guyatt GH et al. GRADE guidelines. *J Clin Epidemiol* 2011.
- Viechtbauer W. metafor. *J Stat Softw* 2010;36(3).
- Haddaway NR, Collins AM, Coughlin D, Kirk S. The role of Google Scholar in evidence reviews and its applicability to grey literature searching. *PLoS One* 2015;10(9):e0138237.
- Callaghan MW, Müller-Hansen F. Statistical stopping criteria for automated screening in systematic reviews. *Syst Rev* 2020;9:273.

## Licence

DQuestReview is proprietary software. All rights reserved; the terms are in [`LICENSE`](LICENSE).
During the beta you may download and use the released app, or run it unchanged from source,
free of charge for your own reviews.
Copying, changing, redistributing or hosting the software or its source code needs written
permission from DQuest.

Licensing enquiries, including running DQuestReview on your organisation's own server:
info@dquestanalytics.com.

## Feedback

Bug reports and ideas are welcome: open an issue on GitHub or email info@dquestanalytics.com.

Copyright (C) 2026 Data Quest Consults Ltd (RC 2024045), trading as DQuest Research & Analytics.

**Name and logo.** "DQuestReview", "DQuest" and the DQuest logo belong to Data Quest Consults Ltd.
