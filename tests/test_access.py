# Copyright (C) 2026 Data Quest Consults Ltd. All rights reserved.
"""Personal API keys and single sign-on (OpenID Connect)."""
import base64
import json
import time
import urllib.parse

from test_app import auth, client  # noqa: F401  (client is a fixture)

from dquest import main as _main  # noqa: F401,E402  (load the app first)
from dquest import access, db  # noqa: E402


def test_api_keys(client):
    h = auth(client, "kemi")
    k = client.post("/api/me/api-keys", headers=h, json={"name": "R script"}).json()
    assert k["key"].startswith("dqk_")
    assert not db.row("SELECT 1 FROM api_keys WHERE key_hash=?", (k["key"],))        # only a hash is stored
    kh = {"Authorization": f"Bearer {k['key']}"}
    pid = client.post("/api/projects", headers=kh, json={"name": "Made by a script"}).json()["id"]
    assert client.get(f"/api/projects/{pid}", headers=h).json()["my_role"] == "owner"
    keys = client.get("/api/me/api-keys", headers=h).json()
    assert keys[0]["name"] == "R script" and keys[0]["last_used_at"] and "key" not in keys[0]
    # never accepted in a URL, where it would end up in logs
    assert client.get(f"/api/projects?token={k['key']}").status_code == 401
    assert client.delete(f"/api/me/api-keys/{k['id']}", headers=h).status_code == 200
    assert client.get("/api/projects", headers=kh).status_code == 401


def _b64(d):
    return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")


def _sso(client, monkeypatch, claims, domains=""):
    for k, v in {"DQUEST_PUBLIC_URL": "https://review.example.org", "DQUEST_OIDC_ISSUER": "https://idp.example.org",
                 "DQUEST_OIDC_CLIENT_ID": "dq", "DQUEST_OIDC_CLIENT_SECRET": "s3cret", "DQUEST_OIDC_NAME": "OAU account",
                 "DQUEST_OIDC_DOMAINS": domains}.items():
        monkeypatch.setenv(k, v)
    seen = {}

    def fake(url, data=None, headers=None):
        if url.endswith("/.well-known/openid-configuration"):
            return {"authorization_endpoint": "https://idp.example.org/auth", "token_endpoint": "https://idp.example.org/token"}
        seen["token_request"] = data
        return {"id_token": "h." + _b64(claims | {"nonce": seen["nonce"]}) + ".sig"}
    monkeypatch.setattr(access, "_http_json", fake)
    access._discovery.clear()
    r = client.get("/api/sso/start", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"].startswith("https://idp.example.org/auth?")
    q = dict(urllib.parse.parse_qsl(r.headers["location"].split("?", 1)[1]))
    assert q["redirect_uri"] == "https://review.example.org/api/sso/callback" and q["client_id"] == "dq"
    seen["nonce"] = q["nonce"]
    r = client.get(f"/api/sso/callback?code=abc&state={q['state']}", follow_redirects=False)
    return r, q, seen


def _claims(**kw):
    return {"iss": "https://idp.example.org", "aud": "dq", "exp": time.time() + 300, "sub": "u-123",
            "email": "ada.obi@oauife.edu.ng", "email_verified": True, "name": "Ada Obi"} | kw


def test_sso_sign_in_creates_and_reuses_account(client, monkeypatch):
    assert client.get("/api/registration").json()["sso"]["enabled"] is False
    r, q, seen = _sso(client, monkeypatch, _claims(), domains="oauife.edu.ng")
    assert client.get("/api/registration").json()["sso"] == {"enabled": True, "name": "OAU account"}
    assert seen["token_request"]["client_secret"] == "s3cret"
    loc = r.headers["location"]
    assert loc.startswith("/#/sso/") and "token" not in loc
    code = loc.rsplit("/", 1)[1]
    d = client.post("/api/sso/exchange", json={"code": code}).json()
    assert d["user"]["username"] == "ada.obi" and d["user"]["display_name"] == "Ada Obi"
    assert client.get("/api/projects", headers={"Authorization": f"Bearer {d['token']}"}).status_code == 200
    assert client.post("/api/sso/exchange", json={"code": code}).status_code == 400          # one use only
    assert client.get(f"/api/sso/callback?code=abc&state={q['state']}", follow_redirects=False).headers["location"].startswith("/#/login?sso_error=")
    # signing in again finds the same account
    r2, _, _ = _sso(client, monkeypatch, _claims(), domains="oauife.edu.ng")
    d2 = client.post("/api/sso/exchange", json={"code": r2.headers["location"].rsplit("/", 1)[1]}).json()
    assert d2["user"]["id"] == d["user"]["id"]


def test_sso_rejects_bad_tokens_and_other_domains(client, monkeypatch):
    for claims, domains in [(_claims(aud="someone-else"), ""), (_claims(iss="https://evil.example"), ""),
                            (_claims(exp=time.time() - 10), ""), (_claims(email="x@gmail.com"), "oauife.edu.ng")]:
        r, _, _ = _sso(client, monkeypatch, claims, domains)
        assert r.headers["location"].startswith("/#/login?sso_error="), claims
    assert db.row("SELECT COUNT(*) n FROM sso_identities")["n"] == 0
