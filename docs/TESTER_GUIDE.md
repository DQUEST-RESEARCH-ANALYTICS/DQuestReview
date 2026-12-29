# DQuestReview tester guide (beta)

Thank you for testing DQuestReview, software for systematic reviews, scoping reviews and meta-analyses. This beta is for trying the software and telling us what works, what is confusing and what is missing. About 1–2 hours of use gives us very useful feedback.

You can test in one of two ways:

- **A. On your own computer (Windows app).** You install DQuestReview and work alone.
- **B. In your browser (online), at https://app.dquestreview.com.** You get an invite link. Nothing to install, it works on Windows, Mac, Linux, a tablet or a phone, and you can screen together with other testers. **This is the easiest way to start.**

---

## A. Installing the Windows app

1. Open the latest release: **https://github.com/DQUEST-RESEARCH-ANALYTICS/DQuestReview/releases**
2. Under **Assets**, click **DQuestReview-Setup-….exe** to download it.
3. Run the downloaded file.
   - Windows may show **"Windows protected your PC"**, because the beta is not yet signed with a paid certificate. Click **More info**, then **Run anyway**.
   - No **Run anyway** button? Right-click the downloaded file → **Properties** → tick **Unblock** at the bottom → **OK**, then run it again.
   - If **Microsoft Defender** says a threat was found or removes the file, don't turn Defender off. Tell the person who invited you: it is a known false alarm for new, unsigned programs, and we report it to Microsoft to be cleared. Meanwhile you can use the online version (option B).
   - On a work or university computer, your IT department may block programs that aren't signed. Use option B, or ask IT to allow it.
4. Follow the installer. You do not need administrator rights.
5. DQuestReview starts. A small control window opens and your browser shows the app. You are signed in automatically.
6. When you finish, click **Quit** in the control window.

Your test data stays on your computer, in `%APPDATA%\DQuestReview`. Uninstalling does not delete it; delete that folder if you want it gone.

**No Windows, or Windows blocks the installer?** Use option B: ask for an invite at **support@dquestreview.com**.

## B. Using the online version

1. Open the **invite link** you received. The **Create an account** page opens with your invite code filled in.
2. Choose a username, a display name and a password (at least 6 characters). Click **Create account**.
3. **Recommended:** click your name → **Your account**, and add your email address. Confirm it from the email you receive. You can then reset your password yourself if you forget it.
4. Create your own review on the home page, or, to screen with others, ask the person who invited you to add you to a shared review. It appears under **Your reviews** when you reload the page.
5. Next time, go to **https://app.dquestreview.com** and sign in with your username and password.

Notes:
- The online version is available at any time, from any device.
- Each invite link works once and expires after 14 days. If yours has expired, ask for a new one.
- Your reviews are stored on our server in Germany, with encrypted nightly backups kept in the EU.
- If you tested earlier through a temporary `….trycloudflare.com` link, that address no longer works. Create a new account with your new invite link.
- Please use made-up or published records only, not confidential data, while DQuestReview is in beta.

---

## What to try

The **user manual** explains every screen step by step: https://github.com/DQUEST-RESEARCH-ANALYTICS/DQuestReview/blob/main/docs/USER_MANUAL.md. You don't need to read it all first. Try things, and look in the manual when you get stuck. Whether the manual helped you is useful feedback too.

Suggested tasks (skip any that don't apply to you):

1. **Create a review** on the home page. Choose a review type you know, for example a scoping or systematic review.
2. **Protocol tab:** fill in the question (PICO/PCC) and save.
3. **Import tab:** search PubMed inside the app (for example 50–200 records), or import a RIS/CSV file exported from your usual database.
4. **Duplicates tab:** resolve a few duplicate pairs.
5. **Title/abstract tab:** screen 30–50 records with the buttons or the keyboard (I = include, E = exclude, M = maybe).
6. **Records tab:** use the filters, labels and a bulk action.
7. **Full text tab:** attach a PDF or use **Find open-access PDFs**, then include or exclude.
8. **Data extraction / charting tab:** build a small form (3–5 fields) and fill it in for two studies.
9. **PRISMA flow tab:** check that the diagram matches what you did.
10. **Export tab:** download the complete workbook and open it.

Online testers (B) working in pairs can also try **two reviewers per record** with blind mode, then the **Conflicts** tab.

## Sending feedback

For each problem or suggestion, please note:

- **What you were doing** (which tab and which button),
- **What you expected**, and **what happened** instead,
- a **screenshot** if possible (on Windows: Windows key + Shift + S).

General questions we would love answers to:

1. Which tasks were easy, and which were confusing?
2. Was anything missing that you need for your reviews?
3. How does it compare with the software you use now (Covidence, Rayyan, EPPI-Reviewer, Excel…)?
4. Would you use it for a real review? What would make you pay for it?

Send your feedback to the person who invited you, or to **support@dquestreview.com**. If you have a GitHub account, you can also open an issue at **https://github.com/DQUEST-RESEARCH-ANALYTICS/DQuestReview/issues**. Issues there are public, so leave out any private information.

---

## For the organiser: inviting testers to app.dquestreview.com

1. Sign in at **https://app.dquestreview.com** with your admin account.
2. On the home page, under **Invite people**, type the tester's name and click **Create invite**, then **Copy link** and send it. Create one link per tester: each works once, for 14 days.
3. When a tester has created their account, open the shared test review → **Settings** → **Team**, type their username and click **Add**. Testers can also create reviews of their own.
4. If a tester forgets their password and hasn't added an email address, reset it for them on the server with `sudo dquest-admin set-password USERNAME`, and send them the new password privately.

Sign-up is invite-only, so visitors without an invite link can only sign in. Server setup, backups and email are described in [SERVER_SETUP.md](SERVER_SETUP.md) and [HOSTED_SERVICE.md](HOSTED_SERVICE.md).

### Alternative: sharing from your own computer

The Windows app can also share a review online for a short session, without a server: on the home page, click **Start sharing online**, then create invites the same way. It uses a free Cloudflare quick tunnel, so the address (`https://….trycloudflare.com`) changes every time you start sharing, and it works only while your computer is on and awake. Use app.dquestreview.com for testers instead, unless you need to share data that must stay on your computer.
