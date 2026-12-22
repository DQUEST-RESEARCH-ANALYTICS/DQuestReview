# Copyright (C) 2026 Data Quest Consults Ltd. All rights reserved.
"""Personal API keys and single sign-on (OpenID Connect).

API keys let a person's scripts call the same REST API the app uses (documented at /docs), sending
`Authorization: Bearer dqk_...`. Only a hash of each key is stored; the key is shown once.

Single sign-on lets people sign in with their university or company account. It works with any
OpenID Connect provider, such as Microsoft Entra ID, Google Workspace, Okta or Keycloak. Settings:
  DQUEST_PUBLIC_URL          the site's address; the provider redirects to <it>/api/sso/callback
  DQUEST_OIDC_ISSUER         e.g. https://login.microsoftonline.com/<tenant id>/v2.0
  DQUEST_OIDC_CLIENT_ID, DQUEST_OIDC_CLIENT_SECRET
  DQUEST_OIDC_NAME           the sign-in button's label (default "your organisation's account")
  DQUEST_OIDC_DOMAINS        optional, comma-separated email domains allowed to sign in, e.g. oauife.edu.ng
New people signing in this way get an account automatically, whatever DQUEST_REGISTRATION says,
because the organisation's own sign-in has already checked who they are.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import time
import urllib.parse
import urllib.request
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from . import db, recovery
from . import main as M

router = APIRouter()
KEY_PREFIX = "dqk_"
MAX_KEYS = 10


def _hash(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


# ---------------------------------------------------------------- API keys
def user_for_key(key: str) -> Optional[int]:
    r = db.row("SELECT k.id, k.user_id FROM api_keys k JOIN users u ON u.id=k.user_id "
               "WHERE k.key_hash=? AND COALESCE(u.deleted, 0)=0", (_hash(key),))
    if not r:
        return None
    db.execute("UPDATE api_keys SET last_used_at=CURRENT_TIMESTAMP WHERE id=?", (r["id"],))
    return r["user_id"]


class KeyIn(BaseModel):
    name: str = ""


@router.get("/api/me/api-keys")
def list_keys(user=Depends(M.current_user)):
    return db.rows("SELECT id, name, prefix, created_at, last_used_at FROM api_keys WHERE user_id=? ORDER BY id DESC", (user["id"],))


@router.post("/api/me/api-keys")
def create_key(body: KeyIn, user=Depends(M.current_user)):
    if db.row("SELECT COUNT(*) n FROM api_keys WHERE user_id=?", (user["id"],))["n"] >= MAX_KEYS:
        raise HTTPException(400, f"You can have up to {MAX_KEYS} API keys. Revoke one you no longer use.")
    key = KEY_PREFIX + secrets.token_urlsafe(32)
    name = body.name.strip()[:80] or "API key"
    kid = db.execute("INSERT INTO api_keys(user_id, name, key_hash, prefix) VALUES (?,?,?,?)",
                     (user["id"], name, _hash(key), key[:10])).lastrowid
    return {"id": kid, "name": name, "key": key}


@router.delete("/api/me/api-keys/{kid}")
def revoke_key(kid: int, user=Depends(M.current_user)):
    db.execute("DELETE FROM api_keys WHERE id=? AND user_id=?", (kid, user["id"]))
    return {"ok": True}


# ---------------------------------------------------------------- single sign-on (OpenID Connect)
def sso_settings() -> Optional[dict]:
    issuer = os.environ.get("DQUEST_OIDC_ISSUER", "").strip().rstrip("/")
    cid = os.environ.get("DQUEST_OIDC_CLIENT_ID", "").strip()
    secret = os.environ.get("DQUEST_OIDC_CLIENT_SECRET", "").strip()
    if not (issuer and cid and secret and recovery.public_url()):
        return None
    domains = [d.strip().lower().lstrip("@") for d in os.environ.get("DQUEST_OIDC_DOMAINS", "").split(",") if d.strip()]
    return {"issuer": issuer, "client_id": cid, "client_secret": secret, "domains": domains,
            "name": os.environ.get("DQUEST_OIDC_NAME", "").strip() or "your organisation's account",
            "redirect_uri": recovery.public_url() + "/api/sso/callback"}


def sso_info() -> dict:
    s = sso_settings()
    return {"enabled": bool(s), "name": s["name"] if s else ""}


_discovery = {}


def _http_json(url: str, data: Optional[dict] = None, headers: Optional[dict] = None) -> dict:
    """GET (or POST a form) and return JSON. Kept in one function so tests can replace it."""
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"Accept": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


def discovery(issuer: str) -> dict:
    d = _discovery.get(issuer)
    if not d or d["_at"] < time.time() - 3600:
        d = _http_json(issuer + "/.well-known/openid-configuration") | {"_at": time.time()}
        _discovery[issuer] = d
    return d


def _b64json(part: str) -> dict:
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))


def _new_state(kind: str, data: dict) -> str:
    db.execute("DELETE FROM sso_states WHERE created_at < datetime('now', '-15 minutes')")
    tok = secrets.token_urlsafe(32)
    db.execute("INSERT INTO sso_states(state_hash, kind, data) VALUES (?,?,?)", (_hash(tok), kind, json.dumps(data)))
    return tok


def _take_state(kind: str, tok: str) -> Optional[dict]:
    r = db.row("SELECT data FROM sso_states WHERE state_hash=? AND kind=? AND created_at >= datetime('now', '-15 minutes')",
               (_hash(tok or ""), kind))
    db.execute("DELETE FROM sso_states WHERE state_hash=?", (_hash(tok or ""),))
    return json.loads(r["data"]) if r else None


@router.get("/api/sso/start")
def sso_start():
    s = sso_settings()
    if not s:
        raise HTTPException(404, "Single sign-on is not set up on this site")
    nonce = secrets.token_urlsafe(16)
    state = _new_state("state", {"nonce": nonce})
    q = urllib.parse.urlencode({"response_type": "code", "client_id": s["client_id"], "redirect_uri": s["redirect_uri"],
                                "scope": "openid email profile", "state": state, "nonce": nonce})
    return RedirectResponse(discovery(s["issuer"])["authorization_endpoint"] + "?" + q, status_code=302)


def _fail(msg: str):
    return RedirectResponse("/#/login?sso_error=" + urllib.parse.quote(msg), status_code=302)


@router.get("/api/sso/callback")
def sso_callback(code: str = "", state: str = "", error: str = ""):
    s = sso_settings()
    if not s:
        raise HTTPException(404, "Single sign-on is not set up on this site")
    if error:
        return _fail("Sign-in was cancelled or refused by your organisation.")
    st = _take_state("state", state)
    if not st or not code:
        return _fail("That sign-in link has expired. Please try again.")
    d = discovery(s["issuer"])
    try:
        tok = _http_json(d["token_endpoint"], {"grant_type": "authorization_code", "code": code, "redirect_uri": s["redirect_uri"],
                                               "client_id": s["client_id"], "client_secret": s["client_secret"]})
        claims = _b64json(tok["id_token"].split(".")[1])
    except Exception:
        return _fail("Your organisation's sign-in did not answer. Please try again.")
    # The ID token comes straight from the provider's token endpoint over TLS, so its issuer is checked
    # by TLS (OpenID Connect Core 3.1.3.7); the claims are still checked here.
    aud = claims.get("aud")
    if (claims.get("iss", "").rstrip("/") != s["issuer"] or s["client_id"] not in (aud if isinstance(aud, list) else [aud])
            or float(claims.get("exp", 0)) < time.time() or claims.get("nonce") != st["nonce"] or not claims.get("sub")):
        return _fail("The sign-in could not be verified. Please try again.")
    email = (claims.get("email") or claims.get("preferred_username") or "").strip().lower()
    if s["domains"] and email.rsplit("@", 1)[-1] not in s["domains"]:
        return _fail("This site only accepts accounts from " + ", ".join(s["domains"]) + ".")
    uid = _sso_user(s["issuer"], claims["sub"], email, claims.get("name") or "", bool(claims.get("email_verified", True)))
    if uid is None:
        return _fail("This account has been deleted.")
    code2 = _new_state("login", {"user_id": uid})
    return RedirectResponse("/#/sso/" + code2, status_code=302)


def _sso_user(issuer: str, sub: str, email: str, name: str, verified: bool) -> Optional[int]:
    r = db.row("SELECT i.user_id, COALESCE(u.deleted, 0) AS deleted FROM sso_identities i JOIN users u ON u.id=i.user_id "
               "WHERE i.issuer=? AND i.subject=?", (issuer, sub))
    if r:
        return None if r["deleted"] else r["user_id"]
    u = db.row("SELECT id FROM users WHERE email=? AND email_verified_at IS NOT NULL AND COALESCE(deleted, 0)=0", (email,)) \
        if email and verified else None
    if u:
        uid = u["id"]                       # someone who already confirmed this address: link the accounts
    else:
        base = re.sub(r"[^a-z0-9._-]", "", email.split("@")[0])
        if len(base) < 2 or base.startswith("deleted-"):
            base = "user"
        username, n = base[:30], 1
        while db.row("SELECT 1 FROM users WHERE username=?", (username,)):
            n += 1
            username = f"{base[:26]}{n}"
        uid = M.create_user(username, secrets.token_urlsafe(24), (name or username)[:80])
        if email:
            db.execute("UPDATE users SET email=?, email_verified_at=CASE WHEN ? THEN CURRENT_TIMESTAMP END WHERE id=?",
                       (email, 1 if verified else 0, uid))
    db.execute("INSERT INTO sso_identities(issuer, subject, user_id) VALUES (?,?,?)", (issuer, sub, uid))
    return uid


class ExchangeIn(BaseModel):
    code: str


@router.post("/api/sso/exchange")
def sso_exchange(body: ExchangeIn):
    """Swap the one-time code from the sign-in redirect for a session, so no session token is put in a URL."""
    st = _take_state("login", body.code)
    if not st:
        raise HTTPException(400, "That sign-in link has expired. Please sign in again.")
    u = db.row("SELECT id, username, display_name FROM users WHERE id=? AND COALESCE(deleted, 0)=0", (st["user_id"],))
    if not u:
        raise HTTPException(400, "This account has been deleted.")
    token = secrets.token_urlsafe(32)
    db.execute("INSERT INTO sessions(token, user_id) VALUES (?,?)", (token, u["id"]))
    return {"token": token, "user": u}
