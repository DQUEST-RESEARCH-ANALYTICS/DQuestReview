# Contributing to DQuestReview

Thank you for helping. DQuestReview is open-source software for systematic and scoping reviews,
maintained by DQuest Research & Analytics. Contributions of every size are welcome, and you do not
need to write code to help.

## Ways to help

- **Report a bug** or something confusing: open an [issue](https://github.com/DQUEST-RESEARCH-ANALYTICS/DQuestReview/issues).
- **Suggest a feature** or a methods improvement (screening, appraisal tools, meta-analysis, GRADE,
  PRISMA reporting): open an issue and explain the review problem it solves.
- **Test a beta** on a real review and tell us what worked and what did not
  (see [docs/TESTER_GUIDE.md](docs/TESTER_GUIDE.md)).
- **Improve the documentation**: the [user manual](docs/USER_MANUAL.md), guides and examples.
- **Contribute code**: fixes, tests and features.

## Reporting a bug

Please include:

- the DQuestReview version (in the installer name or the GitHub release) and whether you use the
  Windows app or a server;
- your Windows version or server operating system;
- what you did, what you expected, and what happened instead, with screenshots if you can;
- a small example file if the problem is with an import.

**Never post confidential review data** (unpublished records, PDFs you may not share, personal
information about participants or colleagues) in an issue. Make a small made-up example instead.

**Security problems** (for example a way to see another user's projects) should not go in a public
issue. Email info@dquestanalytics.com with "Security" in the subject, and we will reply privately.

## Contributing code

### Before you start

For anything larger than a small fix, open an issue first and describe what you plan to do. This
avoids duplicated work and lets us agree the approach before you spend time on it.

### Set up

DQuestReview is a Python program (FastAPI and SQLite) with a plain HTML, CSS and JavaScript interface:
no front-end framework and no build step.

```bash
git clone https://github.com/DQUEST-RESEARCH-ANALYTICS/DQuestReview.git
cd DQuestReview
pip install -r requirements.txt
python run_dquest.py               # opens the app in your browser
```

Python 3.12 or later is recommended (the Windows build uses 3.12).

### Run the tests

```bash
python -m pytest -q                              # unit and API tests
pip install -r tests/e2e/requirements.txt         # once, for the browser tests
python -m playwright install chromium             # once
python -m pytest -q tests/e2e                     # browser tests in Chromium
```

GitHub Actions runs all tests on every pull request. Please make sure they pass, and add tests for
new behaviour and for bugs you fix.

### Guidelines

- **Keep it simple and readable.** Match the style of the surrounding code. The interface is plain
  JavaScript in `dquest/static/`; please do not add a framework or a build step.
- **Keep dependencies few.** Discuss any new dependency in an issue first. It must have a licence
  compatible with the AGPL (for example MIT, BSD or Apache-2.0).
- **Methods must be traceable.** Statistical and appraisal methods should follow a published source;
  cite it in a code comment and, if users will see it, in the user manual.
- **Protect users' data.** Do not send review data to outside services except where the user has
  chosen to (as with the optional AI features), and never log passwords, tokens or file contents.
- **New source files** start with the licence tag used in the existing files:
  `SPDX-License-Identifier: AGPL-3.0-or-later`.
- **Update the documentation** when you change how something works.

### Pull requests

1. Fork the repository and create a branch for your change.
2. Make your change, with tests.
3. Open a pull request that explains what it changes and why, and links the issue.
4. Tick the Contributor Licence Agreement box in the pull request description (see below).

We aim to respond within a week. We may ask for changes, and we may decline contributions that do not
fit the project's direction; we will always explain why.

## Contributor Licence Agreement

Before we can accept a contribution, you need to agree to the
[DQuestReview Contributor Licence Agreement](CLA.md). You keep the copyright in your work. The
agreement gives DQuest the right to distribute your contribution under the AGPL and under other
licences, including commercial licences for organisations that cannot use the AGPL; that income helps
keep DQuestReview free and maintained. In return, DQuest promises that everything it accepts stays
available as open source.

You agree once, by ticking the box in your first pull request (it then covers your later
contributions too). Small documentation fixes, such as typo corrections, are welcome under the same
agreement.

## Licence

DQuestReview is licensed under the GNU Affero General Public License v3 or later (see [LICENSE](LICENSE)).
By contributing, you agree that your contributions are distributed under that licence, as set out in
the CLA.

## Name and logo

The licence covers the code, not the brand. "DQuestReview", "DQuest" and the DQuest logo belong to
Data Quest Consults Ltd. Please do not use them for modified versions you publish yourself.

## Conduct

Be respectful and constructive. Disagree with ideas, not people. Harassment or personal attacks are
not tolerated in issues, pull requests or any other project space, and may lead to removal from the
project. Report problems to info@dquestanalytics.com.
