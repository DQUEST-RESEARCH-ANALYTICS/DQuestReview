# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Data Quest Consults Ltd
"""Qualitative evidence synthesis: codebook, coded excerpts, framework matrix and GRADE-CERQual.

The workflow follows thematic synthesis (Thomas & Harden 2008) and framework synthesis:
  1. Reviewers code the findings of each included study: they record excerpts (participant quotations
     or the authors' interpretations) and attach codes.
  2. Codes are organised in a tree: analytical themes > descriptive themes > codes (any depth works).
  3. The matrix shows, for every theme, which studies contribute and how much.
  4. Review findings are written from the themes, and confidence in each finding is assessed with
     GRADE-CERQual (Lewin et al. 2018): methodological limitations, coherence, adequacy and relevance,
     giving an overall High, Moderate, Low or Very low confidence. Contributing studies are computed
     from the excerpts coded under the finding's themes.
"""
import json
from collections import defaultdict
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import db
from . import main as M

router = APIRouter()
cu = M.current_user

CERQUAL_COMPONENTS = [
    ("limitations", "Methodological limitations"),
    ("coherence", "Coherence"),
    ("adequacy", "Adequacy of data"),
    ("relevance", "Relevance"),
]
CONCERN_LEVELS = ["No or very minor concerns", "Minor concerns", "Moderate concerns", "Serious concerns"]
CONFIDENCE = ["High confidence", "Moderate confidence", "Low confidence", "Very low confidence"]
KINDS = {"participant": "Participant quotation", "author": "Authors' interpretation"}


def _project(pid, user):
    return M.membership(pid, user)


def _codes(pid):
    return db.rows("SELECT * FROM qual_codes WHERE project_id=? ORDER BY position, name COLLATE NOCASE", (pid,))


def _descendants(codes):
    """code id -> set of itself and all codes below it."""
    kids = defaultdict(list)
    for c in codes:
        kids[c["parent_id"]].append(c["id"])
    out = {}

    def walk(cid, seen):
        if cid in seen:          # guard against a cycle
            return set()
        seen = seen | {cid}
        s = {cid}
        for k in kids.get(cid, []):
            s |= walk(k, seen)
        return s
    for c in codes:
        out[c["id"]] = walk(c["id"], frozenset())
    return out


def _excerpt_codes(pid):
    m = defaultdict(list)
    for r in db.rows("SELECT ec.excerpt_id, ec.code_id FROM qual_excerpt_codes ec JOIN qual_excerpts e ON e.id=ec.excerpt_id "
                     "WHERE e.project_id=?", (pid,)):
        m[r["excerpt_id"]].append(r["code_id"])
    return m


def _studies(p):
    return {r["id"]: r.get("_label") or M.study_label(r) for r in M._included(p)}


# ---------------------------------------------------------------- overview
@router.get("/api/projects/{pid}/qual")
def qual_overview(pid: int, user=Depends(cu)):
    p = _project(pid, user)
    codes = _codes(pid)
    desc = _descendants(codes)
    studies = _studies(p)
    excerpts = db.rows("SELECT e.*, u.display_name AS coder FROM qual_excerpts e LEFT JOIN users u ON u.id=e.created_by "
                       "WHERE e.project_id=? ORDER BY e.ref_id, e.id", (pid,))
    ec = _excerpt_codes(pid)
    direct_n = defaultdict(int)
    for e in excerpts:
        e["code_ids"] = ec.get(e["id"], [])
        for c in e["code_ids"]:
            direct_n[c] += 1
    for c in codes:
        under = desc[c["id"]]
        exs = [e for e in excerpts if under & set(e["code_ids"])]
        c["n_excerpts"] = len(exs)
        c["n_direct"] = direct_n[c["id"]]
        c["n_studies"] = len({e["ref_id"] for e in exs})
    per_study = defaultdict(int)
    for e in excerpts:
        per_study[e["ref_id"]] += 1
    return {
        "codes": codes,
        "studies": [{"id": rid, "label": lab, "n_excerpts": per_study[rid]} for rid, lab in studies.items()],
        "n_excerpts": len(excerpts),
        "kinds": KINDS,
        "components": CERQUAL_COMPONENTS, "levels": CONCERN_LEVELS, "confidence": CONFIDENCE,
    }


# ---------------------------------------------------------------- codebook
class CodeIn(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    parent_id: Optional[int] = None
    position: Optional[int] = None
    clear_parent: bool = False


def _check_parent(pid, cid, parent_id):
    if parent_id is None:
        return
    if not db.row("SELECT 1 FROM qual_codes WHERE id=? AND project_id=?", (parent_id, pid)):
        raise HTTPException(400, "Parent theme not found")
    if cid is not None and parent_id in _descendants(_codes(pid)).get(cid, set()):
        raise HTTPException(400, "A theme cannot be placed inside itself")


@router.post("/api/projects/{pid}/qual/codes")
def add_code(pid: int, body: CodeIn, user=Depends(cu)):
    _project(pid, user)
    name = (body.name or "").strip()
    if not name:
        raise HTTPException(400, "Give the code a name")
    _check_parent(pid, None, body.parent_id)
    pos = db.row("SELECT COALESCE(MAX(position),0)+1 n FROM qual_codes WHERE project_id=?", (pid,))["n"]
    cur = db.execute("INSERT INTO qual_codes(project_id, parent_id, name, description, position) VALUES (?,?,?,?,?)",
                     (pid, body.parent_id, name[:200], (body.description or "").strip(), pos))
    return db.row("SELECT * FROM qual_codes WHERE id=?", (cur.lastrowid,))


@router.patch("/api/projects/{pid}/qual/codes/{cid}")
def edit_code(pid: int, cid: int, body: CodeIn, user=Depends(cu)):
    _project(pid, user)
    if not db.row("SELECT 1 FROM qual_codes WHERE id=? AND project_id=?", (cid, pid)):
        raise HTTPException(404, "Code not found")
    if body.name is not None:
        if not body.name.strip():
            raise HTTPException(400, "Give the code a name")
        db.execute("UPDATE qual_codes SET name=? WHERE id=?", (body.name.strip()[:200], cid))
    if body.description is not None:
        db.execute("UPDATE qual_codes SET description=? WHERE id=?", (body.description.strip(), cid))
    if body.clear_parent:
        db.execute("UPDATE qual_codes SET parent_id=NULL WHERE id=?", (cid,))
    elif body.parent_id is not None:
        _check_parent(pid, cid, body.parent_id)
        db.execute("UPDATE qual_codes SET parent_id=? WHERE id=?", (body.parent_id, cid))
    if body.position is not None:
        db.execute("UPDATE qual_codes SET position=? WHERE id=?", (body.position, cid))
    return {"ok": True}


class MergeIn(BaseModel):
    into: int


@router.post("/api/projects/{pid}/qual/codes/{cid}/merge")
def merge_code(pid: int, cid: int, body: MergeIn, user=Depends(cu)):
    """Move every excerpt and sub-code of `cid` to `into`, then delete `cid`."""
    _project(pid, user)
    ids = {r["id"] for r in db.rows("SELECT id FROM qual_codes WHERE project_id=? AND id IN (?,?)", (pid, cid, body.into))}
    if cid == body.into or len(ids) != 2:
        raise HTTPException(400, "Choose another code to merge into")
    if body.into in _descendants(_codes(pid))[cid]:
        raise HTTPException(400, "Cannot merge a theme into one of its own sub-codes")
    db.execute("INSERT OR IGNORE INTO qual_excerpt_codes(excerpt_id, code_id) SELECT excerpt_id, ? FROM qual_excerpt_codes WHERE code_id=?",
               (body.into, cid))
    db.execute("UPDATE qual_codes SET parent_id=? WHERE parent_id=?", (body.into, cid))
    _replace_in_findings(pid, cid, body.into)
    db.execute("DELETE FROM qual_codes WHERE id=?", (cid,))
    return {"ok": True}


@router.delete("/api/projects/{pid}/qual/codes/{cid}")
def delete_code(pid: int, cid: int, user=Depends(cu)):
    """Delete a code. Its sub-codes move up one level; excerpts keep their other codes."""
    _project(pid, user)
    c = db.row("SELECT * FROM qual_codes WHERE id=? AND project_id=?", (cid, pid))
    if not c:
        raise HTTPException(404, "Code not found")
    db.execute("UPDATE qual_codes SET parent_id=? WHERE parent_id=?", (c["parent_id"], cid))
    _replace_in_findings(pid, cid, None)
    db.execute("DELETE FROM qual_codes WHERE id=?", (cid,))
    return {"ok": True}


def _replace_in_findings(pid, old, new):
    for f in db.rows("SELECT id, data FROM qual_findings WHERE project_id=?", (pid,)):
        d = json.loads(f["data"] or "{}")
        ids = d.get("code_ids") or []
        if old in ids:
            ids = [i for i in ids if i != old]
            if new is not None and new not in ids:
                ids.append(new)
            d["code_ids"] = ids
            db.execute("UPDATE qual_findings SET data=? WHERE id=?", (json.dumps(d), f["id"]))


# ---------------------------------------------------------------- excerpts (coding)
class ExcerptIn(BaseModel):
    ref_id: Optional[int] = None
    text: Optional[str] = None
    kind: Optional[str] = None
    location: Optional[str] = None
    memo: Optional[str] = None
    code_ids: Optional[List[int]] = None
    new_codes: Optional[List[str]] = None     # create these codes (top level) and attach them


def _valid_codes(pid, ids):
    if not ids:
        return []
    have = {r["id"] for r in db.rows(f"SELECT id FROM qual_codes WHERE project_id=? AND id IN ({','.join('?' * len(ids))})",
                                     (pid, *ids))}
    return [i for i in dict.fromkeys(ids) if i in have]


def _attach(pid, eid, body: ExcerptIn):
    ids = list(body.code_ids or [])
    for name in body.new_codes or []:
        name = name.strip()[:200]
        if not name:
            continue
        ex = db.row("SELECT id FROM qual_codes WHERE project_id=? AND name=? COLLATE NOCASE", (pid, name))
        if ex:
            ids.append(ex["id"])
        else:
            ids.append(db.execute("INSERT INTO qual_codes(project_id, name, position) VALUES (?,?,"
                                  "(SELECT COALESCE(MAX(position),0)+1 FROM qual_codes WHERE project_id=?))",
                                  (pid, name, pid)).lastrowid)
    db.execute("DELETE FROM qual_excerpt_codes WHERE excerpt_id=?", (eid,))
    for c in _valid_codes(pid, ids):
        db.execute("INSERT OR IGNORE INTO qual_excerpt_codes(excerpt_id, code_id) VALUES (?,?)", (eid, c))


@router.get("/api/projects/{pid}/qual/studies/{rid}")
def study_excerpts(pid: int, rid: int, user=Depends(cu)):
    p = _project(pid, user)
    studies = _studies(p)
    if rid not in studies:
        raise HTTPException(404, "Not an included study")
    r = db.row("SELECT id, title, authors, year, journal, doi, abstract, pdf_name, fulltext FROM refs WHERE id=?", (rid,))
    ec = _excerpt_codes(pid)
    exs = db.rows("SELECT e.*, u.display_name AS coder FROM qual_excerpts e LEFT JOIN users u ON u.id=e.created_by "
                  "WHERE e.project_id=? AND e.ref_id=? ORDER BY e.id", (pid, rid))
    for e in exs:
        e["code_ids"] = ec.get(e["id"], [])
    return {"study": r | {"label": studies[rid]}, "excerpts": exs}


@router.post("/api/projects/{pid}/qual/excerpts")
def add_excerpt(pid: int, body: ExcerptIn, user=Depends(cu)):
    p = _project(pid, user)
    if body.ref_id not in _studies(p):
        raise HTTPException(400, "Excerpts can only be added to included studies")
    text = (body.text or "").strip()
    if not text:
        raise HTTPException(400, "Paste the text of the finding or quotation")
    kind = body.kind if body.kind in KINDS else "participant"
    cur = db.execute("INSERT INTO qual_excerpts(project_id, ref_id, text, kind, location, memo, created_by) VALUES (?,?,?,?,?,?,?)",
                     (pid, body.ref_id, text, kind, (body.location or "").strip()[:200], (body.memo or "").strip(), user["id"]))
    _attach(pid, cur.lastrowid, body)
    return {"id": cur.lastrowid}


@router.patch("/api/projects/{pid}/qual/excerpts/{eid}")
def edit_excerpt(pid: int, eid: int, body: ExcerptIn, user=Depends(cu)):
    _project(pid, user)
    e = db.row("SELECT * FROM qual_excerpts WHERE id=? AND project_id=?", (eid, pid))
    if not e:
        raise HTTPException(404, "Excerpt not found")
    if body.text is not None:
        if not body.text.strip():
            raise HTTPException(400, "The excerpt cannot be empty")
        db.execute("UPDATE qual_excerpts SET text=? WHERE id=?", (body.text.strip(), eid))
    if body.kind is not None and body.kind in KINDS:
        db.execute("UPDATE qual_excerpts SET kind=? WHERE id=?", (body.kind, eid))
    if body.location is not None:
        db.execute("UPDATE qual_excerpts SET location=? WHERE id=?", (body.location.strip()[:200], eid))
    if body.memo is not None:
        db.execute("UPDATE qual_excerpts SET memo=? WHERE id=?", (body.memo.strip(), eid))
    if body.code_ids is not None or body.new_codes:
        if body.code_ids is None:
            body.code_ids = _excerpt_codes(pid).get(eid, [])
        _attach(pid, eid, body)
    return {"ok": True}


@router.delete("/api/projects/{pid}/qual/excerpts/{eid}")
def delete_excerpt(pid: int, eid: int, user=Depends(cu)):
    _project(pid, user)
    db.execute("DELETE FROM qual_excerpts WHERE id=? AND project_id=?", (eid, pid))
    return {"ok": True}


@router.get("/api/projects/{pid}/qual/codes/{cid}/excerpts")
def code_excerpts(pid: int, cid: int, user=Depends(cu)):
    """Every excerpt coded with this code or anything below it, grouped by study (theme review)."""
    p = _project(pid, user)
    codes = _codes(pid)
    desc = _descendants(codes)
    if cid not in desc:
        raise HTTPException(404, "Code not found")
    studies = _studies(p)
    ec = _excerpt_codes(pid)
    ids = [eid for eid, cs in ec.items() if desc[cid] & set(cs)]
    exs = db.rows(f"SELECT * FROM qual_excerpts WHERE project_id=? AND id IN ({','.join('?' * len(ids)) or 'NULL'})",
                  (pid, *ids)) if ids else []
    for e in exs:
        e["code_ids"] = ec.get(e["id"], [])
        e["study"] = studies.get(e["ref_id"], f"#{e['ref_id']}")
    exs.sort(key=lambda e: (e["study"], e["id"]))
    return {"code": next(c for c in codes if c["id"] == cid), "excerpts": exs}


# ---------------------------------------------------------------- framework matrix
def _matrix(p):
    pid = p["id"]
    codes = _codes(pid)
    desc = _descendants(codes)
    studies = _studies(p)
    ec = _excerpt_codes(pid)
    exs = db.rows("SELECT id, ref_id FROM qual_excerpts WHERE project_id=?", (pid,))
    by_code = {}
    for c in codes:
        cnt = defaultdict(int)
        for e in exs:
            if desc[c["id"]] & set(ec.get(e["id"], [])):
                cnt[e["ref_id"]] += 1
        by_code[c["id"]] = cnt
    return codes, studies, by_code


@router.get("/api/projects/{pid}/qual/matrix")
def matrix(pid: int, user=Depends(cu)):
    p = _project(pid, user)
    codes, studies, by_code = _matrix(p)
    return {"codes": codes, "studies": [{"id": k, "label": v} for k, v in studies.items()],
            "cells": {str(cid): {str(rid): n for rid, n in cnt.items()} for cid, cnt in by_code.items()}}


# ---------------------------------------------------------------- review findings + GRADE-CERQual
class FindingIn(BaseModel):
    data: dict


def _excerpt_refs(pid):
    return {r["id"]: r["ref_id"] for r in db.rows("SELECT id, ref_id FROM qual_excerpts WHERE project_id=?", (pid,))}


def _finding_out(f, desc, ec, ref_of, studies):
    """A finding with the studies contributing to it: those with excerpts coded under its themes."""
    d = json.loads(f["data"] or "{}")
    under = set()
    for cid in d.get("code_ids") or []:
        under |= desc.get(cid, set())
    refs = {ref_of[eid] for eid, cs in ec.items() if under & set(cs) and ref_of.get(eid) in studies}
    return {"id": f["id"], "position": f["position"], "data": d,
            "studies": [{"id": r, "label": studies[r]} for r in sorted(refs, key=lambda r: studies[r])]}


@router.get("/api/projects/{pid}/qual/findings")
def list_findings(pid: int, user=Depends(cu)):
    p = _project(pid, user)
    desc = _descendants(_codes(pid))
    ec, ref_of = _excerpt_codes(pid), _excerpt_refs(pid)
    studies = _studies(p)
    return [_finding_out(f, desc, ec, ref_of, studies)
            for f in db.rows("SELECT * FROM qual_findings WHERE project_id=? ORDER BY position, id", (pid,))]


def _clean_finding(pid, d: dict) -> dict:
    out = {"statement": str(d.get("statement") or "").strip(), "explanation": str(d.get("explanation") or "").strip(),
           "code_ids": _valid_codes(pid, [int(x) for x in d.get("code_ids") or [] if str(x).isdigit()])}
    for key, _ in CERQUAL_COMPONENTS:
        c = d.get(key) or {}
        lvl = c.get("level") if c.get("level") in CONCERN_LEVELS else ""
        out[key] = {"level": lvl, "explanation": str(c.get("explanation") or "").strip()}
    out["overall"] = d.get("overall") if d.get("overall") in CONFIDENCE else ""
    out["overall_explanation"] = str(d.get("overall_explanation") or "").strip()
    return out


@router.post("/api/projects/{pid}/qual/findings")
def add_finding(pid: int, body: FindingIn, user=Depends(cu)):
    _project(pid, user)
    d = _clean_finding(pid, body.data)
    if not d["statement"]:
        raise HTTPException(400, "Write the review finding")
    pos = db.row("SELECT COALESCE(MAX(position),0)+1 n FROM qual_findings WHERE project_id=?", (pid,))["n"]
    cur = db.execute("INSERT INTO qual_findings(project_id, data, position) VALUES (?,?,?)", (pid, json.dumps(d), pos))
    return {"id": cur.lastrowid}


@router.put("/api/projects/{pid}/qual/findings/{fid}")
def save_finding(pid: int, fid: int, body: FindingIn, user=Depends(cu)):
    _project(pid, user)
    if not db.row("SELECT 1 FROM qual_findings WHERE id=? AND project_id=?", (fid, pid)):
        raise HTTPException(404, "Finding not found")
    d = _clean_finding(pid, body.data)
    if not d["statement"]:
        raise HTTPException(400, "Write the review finding")
    db.execute("UPDATE qual_findings SET data=? WHERE id=?", (json.dumps(d), fid))
    return {"ok": True}


@router.delete("/api/projects/{pid}/qual/findings/{fid}")
def delete_finding(pid: int, fid: int, user=Depends(cu)):
    _project(pid, user)
    db.execute("DELETE FROM qual_findings WHERE id=? AND project_id=?", (fid, pid))
    return {"ok": True}


# ---------------------------------------------------------------- exports
def _code_path(codes):
    by_id = {c["id"]: c for c in codes}

    def path(c, depth=0):
        if c["parent_id"] in by_id and depth < 20:
            return path(by_id[c["parent_id"]], depth + 1) + " > " + c["name"]
        return c["name"]
    return {c["id"]: path(c) for c in codes}


def export_sheets(pid: int, user) -> dict:
    p = _project(pid, user)
    codes, studies, by_code = _matrix(p)
    paths = _code_path(codes)
    ec = _excerpt_codes(pid)

    codebook = [["Theme / code (full path)", "Description", "Studies", "Excerpts"]]
    for c in sorted(codes, key=lambda c: paths[c["id"]].lower()):
        codebook.append([paths[c["id"]], c["description"], len(by_code[c["id"]]), sum(by_code[c["id"]].values())])

    excerpts = [["Study", "Type", "Location", "Excerpt", "Codes", "Memo"]]
    for e in db.rows("SELECT * FROM qual_excerpts WHERE project_id=? ORDER BY ref_id, id", (pid,)):
        excerpts.append([studies.get(e["ref_id"], f"#{e['ref_id']}"), KINDS.get(e["kind"], e["kind"]), e["location"], e["text"],
                         "; ".join(paths[c] for c in ec.get(e["id"], []) if c in paths), e["memo"]])

    labels = list(studies.values())
    mtx = [["Theme / code"] + labels + ["Studies"]]
    for c in sorted(codes, key=lambda c: paths[c["id"]].lower()):
        cnt = by_code[c["id"]]
        mtx.append([paths[c["id"]]] + [cnt.get(rid, "") or "" for rid in studies] + [len(cnt)])

    soqf = [["#", "Summary of review finding", "Studies contributing", "Methodological limitations", "Coherence",
             "Adequacy of data", "Relevance", "CERQual assessment of confidence", "Explanation of CERQual assessment",
             "Themes"]]
    for i, f in enumerate(list_findings(pid, user), 1):
        d = f["data"]
        comp = [(d.get(k) or {}).get("level", "") + (f": {(d.get(k) or {}).get('explanation')}" if (d.get(k) or {}).get("explanation") else "")
                for k, _ in CERQUAL_COMPONENTS]
        soqf.append([i, d.get("statement", ""), "; ".join(s["label"] for s in f["studies"]), *comp, d.get("overall", ""),
                     d.get("overall_explanation", ""), "; ".join(paths[c] for c in d.get("code_ids", []) if c in paths)])
    return {"Summary of qualitative findings": soqf, "Codebook": codebook, "Coded excerpts": excerpts, "Framework matrix": mtx}
