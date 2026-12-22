# Copyright (C) 2026 Data Quest Consults Ltd. All rights reserved.
"""Organisations: a department, school or research centre that owns reviews.

Reviews moved into an organisation belong to it, not to one person, so work is not lost when staff or
students leave. Organisation roles:
  admin   manages members and has owner rights on every review in the organisation
  member  can move their own reviews into the organisation
  viewer  can open (read only) every review in the organisation, e.g. a head of department or examiner
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import db
from . import main as M

router = APIRouter()
cu = M.current_user
ROLES = ("admin", "member", "viewer")


def org_role(oid: int, uid: int) -> Optional[str]:
    r = db.row("SELECT role FROM org_members WHERE org_id=? AND user_id=?", (oid, uid))
    return r["role"] if r else None


def _org(oid: int, user: dict, need: tuple = ROLES) -> dict:
    o = db.row("SELECT * FROM orgs WHERE id=?", (oid,))
    role = org_role(oid, user["id"]) if o else None
    if not o or role is None:
        raise HTTPException(404, "Organisation not found")
    if role not in need:
        raise HTTPException(403, "Only organisation admins can do this" if need == ("admin",) else "Not allowed in this organisation")
    return o | {"my_role": role}


class OrgIn(BaseModel):
    name: str


@router.get("/api/orgs")
def list_orgs(user=Depends(cu)):
    return db.rows("SELECT o.id, o.name, m.role AS my_role, "
                   "(SELECT COUNT(*) FROM org_members x WHERE x.org_id=o.id) AS n_members, "
                   "(SELECT COUNT(*) FROM projects p WHERE p.org_id=o.id) AS n_reviews "
                   "FROM orgs o JOIN org_members m ON m.org_id=o.id AND m.user_id=? ORDER BY o.name", (user["id"],))


@router.post("/api/orgs")
def create_org(body: OrgIn, user=Depends(cu)):
    name = body.name.strip()[:120]
    if not name:
        raise HTTPException(400, "Name required")
    oid = db.execute("INSERT INTO orgs(name, created_by) VALUES (?,?)", (name, user["id"])).lastrowid
    db.execute("INSERT INTO org_members(org_id, user_id, role) VALUES (?,?, 'admin')", (oid, user["id"]))
    return get_org(oid, user)


@router.get("/api/orgs/{oid}")
def get_org(oid: int, user=Depends(cu)):
    o = _org(oid, user)
    o["members"] = db.rows("SELECT u.id, u.username, u.display_name, m.role FROM org_members m JOIN users u ON u.id=m.user_id "
                           "WHERE m.org_id=? ORDER BY CASE m.role WHEN 'admin' THEN 0 WHEN 'member' THEN 1 ELSE 2 END, u.display_name", (oid,))
    return o


@router.patch("/api/orgs/{oid}")
def rename_org(oid: int, body: OrgIn, user=Depends(cu)):
    _org(oid, user, ("admin",))
    if not body.name.strip():
        raise HTTPException(400, "Name required")
    db.execute("UPDATE orgs SET name=? WHERE id=?", (body.name.strip()[:120], oid))
    return {"ok": True}


@router.delete("/api/orgs/{oid}")
def delete_org(oid: int, user=Depends(cu)):
    _org(oid, user, ("admin",))
    if db.row("SELECT 1 FROM projects WHERE org_id=?", (oid,)):
        raise HTTPException(400, "Move the organisation's reviews out of it first")
    db.execute("DELETE FROM orgs WHERE id=?", (oid,))
    return {"ok": True}


class OrgMemberIn(BaseModel):
    username: str
    role: str = "member"


@router.post("/api/orgs/{oid}/members")
def add_org_member(oid: int, body: OrgMemberIn, user=Depends(cu)):
    _org(oid, user, ("admin",))
    if body.role not in ROLES:
        raise HTTPException(400, "Role must be admin, member or viewer")
    u = db.row("SELECT id FROM users WHERE username=? AND COALESCE(deleted, 0)=0", (body.username.strip().lower(),))
    if not u:
        raise HTTPException(404, "No user with that username — ask them to create an account first")
    if body.role != "admin" and org_role(oid, u["id"]) == "admin" and _admins(oid) == [u["id"]]:
        raise HTTPException(400, "An organisation needs at least one admin")
    db.execute("INSERT INTO org_members(org_id, user_id, role) VALUES (?,?,?) "
               "ON CONFLICT(org_id, user_id) DO UPDATE SET role=excluded.role", (oid, u["id"], body.role))
    return {"ok": True}


def _admins(oid: int) -> list:
    return [r["user_id"] for r in db.rows("SELECT user_id FROM org_members WHERE org_id=? AND role='admin'", (oid,))]


@router.delete("/api/orgs/{oid}/members/{uid}")
def remove_org_member(oid: int, uid: int, user=Depends(cu)):
    """Someone leaves the organisation. Their reviews stay in it: they lose access to them, and any review
    left without an owner gets the admin who removed them as owner."""
    _org(oid, user, ("admin",)) if uid != user["id"] else _org(oid, user)
    if _admins(oid) == [uid]:
        raise HTTPException(400, "An organisation needs at least one admin")
    db.execute("DELETE FROM org_members WHERE org_id=? AND user_id=?", (oid, uid))
    heir = user["id"] if uid != user["id"] else _admins(oid)[0]
    for p in db.rows("SELECT id FROM projects WHERE org_id=?", (oid,)):
        db.execute("DELETE FROM members WHERE project_id=? AND user_id=?", (p["id"], uid))
        if not db.row("SELECT 1 FROM members WHERE project_id=? AND role='owner'", (p["id"],)):
            db.execute("INSERT INTO members(project_id, user_id, role) VALUES (?,?, 'owner') "
                       "ON CONFLICT(project_id, user_id) DO UPDATE SET role='owner'", (p["id"], heir))
    return {"ok": True}


class MoveIn(BaseModel):
    org_id: Optional[int] = None


@router.put("/api/projects/{pid}/org")
def move_review(pid: int, body: MoveIn, user=Depends(cu)):
    """Put a review into an organisation (its owner, who must be an admin or member there), or take it out
    (an admin of its current organisation)."""
    p = M.membership(pid, user)
    M.require_owner(p)
    if p.get("org_id") and body.org_id != p["org_id"] and org_role(p["org_id"], user["id"]) != "admin":
        raise HTTPException(403, "Only an admin of the review's organisation can move it out")
    if body.org_id is not None and org_role(body.org_id, user["id"]) not in ("admin", "member"):
        raise HTTPException(403, "You can only move reviews into an organisation you belong to")
    db.execute("UPDATE projects SET org_id=? WHERE id=?", (body.org_id, pid))
    return {"ok": True}


@router.get("/api/orgs/{oid}/dashboard")
def dashboard(oid: int, user=Depends(cu)):
    """Every review in the organisation with its progress. Admins and viewers see all; members see their own."""
    o = _org(oid, user)
    out, totals = [], {"reviews": 0, "records": 0, "screened": 0, "included": 0, "conflicts": 0}
    for p in db.rows("SELECT * FROM projects WHERE org_id=? ORDER BY name", (oid,)):
        if o["my_role"] == "member" and not db.row("SELECT 1 FROM members WHERE project_id=? AND user_id=?", (p["id"], user["id"])):
            continue
        state = M.project_state(p)
        n = len(state)
        screened = sum(1 for r in state.values() if r["ta_status"] in ("include", "exclude"))
        included = sum(1 for r in state.values() if r["ft_status"] == "include")
        conflicts = sum(1 for r in state.values() if "conflict" in (r["ta_status"], r["ft_status"]))
        team = db.rows("SELECT u.display_name, m.role FROM members m JOIN users u ON u.id=m.user_id WHERE m.project_id=?", (p["id"],))
        last = db.row("SELECT MAX(v.created_at) AS t FROM votes v JOIN refs r ON r.id=v.ref_id WHERE r.project_id=?", (p["id"],))["t"]
        out.append({"id": p["id"], "name": p["name"], "review_type": p.get("review_type") or "systematic_review",
                    "owners": [m["display_name"] for m in team if m["role"] == "owner"], "team": len(team),
                    "records": n, "screened": screened, "included": included, "conflicts": conflicts,
                    "last_activity": last or p["created_at"]})
        for k, v in (("reviews", 1), ("records", n), ("screened", screened), ("included", included), ("conflicts", conflicts)):
            totals[k] += v
    return {"org": {"id": o["id"], "name": o["name"], "my_role": o["my_role"]}, "reviews": out, "totals": totals}
