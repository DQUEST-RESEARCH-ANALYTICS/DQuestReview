# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Data Quest Consults Ltd
"""Limits for a public, hosted DQuestReview. Every limit is off unless its setting is given, so the
desktop app and private servers behave as before.

Settings (environment variables, e.g. in /etc/dquest/dquest.env):
  DQUEST_MAX_UPLOAD_MB     largest file accepted for an import or a PDF (default 100)
  DQUEST_REVIEW_QUOTA_MB   PDF storage allowed per review
  DQUEST_MAX_REVIEWS       reviews one person may create
  DQUEST_SESSION_DAYS      sign-ins expire after this many days
  DQUEST_LOGIN_LIMIT       failed sign-ins allowed per address and username in 15 minutes (default 10)
  DQUEST_SIGNUP_LIMIT      accounts one address may create per hour (default 20, so a class on one
                           network can still sign up together)
  DQUEST_MAIL_LIMIT        password-reset and confirmation emails one address may ask for per hour
                           (default 10; each account also gets at most 3 an hour)
  DQUEST_TERMS_URL, DQUEST_PRIVACY_URL
                           links shown at sign-up; when set, new users must agree to them
"""
import os
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException

MB = 1024 * 1024


def _int(name, default=None):
    v = os.environ.get(name, "").strip()
    try:
        return int(v) if v else default
    except ValueError:
        return default


def max_upload_bytes() -> int:
    return _int("DQUEST_MAX_UPLOAD_MB", 100) * MB


def check_upload(data: bytes):
    if len(data) > max_upload_bytes():
        raise HTTPException(413, f"That file is larger than the {max_upload_bytes() // MB} MB limit on this site.")


def check_review_quota(pdf_dir, pid: int, adding: int, replacing: int = 0):
    quota = _int("DQUEST_REVIEW_QUOTA_MB")
    if not quota:
        return
    used = sum(f.stat().st_size for f in pdf_dir.glob(f"{int(pid)}_*.pdf"))
    if used - replacing + adding > quota * MB:
        raise HTTPException(413, f"This review has used its {quota} MB of PDF storage on this site. "
                                 "Remove PDFs you no longer need, or use the desktop app for large reviews.")


def check_review_count(n_created: int):
    cap = _int("DQUEST_MAX_REVIEWS")
    if cap and n_created >= cap:
        raise HTTPException(403, f"Each account can create up to {cap} reviews on this site. Delete one you no longer need.")


def session_days():
    return _int("DQUEST_SESSION_DAYS")


def legal_links() -> dict:
    return {"terms_url": os.environ.get("DQUEST_TERMS_URL", "").strip(),
            "privacy_url": os.environ.get("DQUEST_PRIVACY_URL", "").strip()}


# ---------------------------------------------------------------- attempt limits (in memory, per process)
class _Window:
    def __init__(self):
        self.hits = defaultdict(deque)
        self.lock = threading.Lock()

    def count(self, key, seconds):
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > seconds:
                q.popleft()
            return len(q)

    def add(self, key):
        with self.lock:
            self.hits[key].append(time.monotonic())

    def clear(self, key):
        with self.lock:
            self.hits.pop(key, None)


_logins = _Window()
_signups = _Window()
_mails = _Window()
LOGIN_WINDOW = 15 * 60


def login_guard(ip: str, username: str):
    key = (ip, username)
    if _logins.count(key, LOGIN_WINDOW) >= _int("DQUEST_LOGIN_LIMIT", 10) \
            or _logins.count((ip, "*"), LOGIN_WINDOW) >= 5 * _int("DQUEST_LOGIN_LIMIT", 10):
        raise HTTPException(429, "Too many failed sign-in attempts. Wait 15 minutes and try again.")


def login_failed(ip: str, username: str):
    _logins.add((ip, username))
    _logins.add((ip, "*"))


def login_ok(ip: str, username: str):
    _logins.clear((ip, username))


def login_clear_user(username: str):
    """After a password reset, earlier failed attempts on that account no longer count."""
    with _logins.lock:
        for key in [k for k in _logins.hits if k[1] == username]:
            _logins.hits.pop(key, None)


def signup_guard(ip: str):
    if _signups.count(ip, 3600) >= _int("DQUEST_SIGNUP_LIMIT", 20):
        raise HTTPException(429, "Too many new accounts from this address. Try again later.")


def signup_done(ip: str):
    _signups.add(ip)


def mail_guard(ip: str):
    """Requests from one address for password-reset or confirmation emails."""
    if _mails.count(("ip", ip), 3600) >= _int("DQUEST_MAIL_LIMIT", 10):
        raise HTTPException(429, "Too many requests from this address. Try again in an hour.")
    _mails.add(("ip", ip))


def mail_quota(kind: str, user_id: int, per_hour: int = 3) -> bool:
    """True (and counted) if this account may be sent another email of this kind this hour."""
    key = (kind, user_id)
    if _mails.count(key, 3600) >= per_hour:
        return False
    _mails.add(key)
    return True


def reset():
    """For tests."""
    for w in (_logins, _signups, _mails):
        with w.lock:
            w.hits.clear()
