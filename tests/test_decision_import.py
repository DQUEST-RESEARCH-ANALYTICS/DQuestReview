# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Data Quest Consults Ltd
import io

from tests.test_app import auth, client  # noqa: F401

ASR_CSV = """title,abstract,authors,doi,asreview_label,asreview_note
Yoga for back pain,An RCT,Smith J,10.1/a,1,good fit
Knee surgery outcomes,Cohort,Lee K,10.1/b,0,
Unseen record,Abstract,Doe A,10.1/c,,
"""

ASR_RIS = """TY  - JOUR
TI  - Relevant one
N1  - ASReview_relevant
ER  -
TY  - JOUR
TI  - Irrelevant one
N1  - ASReview_irrelevant
ER  -
"""

RAYYAN_CSV = '''key,title,authors,journal,year,abstract,notes,doi
1,Exercise therapy trial,Ann B,J Pain,2020,abc,"RAYYAN-INCLUSION: {""Ann""=>""Included"", ""Bo""=>""Included""} | RAYYAN-LABELS: RCT,adults",10.2/a
2,Wrong population study,Cy D,J X,2019,abc,"RAYYAN-INCLUSION: {""Ann""=>""Excluded"", ""Bo""=>""Excluded""} | RAYYAN-EXCLUSION-REASONS: wrong population,background article",10.2/b
3,Split decision,Ed F,J Y,2018,abc,"RAYYAN-INCLUSION: {""Ann""=>""Included"", ""Bo""=>""Maybe""}",10.2/c
'''

COV_CSV = """Title,Authors,Abstract,Published Year,Journal,DOI,Covidence #,Tags,Exclusion reason
Wrong design paper,Gee H,abc,2021,J Z,10.3/a,#12,adults,Wrong study design
Other paper,Ivy J,abc,2022,J Z,10.3/b,#13,,
"""


def imp(client, h, pid, name, text, **form):
    data = {"source_name": "Exported", "source_type": "database", **form}
    return client.post(f"/api/projects/{pid}/import", headers=h, data=data,
                       files={"file": (name, io.BytesIO(text.encode()), "text/plain")})


def refs(client, h, pid):
    return {r["title"]: r for r in client.get(f"/api/projects/{pid}/refs?limit=500", headers=h).json()["items"]}


def test_asreview_csv_and_ris(client):
    h = auth(client, "owner1")
    pid = client.post("/api/projects", headers=h, json={"name": "R"}).json()["id"]
    r = imp(client, h, pid, "asreview_export.csv", ASR_CSV, decisions_from="asreview")
    assert r.status_code == 200, r.text
    assert r.json()["decisions"] == {"ta_include": 1, "ta_exclude": 1, "undecided": 1}
    rs = refs(client, h, pid)
    assert rs["Yoga for back pain"]["ta_status"] == "include"
    assert rs["Knee surgery outcomes"]["ta_status"] == "exclude"
    assert rs["Unseen record"]["ta_status"] == "unscreened"
    assert rs["Yoga for back pain"]["import_note"] == "ASReview note: good fit"
    r = imp(client, h, pid, "asr.ris", ASR_RIS, decisions_from="asreview")
    assert r.json()["decisions"] == {"ta_include": 1, "ta_exclude": 1}


def test_rayyan_labels_reasons_and_splits(client):
    h = auth(client, "owner1")
    pid = client.post("/api/projects", headers=h, json={"name": "R"}).json()["id"]
    r = imp(client, h, pid, "articles.csv", RAYYAN_CSV, decisions_from="rayyan", decision_stage="ft")
    assert r.status_code == 200, r.text
    assert r.json()["decisions"] == {"ft_include": 1, "ft_exclude": 1, "undecided": 1}
    rs = refs(client, h, pid)
    assert rs["Exercise therapy trial"]["ft_status"] == "include"
    assert rs["Wrong population study"]["ft_status"] == "exclude"
    assert rs["Wrong population study"]["ft_final_reason"] == "Wrong population"
    assert rs["Split decision"]["ta_status"] == "unscreened"
    labels = {l["name"] for l in client.get(f"/api/projects/{pid}/labels", headers=h).json()}
    assert {"RCT", "adults", "Rayyan: undecided or split"} <= labels
    assert "Ann included" in rs["Exercise therapy trial"]["import_note"]


def test_covidence_list_choice_and_owner_only(client):
    h, rev = auth(client, "owner1"), auth(client, "rev1")
    pid = client.post("/api/projects", headers=h, json={"name": "R"}).json()["id"]
    client.post(f"/api/projects/{pid}/members", headers=h, json={"username": "rev1"})
    assert imp(client, h, pid, "cov.csv", COV_CSV, decisions_from="covidence").status_code == 400   # list not chosen
    assert imp(client, rev, pid, "cov.csv", COV_CSV, decisions_from="covidence", covidence_list="ft_exclude").status_code == 403
    r = imp(client, h, pid, "cov.csv", COV_CSV, decisions_from="covidence", covidence_list="ft_exclude")
    assert r.json()["decisions"] == {"ft_exclude": 2}
    rs = refs(client, h, pid)
    assert rs["Wrong design paper"]["ft_final_reason"] == "Wrong study design"
    assert rs["Other paper"]["ft_final_reason"] == "Reason not recorded"
    assert rs["Wrong design paper"]["year"] == "2021" and rs["Wrong design paper"]["import_note"] == "Covidence #12"
    # PRISMA counts the full-text exclusions with their reasons
    prisma = client.get(f"/api/projects/{pid}/prisma", headers=h).json()
    assert "Wrong study design" in str(prisma)


def test_excel_import(client):
    from openpyxl import Workbook
    h = auth(client, "owner1")
    pid = client.post("/api/projects", headers=h, json={"name": "R"}).json()["id"]
    wb = Workbook(); ws = wb.active
    ws.append(["title", "abstract", "asreview_label"]); ws.append(["A paper", "x", 1]); ws.append(["B paper", "y", 0])
    buf = io.BytesIO(); wb.save(buf)
    r = client.post(f"/api/projects/{pid}/import", headers=h, data={"decisions_from": "asreview"},
                    files={"file": ("export.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert r.status_code == 200, r.text
    assert r.json()["decisions"] == {"ta_include": 1, "ta_exclude": 1}
