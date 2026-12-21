# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Data Quest Consults Ltd
"""Settings for a public, hosted server: consent at sign-up, attempt limits, quotas, session expiry."""
import io

from tests.test_app import auth, client  # noqa: F401

PW = "secret123"


def test_terms_consent_required_when_links_set(client, monkeypatch):
    monkeypatch.setenv("DQUEST_TERMS_URL", "https://example.org/terms")
    monkeypatch.setenv("DQUEST_PRIVACY_URL", "https://example.org/privacy")
    info = client.get("/api/registration").json()
    assert info["privacy_url"] == "https://example.org/privacy"
    r = client.post("/api/register", json={"username": "ann", "password": PW})
    assert r.status_code == 400 and "agree" in r.json()["detail"]
    assert client.post("/api/register", json={"username": "ann", "password": PW, "agree": True}).status_code == 200
    from dquest import db
    assert db.row("SELECT agreed_at FROM users WHERE username='ann'")["agreed_at"]


def test_login_and_signup_limits(client, monkeypatch):
    monkeypatch.setenv("DQUEST_LOGIN_LIMIT", "3")
    monkeypatch.setenv("DQUEST_SIGNUP_LIMIT", "2")
    auth(client, "ann")
    for _ in range(3):
        assert client.post("/api/login", json={"username": "ann", "password": "bad"}).status_code == 401
    r = client.post("/api/login", json={"username": "ann", "password": PW})
    assert r.status_code == 429      # locked out for 15 minutes even with the right password
    assert client.post("/api/register", json={"username": "bo", "password": PW}).status_code == 200
    assert client.post("/api/register", json={"username": "cy", "password": PW}).status_code == 429


def test_quotas_and_review_cap(client, monkeypatch):
    monkeypatch.setenv("DQUEST_MAX_REVIEWS", "1")
    monkeypatch.setenv("DQUEST_REVIEW_QUOTA_MB", "1")
    monkeypatch.setenv("DQUEST_MAX_UPLOAD_MB", "2")
    h = auth(client, "ann")
    pid = client.post("/api/projects", headers=h, json={"name": "One"}).json()["id"]
    assert client.post("/api/projects", headers=h, json={"name": "Two"}).status_code == 403
    csv = "title,abstract\n" + "\n".join(f"Paper {i},x" for i in range(3))
    client.post(f"/api/projects/{pid}/import", headers=h, files={"file": ("a.csv", io.BytesIO(csv.encode()), "text/csv")})
    ids = [r["id"] for r in client.get(f"/api/projects/{pid}/refs", headers=h).json()["items"]]
    pdf = b"%PDF-1.4 " + b"0" * (700 * 1024)
    up = lambda rid, data: client.post(f"/api/projects/{pid}/refs/{rid}/pdf", headers=h, files={"file": ("x.pdf", data, "application/pdf")})
    assert up(ids[0], pdf).status_code == 200
    assert up(ids[0], pdf).status_code == 200            # replacing the same PDF does not count twice
    assert up(ids[1], pdf).status_code == 413            # 1.4 MB would exceed the 1 MB review quota
    assert up(ids[2], b"%PDF" + b"0" * (3 * 1024 * 1024)).status_code == 413   # over the 2 MB upload limit


def test_sessions_expire(client, monkeypatch):
    h = auth(client, "ann")
    from dquest import db
    db.execute("UPDATE sessions SET created_at=datetime('now', '-40 days')")
    assert client.get("/api/me", headers=h).status_code == 200       # no expiry configured
    monkeypatch.setenv("DQUEST_SESSION_DAYS", "30")
    assert client.get("/api/me", headers=h).status_code == 401


def test_health_check_for_uptime_monitors(client, tmp_path, monkeypatch):
    import os
    import time
    from dquest import admin
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok" and r.json()["database"] == "ok"
    assert "last_backup_hours" not in r.json()            # no backups folder yet (desktop)
    assert admin.main(["backup", str(tmp_path / "backups"), "3"]) == 0
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["last_backup_hours"] < 1
    old = time.time() - 40 * 3600                          # newest backup 40 hours old
    for f in (tmp_path / "backups").glob("dquest-*.db"):
        os.utime(f, (old, old))
    body = client.get("/api/health").json()
    assert body["status"] == "degraded" and "backup overdue" in body["problems"]
    monkeypatch.setenv("DQUEST_HEALTH_BACKUP_HOURS", "48")
    monkeypatch.setenv("DQUEST_HEALTH_MIN_FREE_PCT", "100")   # any disk counts as nearly full
    body = client.get("/api/health").json()
    assert body["problems"] == ["disk nearly full"]
    assert not any(k in str(body) for k in (str(tmp_path), "users", "alice"))   # nothing identifying


def test_backup_copy_is_private_and_self_contained(client, tmp_path):
    import sqlite3
    from dquest import admin
    client.post("/api/register", json={"username": "ann", "password": PW})
    assert admin.main(["backup", str(tmp_path / "b"), "2"]) == 0
    (copy,) = list((tmp_path / "b").glob("dquest-*.db"))
    assert oct(copy.stat().st_mode & 0o777) == "0o600"
    con = sqlite3.connect(copy)
    assert con.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    assert con.execute("SELECT username FROM users").fetchone()[0] == "ann"


def test_security_headers(client):
    page = client.get("/")
    csp = page.headers["content-security-policy"]
    assert "script-src 'self';" in csp and "unsafe-eval" not in csp and "frame-ancestors 'self'" in csp
    assert page.headers["x-frame-options"] == "SAMEORIGIN"       # not DENY: PDFs open in frames on our own pages
    api = client.get("/api/registration")
    assert api.headers["x-content-type-options"] == "nosniff" and "content-security-policy" not in api.headers
    assert "content-security-policy" not in client.get("/docs").headers   # API docs load scripts from a CDN
    assert client.get("/static/app.js").headers["referrer-policy"] == "same-origin"
