# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Data Quest Consults Ltd
from tests.test_app import RIS, auth, client, upload  # noqa: F401

PW = "secret123"


def test_delete_account(client, tmp_path):
    from dquest import main as M
    alice, bob, carol = auth(client, "alice"), auth(client, "bob"), auth(client, "carol")
    solo = client.post("/api/projects", headers=bob, json={"name": "Bob alone"}).json()["id"]
    shared = client.post("/api/projects", headers=alice, json={"name": "Shared"}).json()["id"]
    client.post(f"/api/projects/{shared}/members", headers=alice, json={"username": "bob"})
    upload(client, alice, shared, "a.ris", RIS, "PubMed")
    rid = client.get(f"/api/projects/{shared}/refs", headers=alice).json()["items"][0]["id"]
    assert client.post(f"/api/projects/{shared}/refs/{rid}/vote", headers=bob,
                       json={"stage": "ta", "decision": "include"}).status_code == 200
    # a PDF in Bob's own review must be removed from disk too
    upload(client, bob, solo, "b.ris", RIS, "PubMed")
    brid = client.get(f"/api/projects/{solo}/refs", headers=bob).json()["items"][0]["id"]
    client.post(f"/api/projects/{solo}/refs/{brid}/pdf", headers=bob, files={"file": ("x.pdf", b"%PDF-1.4 test", "application/pdf")})
    assert list(M.pdf_dir().glob(f"{solo}_*.pdf"))

    plan = client.get("/api/me/deletion", headers=bob).json()
    assert [p["name"] for p in plan["delete"]] == ["Bob alone"] and [p["name"] for p in plan["leave"]] == ["Shared"]
    assert plan["can_delete"]
    assert client.post("/api/me/delete", headers=bob, json={"password": "wrong", "confirm": "bob"}).status_code == 403
    assert client.post("/api/me/delete", headers=bob, json={"password": PW, "confirm": "nope"}).status_code == 400
    assert client.post("/api/me/delete", headers=bob, json={"password": PW, "confirm": "bob"}).status_code == 200

    assert client.get("/api/me", headers=bob).status_code == 401              # signed out everywhere
    assert client.post("/api/login", json={"username": "bob", "password": PW}).status_code == 401
    assert client.get(f"/api/projects/{solo}", headers=alice).status_code in (403, 404)
    assert not list(M.pdf_dir().glob(f"{solo}_*.pdf"))
    # Bob's vote stays in the shared review, anonymised; he is no longer a member
    p = client.get(f"/api/projects/{shared}", headers=alice).json()
    assert [m["username"] for m in p["members"]] == ["alice"]
    ref = client.get(f"/api/projects/{shared}/refs/{rid}", headers=alice).json()
    assert ref["vote_counts"]["ta"] == 1
    client.patch(f"/api/projects/{shared}", headers=alice, json={"blind": False})
    ref = client.get(f"/api/projects/{shared}/refs/{rid}", headers=alice).json()
    assert [v["user"] for v in ref["votes"]["ta"]] == ["Former team member"]
    # the username can be registered again; reserved prefix cannot
    assert client.post("/api/register", json={"username": "bob", "password": PW}).status_code == 200
    assert client.post("/api/register", json={"username": "deleted-9", "password": PW}).status_code == 400
    _ = carol


def test_only_owner_of_shared_review_is_blocked(client):
    alice, bob = auth(client, "alice"), auth(client, "bob")
    pid = client.post("/api/projects", headers=alice, json={"name": "Shared"}).json()["id"]
    client.post(f"/api/projects/{pid}/members", headers=alice, json={"username": "bob"})
    # alice is also the site admin (first account) while bob exists
    plan = client.get("/api/me/deletion", headers=alice).json()
    assert not plan["can_delete"] and plan["blocked"][0]["name"] == "Shared"
    assert client.post("/api/me/delete", headers=alice, json={"password": PW, "confirm": "alice"}).status_code == 409
    # bob, a reviewer there, can leave
    assert client.post("/api/me/delete", headers=bob, json={"password": PW, "confirm": "bob"}).status_code == 200
    # now alice is alone: her review and account can go
    assert client.get("/api/me/deletion", headers=alice).json()["can_delete"]
