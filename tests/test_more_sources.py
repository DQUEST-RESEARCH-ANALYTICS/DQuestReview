# Copyright (C) 2026 Data Quest Consults Ltd. All rights reserved.
"""Semantic Scholar and Crossref searches (responses mocked) and Publish or Perish CSV imports."""
import json

import pytest
from test_app import auth, client, upload  # noqa: F401  (client is a fixture)

from dquest import main as _main  # noqa: F401,E402
from dquest import parsers, sources  # noqa: E402

S2_PAGE1 = {"total": 3, "token": "t2", "data": [
    {"paperId": "a", "title": "Machine learning for tuberculosis outcomes", "abstract": "We trained models.",
     "authors": [{"name": "Ada Obi"}, {"name": "Tunde Bello"}], "year": 2021, "venue": "BMC Med",
     "journal": {"name": "BMC Medicine", "volume": "19", "pages": " 12 - 20"}, "externalIds": {"DOI": "10.1186/X1", "PubMed": "3456"},
     "url": "https://www.semanticscholar.org/paper/a", "fieldsOfStudy": ["Medicine"]},
    {"paperId": "b", "title": "Random forests and TB", "abstract": None, "authors": [], "year": 2019, "venue": "", "journal": None,
     "externalIds": {}, "url": "", "fieldsOfStudy": None}]}
S2_PAGE2 = {"total": 3, "data": [{"paperId": "c", "title": "Neural networks in TB care", "authors": [], "year": 2020, "externalIds": {}}]}

CR = {"message": {"total-results": 1234567, "next-cursor": "c2", "items": [
    {"DOI": "10.4314/ajhs.v1i1.1", "title": ["Tuberculosis outcomes in Ile-Ife"], "author": [{"family": "Amusan", "given": "K"}],
     "issued": {"date-parts": [[2018, 3]]}, "container-title": ["African Journal of Health Sciences"], "volume": "1", "issue": "1",
     "page": "1-9", "abstract": "<jats:title>Abstract</jats:title><jats:p>Treatment success was 80%.</jats:p>",
     "URL": "https://doi.org/10.4314/ajhs.v1i1.1", "subject": ["Public Health"]}]}}


def test_semantic_scholar_records_paging_and_filters(monkeypatch):
    calls = []

    def fake(path, params, api_key=""):
        calls.append(params)
        return S2_PAGE2 if params.get("token") else S2_PAGE1
    monkeypatch.setattr(sources, "_s2_get", fake)
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    recs = sources.s2_fetch('tuberculosis + "machine learning" | year=2015- & publicationTypes=JournalArticle', 10)
    assert [r["title"] for r in recs] == ["Machine learning for tuberculosis outcomes", "Random forests and TB", "Neural networks in TB care"]
    r = recs[0]
    assert r["authors"] == "Ada Obi; Tunde Bello" and r["doi"] == "10.1186/x1" and r["pmid"] == "3456"
    assert r["journal"] == "BMC Medicine" and r["pages"] == "12-20" and r["year"] == "2021"
    assert calls[0]["query"] == 'tuberculosis + "machine learning"' and calls[0]["year"] == "2015-"
    assert calls[0]["publicationTypes"] == "JournalArticle" and calls[1]["token"] == "t2"
    with pytest.raises(sources.SourceError):
        sources.split_filters("x | colour=red", sources.S2_FILTERS)


def test_crossref_records_and_filters(monkeypatch):
    seen = []

    def fake(url, params=None, **kw):
        seen.append(params)
        return json.dumps(CR if params.get("rows") else {"message": {"total-results": 1234567}})
    monkeypatch.setattr(sources, "_get", fake)
    assert sources.crossref_count("tuberculosis outcome | from-pub-date:2015,type:journal-article", "a@b.org")["count"] == 1234567
    assert seen[0]["filter"] == "from-pub-date:2015,type:journal-article" and seen[0]["query"] == "tuberculosis outcome"
    r = sources.crossref_fetch("tuberculosis outcome", 1)[0]
    assert r["title"] == "Tuberculosis outcomes in Ile-Ife" and r["authors"] == "Amusan, K" and r["year"] == "2018"
    assert r["abstract"] == "Treatment success was 80%." and r["pages"] == "1-9" and r["doi"] == "10.4314/ajhs.v1i1.1"
    with pytest.raises(sources.SourceError):
        sources.crossref_count("x | colour:red")


def test_search_endpoints_use_new_sources(client, monkeypatch):
    h = auth(client, "seyi")
    pid = client.post("/api/projects", headers=h, json={"name": "TB"}).json()["id"]
    monkeypatch.setattr(sources, "_s2_get", lambda path, params, api_key="": S2_PAGE2 if params.get("token") else S2_PAGE1)
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    assert client.post(f"/api/projects/{pid}/search/count", headers=h, json={"source": "semanticscholar", "query": "tb"}).json()["count"] == 3
    r = client.post(f"/api/projects/{pid}/search/import", headers=h, json={"source": "semanticscholar", "query": "tb"}).json()
    assert r["count"] == 3
    imp = client.get(f"/api/projects/{pid}/imports", headers=h).json()[0]
    assert imp["source_name"] == "Semantic Scholar" and imp["search_query"] == "tb"
    assert client.post(f"/api/projects/{pid}/search/count", headers=h,
                       json={"source": "semanticscholar", "query": "tb | colour=red"}).status_code == 502
    # the optional key is saved, never shown
    client.put("/api/me/settings", headers=h, json={"s2_key": "k123"})
    assert client.get("/api/me/settings", headers=h).json()["s2_key_set"] is True


POP_CSV = ("Cites,Authors,Title,Year,Source,Publisher,ArticleURL,CitesURL,GSRank,QueryDate,Type,DOI,ISSN,CitationURL,Volume,Issue,"
           "StartPage,EndPage,ECC,CitesPerYear,CitesPerAuthor,AuthorCount,Age,Abstract,FullTextURL,RelatedURL\n"
           '42,"K Amusan, A Obi, T Bello",Machine learning for TB treatment outcomes,2022,BMC Infectious Diseases,Springer,'
           'https://example.org/a,,1,2026-12-22,,10.1186/s12879-022-1,,,22,1,101,110,42,10.5,14,3,4,'
           '"We compared random forests … with logistic regression …",,\n')


def test_publish_or_perish_csv(client):
    fmt, recs = parsers.detect_and_parse("scholar.csv", POP_CSV)
    r = recs[0]
    assert fmt == "csv" and r["authors"] == "K Amusan; A Obi; T Bello"
    assert r["journal"] == "BMC Infectious Diseases" and r["pages"] == "101-110" and r["url"] == "https://example.org/a"
    assert r["doi"] == "10.1186/s12879-022-1" and r["year"] == "2022"
    assert sources.is_incomplete(r["abstract"])        # a snippet: offered for completion from PubMed/OpenAlex
    h = auth(client, "gs")
    pid = client.post("/api/projects", headers=h, json={"name": "GS"}).json()["id"]
    upload(client, h, pid, "scholar.csv", POP_CSV, "Google Scholar (via Publish or Perish)")
    assert client.get(f"/api/projects/{pid}/imports", headers=h).json()[0]["record_count"] == 1
