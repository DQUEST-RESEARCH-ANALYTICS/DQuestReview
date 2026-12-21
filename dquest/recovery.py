# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Data Quest Consults Ltd
"""Password reset by email, and the confirmed email address it needs.

A person adds an email address to their account; it is used only after they confirm it through a link
sent to it (users.email holds only confirmed addresses; one waiting for confirmation lives in its token). "Forgot password?" then emails a single-use link, valid for 30 minutes, to that confirmed
address. Only a SHA-256 hash of each link's token is stored. The site's reply never says whether an
account or address exists, and requests are rate-limited per address and per account.

Off unless the server is set up to send email (never in the desktop app). Settings:
  DQUEST_PUBLIC_URL     the site's address, e.g. https://review.example.com (links are built from this,
                        never from the request, so a forged Host header cannot redirect them)
  DQUEST_SMTP_HOST, DQUEST_SMTP_PORT (587), DQUEST_SMTP_USER, DQUEST_SMTP_PASSWORD
  DQUEST_SMTP_TLS       starttls (default), ssl (the default on port 465) or none
  DQUEST_MAIL_FROM      e.g. "DQuestReview <no-reply@example.com>" (default no-reply@ the site's domain)
  DQUEST_MAIL_OUTBOX    a folder: write emails there as .eml files instead of sending (for testing)
"""
import datetime as dt
import hashlib
import logging
import os
import re
import secrets
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel

from . import db, limits
from . import main as M

router = APIRouter()
log = logging.getLogger("dquest.mail")

RESET_MINUTES = 30
VERIFY_HOURS = 24
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------------------------------------------------------------- settings and sending
def public_url() -> str:
    return os.environ.get("DQUEST_PUBLIC_URL", "").strip().rstrip("/")


def mail_from() -> str:
    v = os.environ.get("DQUEST_MAIL_FROM", "").strip()
    return v or f"DQuestReview <no-reply@{urlparse(public_url()).hostname or 'localhost'}>"


def enabled() -> bool:
    if os.environ.get("DQUEST_DESKTOP") == "1" or not public_url().startswith(("https://", "http://")):
        return False
    return bool(os.environ.get("DQUEST_SMTP_HOST", "").strip() or os.environ.get("DQUEST_MAIL_OUTBOX", "").strip())


def site_name() -> str:
    return urlparse(public_url()).hostname or "DQuestReview"


def send(to: str, subject: str, text: str):
    """Send one plain-text email. Raises on failure (callers in the background log it)."""
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = mail_from(), to, subject
    msg["Date"] = formatdate(usegmt=True)
    msg["Message-ID"] = make_msgid(domain=parseaddr(mail_from())[1].rpartition("@")[2] or None)
    msg["Auto-Submitted"] = "auto-generated"
    msg.set_content(text)
    outbox = os.environ.get("DQUEST_MAIL_OUTBOX", "").strip()
    if outbox:
        Path(outbox).mkdir(parents=True, exist_ok=True)
        name = f"{dt.datetime.now(dt.timezone.utc):%Y%m%d-%H%M%S}-{secrets.token_hex(3)}.eml"
        (Path(outbox) / name).write_bytes(bytes(msg))
        return
    host = os.environ["DQUEST_SMTP_HOST"].strip()
    port = int(os.environ.get("DQUEST_SMTP_PORT", "587") or 587)
    mode = (os.environ.get("DQUEST_SMTP_TLS", "") or ("ssl" if port == 465 else "starttls")).lower()
    user, pw = os.environ.get("DQUEST_SMTP_USER", ""), os.environ.get("DQUEST_SMTP_PASSWORD", "")
    ctx = ssl.create_default_context()
    if mode == "ssl":
        server = smtplib.SMTP_SSL(host, port, timeout=20, context=ctx)
    else:
        server = smtplib.SMTP(host, port, timeout=20)
    with server:
        if mode == "starttls":
            server.starttls(context=ctx)
        if user:
            server.login(user, pw)
        server.send_message(msg)


def _send_quietly(to: str, subject: str, text: str):
    try:
        send(to, subject, text)
    except Exception as e:      # never show mail errors to the person asking (it would reveal accounts)
        log.error("Could not send email %r: %s", subject, e)


def _footer() -> str:
    return f"\n\n-- \nDQuestReview at {public_url()}\nThis is an automatic message; replies are not read.\n"


# ---------------------------------------------------------------- single-use tokens
def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _new_token(user_id: int, kind: str, email: str, minutes: int) -> str:
    db.execute("DELETE FROM email_tokens WHERE user_id=? AND kind=? AND used_at IS NULL", (user_id, kind))
    db.execute("DELETE FROM email_tokens WHERE expires_at < datetime('now', '-7 days')")
    token = secrets.token_urlsafe(32)
    db.execute("INSERT INTO email_tokens(token_hash, user_id, kind, email, expires_at) "
               "VALUES (?,?,?,?, datetime('now', ?))", (_hash(token), user_id, kind, email, f"+{int(minutes)} minutes"))
    return token


def _valid_token(token: str, kind: str) -> Optional[dict]:
    if not token or len(token) > 200:
        return None
    return db.row("""SELECT t.*, u.username, u.display_name, u.email AS user_email, u.email_verified_at
                     FROM email_tokens t JOIN users u ON u.id=t.user_id
                     WHERE t.token_hash=? AND t.kind=? AND t.used_at IS NULL AND t.expires_at > datetime('now')
                       AND COALESCE(u.deleted, 0)=0""", (_hash(token), kind))


def _use(token_row: dict):
    db.execute("UPDATE email_tokens SET used_at=datetime('now') WHERE token_hash=?", (token_row["token_hash"],))


def mask(email: str) -> str:
    name, _, domain = (email or "").partition("@")
    return f"{name[:1]}{'*' * max(1, len(name) - 1)}@{domain}" if domain else ""


# ---------------------------------------------------------------- emails
def send_verification(bg: BackgroundTasks, user: dict, email: str):
    token = _new_token(user["id"], "verify", email, VERIFY_HOURS * 60)
    bg.add_task(_send_quietly, email, "Confirm your email address for DQuestReview",
                f"Hello {user['display_name']},\n\n"
                f"Please confirm that this address belongs to your DQuestReview account \"{user['username']}\" "
                f"on {site_name()}. It will be used only to help you reset a forgotten password and to tell "
                f"you about changes to your sign-in details.\n\n"
                f"Confirm your address:\n{public_url()}/#/verify/{token}\n\n"
                f"The link works once and expires in {VERIFY_HOURS} hours. If you did not add this address, "
                f"ignore this email and nothing will change." + _footer())


def notify_password_changed(bg: BackgroundTasks, user_id: int):
    u = db.row("SELECT username, display_name, email, email_verified_at FROM users WHERE id=?", (user_id,))
    if not (enabled() and u and u["email"] and u["email_verified_at"]):
        return
    when = dt.datetime.now(dt.timezone.utc).strftime("%d %B %Y at %H:%M UTC")
    bg.add_task(_send_quietly, u["email"], "Your DQuestReview password was changed",
                f"Hello {u['display_name']},\n\nThe password for your DQuestReview account \"{u['username']}\" on "
                f"{site_name()} was changed on {when}. You have been signed out on your other devices.\n\n"
                f"If you did not do this, reset your password now at {public_url()}/#/forgot and tell the "
                f"site administrator." + _footer())


# ---------------------------------------------------------------- endpoints: forgotten password
class ForgotIn(BaseModel):
    login: str = ""          # username or email address


class ResetIn(BaseModel):
    token: str = ""
    password: str = ""


GENERIC = ("If an account with a confirmed email address matches, we have sent it a link to choose a new password. "
           f"Check your inbox and spam folder. The link expires in {RESET_MINUTES} minutes.")


def _require_enabled():
    if not enabled():
        raise HTTPException(404, "Password reset by email is not set up on this site. Ask the site administrator "
                                 "to reset your password.")


@router.post("/api/password/forgot")
def forgot_password(body: ForgotIn, request: Request, bg: BackgroundTasks):
    _require_enabled()
    limits.mail_guard(M.client_ip(request))
    q = body.login.strip().lower()[:254]
    users = db.rows("""SELECT id, username, display_name, email FROM users
                       WHERE COALESCE(deleted, 0)=0 AND email IS NOT NULL AND email_verified_at IS NOT NULL
                         AND (username=? OR lower(email)=?)""", (q, q)) if q else []
    for u in users:
        if not limits.mail_quota("reset", u["id"]):
            continue
        token = _new_token(u["id"], "reset", u["email"], RESET_MINUTES)
        bg.add_task(_send_quietly, u["email"], "Reset your DQuestReview password",
                    f"Hello {u['display_name']},\n\nSomeone, hopefully you, asked to reset the password for your "
                    f"DQuestReview account \"{u['username']}\" on {site_name()}.\n\n"
                    f"Choose a new password here:\n{public_url()}/#/reset/{token}\n\n"
                    f"The link works once and expires in {RESET_MINUTES} minutes. If you did not ask for this, "
                    f"ignore this email: your password has not changed." + _footer())
    return {"ok": True, "message": GENERIC}


@router.post("/api/password/reset/check")
def check_reset_link(body: ResetIn):
    t = _valid_token(body.token, "reset")
    if not t:
        raise HTTPException(410, "This link has expired or has already been used. Ask for a new one.")
    return {"username": t["username"]}


@router.post("/api/password/reset")
def reset_password(body: ResetIn, bg: BackgroundTasks):
    t = _valid_token(body.token, "reset")
    if not t:
        raise HTTPException(410, "This link has expired or has already been used. Ask for a new one.")
    if len(body.password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters")
    _use(t)
    db.execute("UPDATE users SET pw_hash=? WHERE id=?", (M._hash_pw(body.password), t["user_id"]))
    db.execute("DELETE FROM sessions WHERE user_id=?", (t["user_id"],))
    db.execute("DELETE FROM email_tokens WHERE user_id=? AND kind='reset' AND used_at IS NULL", (t["user_id"],))
    limits.login_clear_user(t["username"])
    notify_password_changed(bg, t["user_id"])
    return {"ok": True, "username": t["username"]}


# ---------------------------------------------------------------- endpoints: the account's email address
class EmailIn(BaseModel):
    email: str = ""
    password: str = ""


class TokenIn(BaseModel):
    token: str = ""


def clean_email(e: str) -> str:
    e = (e or "").strip()
    if e and (len(e) > 254 or not EMAIL_RE.match(e)):
        raise HTTPException(400, "That does not look like an email address")
    return e


def pending_email(user_id: int) -> str:
    """An address waiting to be confirmed (it replaces the confirmed one only when confirmed)."""
    r = db.row("SELECT email FROM email_tokens WHERE user_id=? AND kind='verify' AND used_at IS NULL "
               "AND expires_at > datetime('now') ORDER BY created_at DESC LIMIT 1", (user_id,))
    return r["email"] if r else ""


@router.post("/api/me/email")
def set_my_email(body: EmailIn, request: Request, bg: BackgroundTasks, user=Depends(M.current_user)):
    """Add, change or remove the address used for password resets. Needs the current password.
    A new address is used only once it is confirmed; until then any confirmed address keeps working."""
    _require_enabled()
    full = db.row("SELECT * FROM users WHERE id=?", (user["id"],))
    if not M._check_pw(body.password, full["pw_hash"]):
        raise HTTPException(403, "Wrong password")
    new = clean_email(body.email)
    old = full["email"] if full["email_verified_at"] else ""
    if new and new.lower() == old.lower():
        db.execute("DELETE FROM email_tokens WHERE user_id=? AND kind='verify' AND used_at IS NULL", (user["id"],))
        return {"ok": True, "email": old, "pending_email": ""}
    if not new:
        db.execute("UPDATE users SET email=NULL, email_verified_at=NULL WHERE id=?", (user["id"],))
        db.execute("DELETE FROM email_tokens WHERE user_id=? AND used_at IS NULL", (user["id"],))
    else:
        limits.mail_guard(M.client_ip(request))
        if not limits.mail_quota("verify", user["id"]):
            raise HTTPException(429, "Several confirmation emails were sent in the last hour. Try again later.")
        send_verification(bg, full, new)
    if old:
        bg.add_task(_send_quietly, old, "The email address on your DQuestReview account is changing",
                    f"Hello {full['display_name']},\n\nThe email address for password resets on your DQuestReview "
                    f"account \"{full['username']}\" on {site_name()} "
                    + (f"will change to {mask(new)} once that address is confirmed. Until then, this address "
                       f"keeps working." if new else "was removed.")
                    + "\n\nIf you did not do this, sign in and change your password, and tell the site administrator."
                    + _footer())
    return {"ok": True, "email": old if new else "", "pending_email": new}


@router.post("/api/me/email/resend")
def resend_confirmation(request: Request, bg: BackgroundTasks, user=Depends(M.current_user)):
    _require_enabled()
    pending = pending_email(user["id"])
    if not pending:
        raise HTTPException(400, "There is no address waiting to be confirmed.")
    limits.mail_guard(M.client_ip(request))
    if not limits.mail_quota("verify", user["id"]):
        raise HTTPException(429, "Several confirmation emails were sent in the last hour. Check your spam folder, "
                                 "or try again later.")
    send_verification(bg, db.row("SELECT * FROM users WHERE id=?", (user["id"],)), pending)
    return {"ok": True}


@router.post("/api/email/verify")
def verify_email(body: TokenIn):
    t = _valid_token(body.token, "verify")
    if not t:
        raise HTTPException(410, "This confirmation link has expired or has already been used. "
                                 "Sign in and send a new one from Your account.")
    _use(t)
    db.execute("UPDATE users SET email=?, email_verified_at=datetime('now') WHERE id=?", (t["email"], t["user_id"]))
    return {"ok": True, "email": t["email"], "username": t["username"]}
