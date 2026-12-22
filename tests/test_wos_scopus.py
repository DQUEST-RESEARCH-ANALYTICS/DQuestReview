# Copyright (C) 2026 Data Quest Consults Ltd. All rights reserved.
"""Web of Science (plain text, tab-delimited) and Scopus CSV exports."""
from test_app import auth, client, upload  # noqa: F401  (client is a fixture)

from dquest import parsers

WOS_PLAIN = """\ufeffFN Clarivate Analytics Web of Science
VR 1.0
PT J
AU Amusan, K
   Obi, A
   Bello, T
AF Amusan, Kayode
   Obi, Ada
   Bello, Tunde
TI Machine learning for predicting tuberculosis treatment outcomes in
   south-west Nigeria
SO BMC INFECTIOUS DISEASES
DE tuberculosis; machine learning
ID RISK-FACTORS; MORTALITY
AB Background: Treatment success remains below target.
   Methods: We compared random forests with logistic regression.
PY 2022
VL 22
IS 1
BP 101
EP 110
DI 10.1186/s12879-022-0001-x
PM 35012345
UT WOS:000123456700001
ER

PT J
AU Smith, J
TI A record without a DOI or abstract
SO JOURNAL OF GLOBAL HEALTH
PY 2020
VL 10
AR 020401
UT WOS:000987654300002
ER

EF
"""

WOS_TAB = ("PT\tAU\tAF\tTI\tSO\tDE\tID\tAB\tPY\tVL\tIS\tBP\tEP\tAR\tDI\tPM\tUT\n"
           "J\tAmusan, K; Obi, A\tAmusan, Kayode; Obi, Ada\tMachine learning for TB outcomes\tBMC INFECTIOUS DISEASES\t"
           "tuberculosis; machine learning\tMORTALITY\tWe compared models.\t2022\t22\t1\t101\t110\t\t10.1186/s12879-022-0001-x\t35012345\tWOS:000123456700001\n"
           "J\tSmith, J\tSmith, John\tA second record\tJOURNAL OF GLOBAL HEALTH\t\t\t\t2020\t10\t\t\t\t020401\t\t\tWOS:000987654300002\n")

SCOPUS = ('\ufeff"Authors","Author full names","Author(s) ID","Title","Year","Source title","Volume","Issue","Art. No.",'
          '"Page start","Page end","Page count","Cited by","DOI","Link","Abstract","Author Keywords","Index Keywords",'
          '"PubMed ID","Document Type","Source","EID"\n'
          '"Amusan K.; Obi A.B.","Amusan, Kayode (1); Obi, Ada (2)","1;2","Machine learning for TB outcomes","2022",'
          '"BMC Infectious Diseases","22","1","","101","110","10","4","10.1186/s12879-022-0001-x",'
          '"https://www.scopus.com/inward/record.uri?eid=2-s2.0-1","We compared models.","tuberculosis; machine learning",'
          '"mortality; Nigeria","35012345","Article","Scopus","2-s2.0-1"\n'
          '"Smith J., Jones A.B.","","","An older export with comma-separated authors","2015","Journal of Global Health",'
          '"5","","020401","","","","","","","","","","","Article","Scopus","2-s2.0-2"\n')


def test_wos_plain_text():
    fmt, recs = parsers.detect_and_parse("savedrecs.txt", WOS_PLAIN)
    assert fmt == "wos" and len(recs) == 2
    r = recs[0]
    assert r["title"] == "Machine learning for predicting tuberculosis treatment outcomes in south-west Nigeria"
    assert r["authors"] == "Amusan, K; Obi, A; Bello, T"
    assert r["abstract"] == "Background: Treatment success remains below target. Methods: We compared random forests with logistic regression."
    assert r["journal"] == "BMC INFECTIOUS DISEASES" and r["year"] == "2022" and (r["volume"], r["issue"]) == ("22", "1")
    assert r["pages"] == "101-110" and r["doi"] == "10.1186/s12879-022-0001-x" and r["pmid"] == "35012345"
    assert r["keywords"] == "tuberculosis; machine learning; RISK-FACTORS; MORTALITY"
    assert r["url"] == "https://www.webofscience.com/wos/woscc/full-record/WOS:000123456700001"
    r2 = recs[1]
    assert r2["doi"] == "" and r2["abstract"] == "" and r2["pages"] == "020401"


def test_wos_tab_delimited_utf16(client):
    fmt, recs = parsers.detect_and_parse("savedrecs.txt", WOS_TAB)
    assert len(recs) == 2
    r = recs[0]
    assert r["authors"] == "Amusan, K; Obi, A" and r["pages"] == "101-110" and r["pmid"] == "35012345"
    assert r["keywords"] == "tuberculosis; machine learning; MORTALITY" and r["url"].endswith("WOS:000123456700001")
    assert recs[1]["pages"] == "020401"
    # Web of Science saves tab-delimited files as UTF-16 on Windows
    h = auth(client, "wos")
    pid = client.post("/api/projects", headers=h, json={"name": "WoS"}).json()["id"]
    files = {"file": ("savedrecs.txt", b"\xff\xfe" + WOS_TAB.encode("utf-16-le"), "text/plain")}
    r = client.post(f"/api/projects/{pid}/import", headers=h, files=files, data={"source_name": "Web of Science"})
    assert r.status_code == 200 and r.json()["count"] == 2


def test_scopus_csv(client):
    fmt, recs = parsers.detect_and_parse("scopus.csv", SCOPUS)
    assert fmt == "csv" and len(recs) == 2
    r = recs[0]
    assert r["authors"] == "Amusan K.; Obi A.B." and r["journal"] == "BMC Infectious Diseases"
    assert r["pages"] == "101-110" and r["pmid"] == "35012345" and r["doi"] == "10.1186/s12879-022-0001-x"
    assert r["keywords"] == "tuberculosis; machine learning; mortality; Nigeria" and "scopus.com" in r["url"]
    assert recs[1]["authors"] == "Smith J.; Jones A.B." and recs[1]["pages"] == "020401"
    h = auth(client, "sc")
    pid = client.post("/api/projects", headers=h, json={"name": "Scopus"}).json()["id"]
    upload(client, h, pid, "scopus.csv", SCOPUS, "Scopus")
    assert client.get(f"/api/projects/{pid}/imports", headers=h).json()[0]["record_count"] == 2
