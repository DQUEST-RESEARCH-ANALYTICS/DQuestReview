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
