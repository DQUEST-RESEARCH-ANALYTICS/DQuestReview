# Copyright (C) 2026 Data Quest Consults Ltd. All rights reserved.
"""Viewers, majority-rule conflicts, bulk final decisions and the MMAT templates."""
from test_app import RIS, auth, client, upload  # noqa: F401  (client is a fixture)


def _project(client, owner, **settings):
    pid = client.post("/api/projects", headers=owner, json={"name": "Team review", **settings}).json()["id"]
    upload(client, owner, pid, "a.ris", RIS, "PubMed")
    return pid


def _refs(client, h, pid):
    return client.get(f"/api/projects/{pid}/refs", headers=h).json()["items"]


def test_viewer_can_read_and_export_but_not_change(client):
    owner, viewer = auth(client, "olu"), auth(client, "vera")
    pid = _project(client, owner)
    assert client.post(f"/api/projects/{pid}/members", headers=owner, json={"username": "vera", "role": "viewer"}).status_code == 200
    p = client.get(f"/api/projects/{pid}", headers=viewer).json()
    assert p["my_role"] == "viewer"
    assert p["reviewers_effective"] == 1          # a viewer is not counted as a reviewer
    rid = _refs(client, viewer, pid)[0]["id"]
    assert client.get(f"/api/projects/{pid}/prisma", headers=viewer).status_code == 200
    assert client.get(f"/api/projects/{pid}/export/screening?fmt=csv", headers=viewer).status_code == 200
    for method, path, body in [
        ("post", f"/api/projects/{pid}/refs/{rid}/vote", {"stage": "ta", "decision": "include"}),
        ("post", f"/api/projects/{pid}/refs/bulk", {"ref_ids": [rid], "action": "vote", "decision": "include"}),
        ("post", f"/api/projects/{pid}/labels", {"name": "x"}),
        ("patch", f"/api/projects/{pid}", {"name": "renamed"}),
        ("delete", f"/api/projects/{pid}", None),
    ]:
        r = getattr(client, method)(path, headers=viewer, **({"json": body} if body is not None else {}))
        assert r.status_code == 403, (path, r.status_code)
        assert "Viewers" in r.json()["detail"]
    # the same token as query parameter is also refused
    tok = viewer["Authorization"][7:]
    assert client.post(f"/api/projects/{pid}/refs/{rid}/vote?token={tok}", json={"stage": "ta", "decision": "include"}).status_code == 403
    # the owner is unaffected, and can promote the viewer to reviewer
    assert client.post(f"/api/projects/{pid}/refs/{rid}/vote", headers=owner, json={"stage": "ta", "decision": "include"}).status_code == 200
    client.post(f"/api/projects/{pid}/members", headers=owner, json={"username": "vera", "role": "reviewer"})
    assert client.post(f"/api/projects/{pid}/refs/{rid}/vote", headers=viewer, json={"stage": "ta", "decision": "include"}).status_code == 200


def test_majority_rule(client):
    from dquest.main import stage_status
    v = lambda *d: [{"decision": x} for x in d]  # noqa: E731
    # owner rule: any split is a conflict, as before
    assert stage_status(v("include", "exclude", "include"), 3, None, "ta") == "conflict"
    # majority rule: wait for every vote, then the majority stands; ties and full-text maybe go to the owner
    assert stage_status(v("include", "exclude"), 3, None, "ta", "majority") == "in_progress"
    assert stage_status(v("include", "exclude", "include"), 3, None, "ta", "majority") == "include"
    assert stage_status(v("maybe", "exclude", "include"), 3, None, "ta", "majority") == "include"   # maybe counts as include at TA
    assert stage_status(v("exclude", "exclude", "include"), 3, None, "ta", "majority") == "exclude"
    assert stage_status(v("include", "exclude", "maybe"), 3, None, "ft", "majority") == "conflict"
    assert stage_status(v("maybe", "maybe", "include"), 3, None, "ft", "majority") == "conflict"
    assert stage_status(v("include", "include", "exclude", "exclude"), 4, None, "ta", "majority") == "conflict"
    # with only two reviewers the majority rule cannot apply
    assert stage_status(v("include", "exclude"), 2, None, "ta", "majority") == "conflict"
    # a final decision by the owner always wins
    assert stage_status(v("include", "include", "include"), 3, "exclude", "ta", "majority") == "exclude"

    a, b, c = auth(client, "ade"), auth(client, "bola"), auth(client, "chi")
    pid = _project(client, a, reviewers_required=3)
    for name in ("bola", "chi"):
        client.post(f"/api/projects/{pid}/members", headers=a, json={"username": name})
    assert client.patch(f"/api/projects/{pid}", headers=a, json={"conflict_rule": "sometimes"}).status_code == 400
    assert client.patch(f"/api/projects/{pid}", headers=a, json={"conflict_rule": "majority"}).status_code == 200
    rid = _refs(client, a, pid)[0]["id"]
    for h, d in ((a, "include"), (b, "include"), (c, "exclude")):
        client.post(f"/api/projects/{pid}/refs/{rid}/vote", headers=h, json={"stage": "ta", "decision": d})
    ref = next(r for r in _refs(client, a, pid) if r["id"] == rid)
    assert ref["ta_status"] == "include"
    assert client.get(f"/api/projects/{pid}/conflicts?stage=ta", headers=a).json() == []


def test_bulk_final_decision(client):
    owner, rev = auth(client, "femi"), auth(client, "gbenga")
    pid = _project(client, owner)
    client.post(f"/api/projects/{pid}/members", headers=owner, json={"username": "gbenga"})
    ids = [r["id"] for r in _refs(client, owner, pid)]
    body = {"ref_ids": ids, "action": "resolve", "decision": "exclude", "stage": "ta"}
    assert client.post(f"/api/projects/{pid}/refs/bulk", headers=rev, json=body).status_code == 403   # owners only
    assert client.post(f"/api/projects/{pid}/refs/bulk", headers=owner, json=body).json()["updated"] == len(ids)
    assert {r["ta_status"] for r in _refs(client, owner, pid)} == {"exclude"}
    client.post(f"/api/projects/{pid}/refs/bulk", headers=owner, json=body | {"decision": "clear"})
    assert {r["ta_status"] for r in _refs(client, owner, pid)} == {"unscreened"}
    # full text needs records that passed title/abstract, and a reason to exclude
    client.post(f"/api/projects/{pid}/refs/bulk", headers=owner, json=body | {"decision": "include"})
    ft = {"ref_ids": ids, "action": "resolve", "decision": "exclude", "stage": "ft"}
    assert client.post(f"/api/projects/{pid}/refs/bulk", headers=owner, json=ft).status_code == 400
    assert client.post(f"/api/projects/{pid}/refs/bulk", headers=owner, json=ft | {"reason": "Wrong outcome"}).status_code == 200
    assert {r["ft_status"] for r in _refs(client, owner, pid)} == {"exclude"}


def test_mmat_templates(client):
    owner = auth(client, "hauwa")
    pid = _project(client, owner)
    tpls = {t["key"]: t for t in client.get(f"/api/projects/{pid}/rob/templates", headers=owner).json()}
    for key, first in (("mmat_qual", "1.1"), ("mmat_rct", "2.1"), ("mmat_nrs", "3.1"), ("mmat_desc", "4.1"), ("mmat_mixed", "5.1")):
        t = tpls[key]
        assert [d["name"].split()[0] for d in t["domains"]][:3] == ["S1", "S2", first]
        assert len(t["domains"]) == 7 and t["judgments"] == ["Yes", "No", "Can't tell"]
        assert "overall score" in t["note"]
    assert client.get(f"/api/projects/{pid}/rob?template=mmat_mixed", headers=owner).status_code == 200


def test_organisation_ownership_roles_and_dashboard(client):
    admin, staff, head, outsider = auth(client, "dean"), auth(client, "tolu"), auth(client, "hod"), auth(client, "zara")
    oid = client.post("/api/orgs", headers=admin, json={"name": "Dept of Demography"}).json()["id"]
    assert client.post(f"/api/orgs/{oid}/members", headers=staff, json={"username": "hod"}).status_code == 404   # not in it
    client.post(f"/api/orgs/{oid}/members", headers=admin, json={"username": "tolu", "role": "member"})
    assert client.post(f"/api/orgs/{oid}/members", headers=staff, json={"username": "hod"}).status_code == 403   # admins only
    client.post(f"/api/orgs/{oid}/members", headers=admin, json={"username": "hod", "role": "viewer"})
    assert client.post(f"/api/orgs/{oid}/members", headers=admin, json={"username": "hod", "role": "boss"}).status_code == 400
    assert client.post(f"/api/orgs/{oid}/members", headers=admin, json={"username": "dean", "role": "member"}).status_code == 400  # last admin

    pid = _project(client, staff)                         # a staff member's own review
    assert client.get(f"/api/projects/{pid}", headers=admin).status_code == 403
    assert client.put(f"/api/projects/{pid}/org", headers=outsider, json={"org_id": oid}).status_code == 403
    assert client.put(f"/api/projects/{pid}/org", headers=staff, json={"org_id": oid}).status_code == 200
    assert client.get(f"/api/projects/{pid}", headers=staff).json()["org"]["name"] == "Dept of Demography"

    # the admin now owns the review; the organisation viewer can read but not change it
    assert client.get(f"/api/projects/{pid}", headers=admin).json()["my_role"] == "owner"
    assert client.get(f"/api/projects/{pid}", headers=head).json()["my_role"] == "viewer"
    assert client.get(f"/api/projects/{pid}", headers=outsider).status_code == 403
    rid = _refs(client, head, pid)[0]["id"]
    assert client.post(f"/api/projects/{pid}/refs/{rid}/vote", headers=head, json={"stage": "ta", "decision": "include"}).status_code == 403
    assert pid in [p["id"] for p in client.get("/api/projects", headers=head).json()]

    # dashboard
    client.post(f"/api/projects/{pid}/refs/{rid}/vote", headers=staff, json={"stage": "ta", "decision": "include"})
    d = client.get(f"/api/orgs/{oid}/dashboard", headers=head).json()
    assert d["totals"]["reviews"] == 1 and d["totals"]["records"] == 2
    assert d["reviews"][0]["owners"] == ["Tolu"]
    assert client.get(f"/api/orgs/{oid}/dashboard", headers=outsider).status_code == 404

    # the member leaves: the review stays in the organisation and the admin becomes its owner
    assert client.delete(f"/api/orgs/{oid}/members/2", headers=admin).status_code == 200
    assert client.get(f"/api/projects/{pid}", headers=staff).status_code == 403
    members = client.get(f"/api/projects/{pid}", headers=admin).json()["members"]
    assert [(m["username"], m["role"]) for m in members] == [("dean", "owner")]
    # only an admin can move it out; an organisation with reviews cannot be deleted
    assert client.delete(f"/api/orgs/{oid}", headers=admin).status_code == 400
    assert client.put(f"/api/projects/{pid}/org", headers=admin, json={"org_id": None}).status_code == 200
    assert client.delete(f"/api/orgs/{oid}", headers=admin).status_code == 200


def test_account_deletion_keeps_organisation_reviews(client):
    admin, staff = auth(client, "ngozi"), auth(client, "ife")
    oid = client.post("/api/orgs", headers=admin, json={"name": "Centre"}).json()["id"]
    client.post(f"/api/orgs/{oid}/members", headers=admin, json={"username": "ife"})
    pid = _project(client, staff)
    client.put(f"/api/projects/{pid}/org", headers=staff, json={"org_id": oid})
    plan = client.get("/api/me/deletion", headers=staff).json()
    assert plan["delete"] == [] and plan["leave"][0]["id"] == pid
    # the only admin of an organisation must hand it over before deleting their account
    assert any("only admin" in r for r in client.get("/api/me/deletion", headers=admin).json()["reasons"])
