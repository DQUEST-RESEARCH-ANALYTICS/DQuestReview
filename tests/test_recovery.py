# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Data Quest Consults Ltd
"""Password reset by email and the confirmed address it relies on."""
import re

import pytest

from tests.test_app import client  # noqa: F401

PW = "secret123"


@pytest.fixture
def mail(client, monkeypatch):
    """Turn email on for this test and collect what would be sent."""
    from dquest import recovery
    monkeypatch.setenv("DQUEST_PUBLIC_URL", "https://review.example.org")
    monkeypatch.setenv("DQUEST_SMTP_HOST", "smtp.example.org")
    sent = []
    monkeypatch.setattr(recovery, "send", lambda to, subject, text: sent.append({"to": to, "subject": subject, "text": text}))
    return sent


def link(msg, kind):
    m = re.search(rf"https://review\.example\.org/#/{kind}/([\w-]+)", msg["text"])
    assert m, msg["text"]
    return m.group(1)


def signup(client, name, email=None):
    r = client.post("/api/register", json={"username": name, "password": PW, "email": email})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_off_without_settings_and_on_the_desktop(client, monkeypatch):
    assert client.get("/api/registration").json()["password_reset"] is False
    assert client.post("/api/password/forgot", json={"login": "x"}).status_code == 404
    monkeypatch.setenv("DQUEST_PUBLIC_URL", "https://review.example.org")
    monkeypatch.setenv("DQUEST_SMTP_HOST", "smtp.example.org")
    assert client.get("/api/registration").json()["password_reset"] is True
    monkeypatch.setenv("DQUEST_DESKTOP", "1")
    assert client.get("/api/registration").json()["password_reset"] is False


def test_full_reset_flow(client, mail):
    h = signup(client, "ann", "Ann@Example.org")
    assert [m["subject"] for m in mail] == ["Confirm your email address for DQuestReview"]
    assert mail[0]["to"] == "Ann@Example.org"
    # not confirmed yet: no reset email, and the reply is the same as for an unknown account
    r1 = client.post("/api/password/forgot", json={"login": "ann"}).json()
    r2 = client.post("/api/password/forgot", json={"login": "nobody"}).json()
    assert r1 == r2 and len(mail) == 1
    me = client.get("/api/me/settings", headers=h).json()
    assert me["email"] == "" and me["pending_email"] == "Ann@Example.org"

    assert client.post("/api/email/verify", json={"token": link(mail[0], "verify")}).json()["username"] == "ann"
    assert client.get("/api/me/settings", headers=h).json()["email"] == "Ann@Example.org"
    assert client.post("/api/email/verify", json={"token": link(mail[0], "verify")}).status_code == 410   # single use

    # by email address, any letter case
    client.post("/api/password/forgot", json={"login": "ann@example.ORG"})
    assert mail[-1]["subject"] == "Reset your DQuestReview password"
    tok = link(mail[-1], "reset")
    assert client.post("/api/password/reset/check", json={"token": tok}).json() == {"username": "ann"}
    assert client.post("/api/password/reset", json={"token": tok, "password": "abc"}).status_code == 400
    assert client.post("/api/password/reset", json={"token": tok, "password": "brand-new-pw"}).json()["ok"]
    assert mail[-1]["subject"] == "Your DQuestReview password was changed"
    assert client.get("/api/me", headers=h).status_code == 401            # signed out everywhere
    assert client.post("/api/password/reset", json={"token": tok, "password": "again-123"}).status_code == 410
    assert client.post("/api/login", json={"username": "ann", "password": PW}).status_code == 401
    assert client.post("/api/login", json={"username": "ann", "password": "brand-new-pw"}).status_code == 200
    from dquest import db
    assert not db.row("SELECT 1 FROM email_tokens WHERE token_hash=?", (tok,))   # only hashes are stored


def test_links_expire_and_only_the_newest_works(client, mail):
    from dquest import db
    signup(client, "bo", "bo@example.org")
    client.post("/api/email/verify", json={"token": link(mail[0], "verify")})
    client.post("/api/password/forgot", json={"login": "bo"})
    client.post("/api/password/forgot", json={"login": "bo"})
    first, second = link(mail[-2], "reset"), link(mail[-1], "reset")
    assert client.post("/api/password/reset/check", json={"token": first}).status_code == 410
    assert client.post("/api/password/reset/check", json={"token": second}).status_code == 200
    db.execute("UPDATE email_tokens SET expires_at=datetime('now', '-1 minute') WHERE kind='reset'")
    assert client.post("/api/password/reset/check", json={"token": second}).status_code == 410
    assert client.post("/api/password/reset/check", json={"token": "made-up"}).status_code == 410


def test_rate_limits(client, mail, monkeypatch):
    signup(client, "cy", "cy@example.org")
    client.post("/api/email/verify", json={"token": link(mail[0], "verify")})
    for _ in range(5):
        assert client.post("/api/password/forgot", json={"login": "cy"}).status_code == 200
    assert sum(m["subject"].startswith("Reset") for m in mail) == 3     # at most 3 an hour per account
    monkeypatch.setenv("DQUEST_MAIL_LIMIT", "6")
    assert client.post("/api/password/forgot", json={"login": "cy"}).status_code == 200
    assert client.post("/api/password/forgot", json={"login": "cy"}).status_code == 429   # per address


def test_changing_and_removing_the_address(client, mail):
    h = signup(client, "di", "di@old.org")
    client.post("/api/email/verify", json={"token": link(mail[0], "verify")})
    assert client.post("/api/me/email", headers=h, json={"email": "di@new.org", "password": "wrong"}).status_code == 403
    assert client.post("/api/me/email", headers=h, json={"email": "not an email", "password": PW}).status_code == 400
    r = client.post("/api/me/email", headers=h, json={"email": "di@new.org", "password": PW}).json()
    assert r == {"ok": True, "email": "di@old.org", "pending_email": "di@new.org"}
    to = {m["to"]: m for m in mail[1:]}
    assert "will change to d*@new.org" in to["di@old.org"]["text"]          # the old address is warned
    client.post("/api/password/forgot", json={"login": "di"})
    assert mail[-1]["to"] == "di@old.org"                                     # still works until confirmed
    client.post("/api/email/verify", json={"token": link(to["di@new.org"], "verify")})
    client.post("/api/password/forgot", json={"login": "di"})
    assert mail[-1]["to"] == "di@new.org"
    client.post("/api/me/email", headers=h, json={"email": "", "password": PW})
    n = len(mail)
    client.post("/api/password/forgot", json={"login": "di"})
    assert len(mail) == n and client.get("/api/me/settings", headers=h).json()["email"] == ""


def test_password_change_needs_current_password_and_signs_out_elsewhere(client, mail):
    h = signup(client, "ed", "ed@example.org")
    client.post("/api/email/verify", json={"token": link(mail[0], "verify")})
    other = client.post("/api/login", json={"username": "ed", "password": PW}).json()["token"]
    r = client.put("/api/me/settings", headers=h, json={"password": "next-pw-1"})
    assert r.status_code == 403
    r = client.put("/api/me/settings", headers=h, json={"password": "next-pw-1", "current_password": PW})
    assert r.status_code == 200
    assert client.get("/api/me", headers=h).status_code == 200                       # this sign-in stays
    assert client.get("/api/me", headers={"Authorization": f"Bearer {other}"}).status_code == 401
    assert mail[-1]["subject"] == "Your DQuestReview password was changed"


def test_deleting_the_account_removes_the_address(client, mail):
    from dquest import db
    h = signup(client, "fi", "fi@example.org")
    client.post("/api/email/verify", json={"token": link(mail[0], "verify")})
    assert client.post("/api/me/delete", headers=h, json={"password": PW, "confirm": "fi"}).json()["ok"]
    assert not db.row("SELECT 1 FROM users WHERE email IS NOT NULL")
    assert not db.row("SELECT 1 FROM email_tokens")
    n = len(mail)
    client.post("/api/password/forgot", json={"login": "fi@example.org"})
    assert len(mail) == n


def test_outbox_folder_and_links_use_the_configured_address(client, tmp_path, monkeypatch):
    monkeypatch.setenv("DQUEST_PUBLIC_URL", "https://review.example.org")
    monkeypatch.setenv("DQUEST_MAIL_OUTBOX", str(tmp_path / "out"))
    client.post("/api/register", json={"username": "gi", "password": PW, "email": "gi@example.org"},
                headers={"Host": "evil.example.com"})
    (eml,) = list((tmp_path / "out").glob("*.eml"))
    text = eml.read_text()
    assert "https://review.example.org/#/verify/" in text and "evil" not in text
    assert "From: DQuestReview <no-reply@review.example.org>" in text
