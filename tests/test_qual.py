# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Data Quest Consults Ltd
import io

from tests.test_app import auth, client  # noqa: F401

CSV = """title,abstract,authors,year,asreview_label
Living with diabetes in rural Kenya,qual,Otieno A,2019,1
Nurses' experiences of HIV care,qual,Bello B,2021,1
Excluded paper,x,Cee C,2020,0
"""


def setup(client):
    h = auth(client, "owner1")
    pid = client.post("/api/projects", headers=h, json={"name": "QES", "review_type": "qualitative_review"}).json()["id"]
    # bring two studies straight to "included" using a Covidence-style import of the included list
    client.post(f"/api/projects/{pid}/import", headers=h, data={"decisions_from": "covidence", "covidence_list": "ft_include"},
                files={"file": ("inc.csv", io.BytesIO(CSV.encode()), "text/csv")})
    studies = client.get(f"/api/projects/{pid}/qual", headers=h).json()["studies"]
    return h, pid, {s["label"]: s["id"] for s in studies}


def test_review_type_and_checklist(client):
    h, pid, _ = setup(client)
    p = client.get(f"/api/projects/{pid}", headers=h).json()
    assert p["method"]["framework"] == "PICo" and p["method"]["reporting"] == "ENTREQ"
    assert p["method"]["modules"]["qual"] == "required" and p["method"]["modules"]["meta"] == "off"
    rep = client.get(f"/api/projects/{pid}/reporting", headers=h).json()
    assert rep["checklist"] == "ENTREQ" and len(rep["items"]) == 21
    assert "Wrong phenomenon of interest" in p["exclusion_reasons"]


def test_coding_matrix_findings_and_export(client):
    h, pid, st = setup(client)
    assert len(st) == 3        # the Covidence "included" list includes all three rows
    a, b = st["Otieno 2019"], st["Bello 2021"]
    Q = f"/api/projects/{pid}/qual"
    theme = client.post(f"{Q}/codes", headers=h, json={"name": "Barriers to care"}).json()["id"]
    cost = client.post(f"{Q}/codes", headers=h, json={"name": "Cost of travel", "parent_id": theme}).json()["id"]
    # excerpt with an existing code and a new one created on the fly
    r = client.post(f"{Q}/excerpts", headers=h, json={"ref_id": a, "text": "The clinic is a day's walk away.",
                                                      "kind": "participant", "location": "p. 4", "code_ids": [cost], "new_codes": ["Distance"]})
    assert r.status_code == 200, r.text
    client.post(f"{Q}/excerpts", headers=h, json={"ref_id": b, "text": "Patients often miss visits because of fares.",
                                                  "kind": "author", "code_ids": [cost]})
    ov = client.get(Q, headers=h).json()
    codes = {c["name"]: c for c in ov["codes"]}
    assert codes["Barriers to care"]["n_studies"] == 2 and codes["Barriers to care"]["n_direct"] == 0
    assert codes["Distance"]["n_excerpts"] == 1 and ov["n_excerpts"] == 2
    # a theme cannot go inside its own child
    assert client.patch(f"{Q}/codes/{theme}", headers=h, json={"parent_id": cost}).status_code == 400
    # moving "Distance" under the theme rolls it up
    client.patch(f"{Q}/codes/{codes['Distance']['id']}", headers=h, json={"parent_id": theme})
    m = client.get(f"{Q}/matrix", headers=h).json()
    assert m["cells"][str(theme)] == {str(a): 1, str(b): 1}
    # review finding with CERQual; contributing studies come from the theme's excerpts
    f = client.post(f"{Q}/findings", headers=h, json={"data": {
        "statement": "Travel cost and distance stop people attending care.", "code_ids": [theme],
        "limitations": {"level": "Minor concerns", "explanation": "One study unclear recruitment"},
        "coherence": {"level": "No or very minor concerns"}, "adequacy": {"level": "Moderate concerns", "explanation": "Two studies"},
        "relevance": {"level": "Minor concerns"}, "overall": "Moderate confidence", "overall_explanation": "Adequacy",
        "bogus": "dropped"}}).json()["id"]
    fs = client.get(f"{Q}/findings", headers=h).json()
    assert [s["label"] for s in fs[0]["studies"]] == ["Bello 2021", "Otieno 2019"]
    assert "bogus" not in fs[0]["data"] and fs[0]["data"]["overall"] == "Moderate confidence"
    # merging a code keeps its excerpts and updates findings
    client.post(f"{Q}/codes/{cost}/merge", headers=h, json={"into": theme})
    assert client.get(f"{Q}/codes/{theme}/excerpts", headers=h).json()["excerpts"].__len__() == 2
    # exports
    r = client.get(f"/api/projects/{pid}/export/qual", headers=h)
    assert r.status_code == 200 and r.content[:2] == b"PK"
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Summary of qualitative findings", "Codebook", "Coded excerpts", "Framework matrix"]
    row = [c.value for c in wb["Summary of qualitative findings"][2]]
    assert row[1].startswith("Travel cost") and row[7] == "Moderate confidence" and row[3].startswith("Minor concerns: One study")
    wbr = client.get(f"/api/projects/{pid}/export/workbook", headers=h)
    assert "Framework matrix" in load_workbook(io.BytesIO(wbr.content)).sheetnames
    # excerpts only for included studies; deleting a finding works
    assert client.post(f"{Q}/excerpts", headers=h, json={"ref_id": 99999, "text": "x"}).status_code == 400
    assert client.delete(f"{Q}/findings/{f}", headers=h).status_code == 200


def test_reviewer_can_code_but_outsider_cannot(client):
    h, pid, st = setup(client)
    rev, out = auth(client, "rev1"), auth(client, "out1")
    client.post(f"/api/projects/{pid}/members", headers=h, json={"username": "rev1"})
    Q = f"/api/projects/{pid}/qual"
    assert client.post(f"{Q}/codes", headers=rev, json={"name": "Stigma"}).status_code == 200
    assert client.post(f"{Q}/codes", headers=out, json={"name": "Nope"}).status_code == 403
