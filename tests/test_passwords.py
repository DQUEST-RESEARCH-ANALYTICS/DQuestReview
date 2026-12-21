# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Data Quest Consults Ltd
"""Password hashing: Argon2id for new passwords, older PBKDF2 hashes upgraded at sign-in."""
import hashlib
import time

from tests.test_app import client  # noqa: F401


def legacy_hash(pw, salt="0123456789abcdef"):
    return f"{salt}${hashlib.pbkdf2_hmac('sha256', pw.encode(), salt.encode(), 200_000).hex()}"


def test_new_passwords_use_argon2id(client):
    from dquest import db
    client.post("/api/register", json={"username": "ann", "password": "secret123"})
    h = db.row("SELECT pw_hash FROM users WHERE username='ann'")["pw_hash"]
    assert h.startswith("$argon2id$v=19$m=65536,t=3,p=4$")
    assert "secret123" not in h


def test_older_hash_still_works_and_is_upgraded_on_sign_in(client):
    from dquest import db
    db.execute("INSERT INTO users(username, display_name, pw_hash) VALUES ('old', 'Old', ?)", (legacy_hash("pw-from-2025"),))
    assert client.post("/api/login", json={"username": "old", "password": "wrong"}).status_code == 401
    assert db.row("SELECT pw_hash FROM users WHERE username='old'")["pw_hash"] == legacy_hash("pw-from-2025")
    assert client.post("/api/login", json={"username": "old", "password": "pw-from-2025"}).status_code == 200
    assert db.row("SELECT pw_hash FROM users WHERE username='old'")["pw_hash"].startswith("$argon2id$")
    assert client.post("/api/login", json={"username": "old", "password": "pw-from-2025"}).status_code == 200


def test_bad_stored_values_never_match():
    from dquest import main as M
    for stored in ("", "nosalt", "$argon2id$garbage", "salt$"):
        assert M._check_pw("anything", stored) is False


def test_unknown_username_takes_as_long_as_a_wrong_password(client):
    client.post("/api/register", json={"username": "bo", "password": "secret123"})

    def timed(name):
        t = time.perf_counter()
        assert client.post("/api/login", json={"username": name, "password": "nope-nope"}).status_code == 401
        return time.perf_counter() - t

    known = min(timed("bo") for _ in range(3))
    unknown = min(timed("nobody-here") for _ in range(3))
    assert unknown > 0.5 * known          # both pay for one Argon2 check
