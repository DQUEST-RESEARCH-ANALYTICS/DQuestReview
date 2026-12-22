# Copyright (C) 2026 Data Quest Consults Ltd. All rights reserved.
"""Parsers for common reference export formats: RIS, BibTeX, PubMed/MEDLINE (.nbib), Web of Science plain text
and tab-delimited, and CSV (including Scopus and Publish or Perish exports).

Every parser returns a list of dicts with the keys in FIELDS.
"""
import csv
import io
import re

FIELDS = ["title", "abstract", "authors", "year", "journal", "volume", "issue",
          "pages", "doi", "pmid", "url", "keywords"]


def _empty():
    return {k: "" for k in FIELDS}


def clean_doi(doi: str) -> str:
    doi = (doi or "").strip()
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", doi, flags=re.I)
    return doi.strip().rstrip(".").lower()


def _year(s: str) -> str:
    m = re.search(r"(1[5-9]\d\d|20\d\d)", s or "")
    return m.group(1) if m else ""


def _finish(rec: dict, authors: list, keywords: list, sp="", ep="") -> dict:
    rec["authors"] = "; ".join(a.strip() for a in authors if a.strip())
    rec["keywords"] = "; ".join(k.strip() for k in keywords if k.strip())
    if sp and not rec["pages"]:
        rec["pages"] = f"{sp}-{ep}" if ep else sp
    rec["doi"] = clean_doi(rec["doi"])
    rec["year"] = _year(rec["year"])
    for k in FIELDS:
        rec[k] = re.sub(r"\s+", " ", rec[k] or "").strip()
    return rec


# ---------------------------------------------------------------- RIS
RIS_MAP = {
    "TI": "title", "T1": "title", "CT": "title",
    "AB": "abstract", "N2": "abstract",
    "PY": "year", "Y1": "year", "DA": "year",
    "JO": "journal", "JF": "journal", "T2": "journal", "JA": "journal", "J2": "journal",
    "VL": "volume", "IS": "issue", "DO": "doi", "UR": "url", "AN": "pmid",
}


def parse_ris(text: str) -> list:
    out, rec, authors, keywords, sp, ep = [], None, [], [], "", ""
    last = None
    for line in text.splitlines():
        m = re.match(r"^([A-Z][A-Z0-9])  -\s?(.*)$", line)
        if not m:
            if rec is not None and last and line.strip():  # continuation line
                if last in ("AU", "A1", "A2"):
                    continue
                key = RIS_MAP.get(last)
                if key in ("title", "abstract"):
                    rec[key] += " " + line.strip()
            continue
        tag, val = m.group(1), m.group(2).strip()
        last = tag
        if tag == "TY":
            rec, authors, keywords, sp, ep = _empty(), [], [], "", ""
        elif rec is None:
            continue
        elif tag == "ER":
            out.append(_finish(rec, authors, keywords, sp, ep))
            rec = None
        elif tag in ("AU", "A1"):
            authors.append(val)
        elif tag == "KW":
            keywords.append(val)
        elif tag == "SP":
            sp = val
        elif tag == "EP":
            ep = val
        elif tag in RIS_MAP or tag not in ("TY", "ER", "AU", "A1", "KW", "SP", "EP"):
            # keep every tag's raw values too (decision imports read N1 notes, LB labels, etc.)
            rec.setdefault("_tags", {}).setdefault(tag, []).append(val)
            if tag not in RIS_MAP:
                continue
            key = RIS_MAP[tag]
            if key == "pmid" and not val.isdigit():
                continue
            if key == "journal" and rec["journal"]:
                continue  # keep first journal-ish tag
            if not rec[key] or key == "abstract":
                rec[key] = (rec[key] + " " + val).strip() if key == "abstract" else val
    if rec is not None and (rec["title"] or authors):
        out.append(_finish(rec, authors, keywords, sp, ep))
    return out


# ---------------------------------------------------------------- PubMed MEDLINE (.nbib / .txt)
def parse_medline(text: str) -> list:
    out = []
    for block in re.split(r"\n\s*\n(?=PMID-)", text.strip()):
        rec, authors, keywords = _empty(), [], []
        tag = None
        fields = []
        for line in block.splitlines():
            m = re.match(r"^([A-Z]{2,4})\s*- (.*)$", line)
            if m:
                tag = m.group(1)
                fields.append([tag, m.group(2)])
            elif fields and line.startswith("      "):
                fields[-1][1] += " " + line.strip()
        for tag, val in fields:
            val = val.strip()
            if tag == "PMID":
                rec["pmid"] = val
            elif tag == "TI":
                rec["title"] = val
            elif tag == "AB":
                rec["abstract"] = val
            elif tag == "FAU":
                authors.append(val)
            elif tag == "AU" and not any(t == "FAU" for t, _ in fields):
                authors.append(val)
            elif tag == "DP":
                rec["year"] = val
            elif tag == "JT":
                rec["journal"] = val
            elif tag == "TA" and not rec["journal"]:
                rec["journal"] = val
            elif tag == "VI":
                rec["volume"] = val
            elif tag == "IP":
                rec["issue"] = val
            elif tag == "PG":
                rec["pages"] = val
            elif tag in ("MH", "OT"):
                keywords.append(val)
            elif tag in ("AID", "LID") and val.endswith("[doi]") and not rec["doi"]:
                rec["doi"] = val.replace("[doi]", "")
        if rec["title"] or rec["pmid"]:
            if rec["pmid"]:
                rec["url"] = f"https://pubmed.ncbi.nlm.nih.gov/{rec['pmid']}/"
            out.append(_finish(rec, authors, keywords))
    return out


# ---------------------------------------------------------------- BibTeX
def _bib_entries(text: str):
    i = 0
    while True:
        m = re.compile(r"@(\w+)\s*\{", re.S).search(text, i)
        if not m:
            return
        etype = m.group(1).lower()
        depth, j = 1, m.end()
        while j < len(text) and depth:
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
            j += 1
        body = text[m.end(): j - 1]
        i = j
        if etype in ("comment", "string", "preamble"):
            continue
        yield body


def _bib_fields(body: str) -> dict:
    fields = {}
    comma = body.find(",")
    s = body[comma + 1:] if comma >= 0 else body
    i, n = 0, len(s)
    while i < n:
        m = re.compile(r"\s*([\w\-:]+)\s*=\s*").match(s, i)
        if not m:
            nxt = s.find(",", i)
            if nxt < 0:
                break
            i = nxt + 1
            continue
        key = m.group(1).lower()
        i = m.end()
        if i < n and s[i] == "{":
            depth, j = 1, i + 1
            while j < n and depth:
                if s[j] == "{":
                    depth += 1
                elif s[j] == "}":
                    depth -= 1
                j += 1
            val = s[i + 1: j - 1]
            i = j
        elif i < n and s[i] == '"':
            j = i + 1
            while j < n and not (s[j] == '"' and s[j - 1] != "\\"):
                j += 1
            val = s[i + 1: j]
            i = j + 1
        else:
            j = s.find(",", i)
            j = n if j < 0 else j
            val = s[i:j]
            i = j
        fields[key] = re.sub(r"[{}]", "", val).replace("\\&", "&").strip()
        nxt = s.find(",", i)
        i = n if nxt < 0 else nxt + 1
    return fields


def parse_bibtex(text: str) -> list:
    out = []
    for body in _bib_entries(text):
        f = _bib_fields(body)
        rec = _empty()
        rec["title"] = f.get("title", "")
        rec["abstract"] = f.get("abstract", "")
        rec["year"] = f.get("year", "") or f.get("date", "")
        rec["journal"] = f.get("journal", "") or f.get("journaltitle", "") or f.get("booktitle", "")
        rec["volume"] = f.get("volume", "")
        rec["issue"] = f.get("number", "") or f.get("issue", "")
        rec["pages"] = f.get("pages", "").replace("--", "-")
        rec["doi"] = f.get("doi", "")
        rec["pmid"] = f.get("pmid", "")
        rec["url"] = f.get("url", "")
        authors = [a for a in re.split(r"\s+and\s+", f.get("author", "")) if a]
        keywords = re.split(r"[;,]", f.get("keywords", "")) if f.get("keywords") else []
        out.append(_finish(rec, authors, keywords))
    return out


# ---------------------------------------------------------------- Web of Science
# Web of Science "Plain text file" and "Tab delimited file" exports use the same two-letter field tags.
WOS_MAP = {"TI": "title", "AB": "abstract", "SO": "journal", "PY": "year", "VL": "volume", "IS": "issue",
           "DI": "doi", "PM": "pmid"}
WOS_RECORD = "https://www.webofscience.com/wos/woscc/full-record/"


def _wos_finish(f: dict) -> dict:
    """f: tag → list of lines. Builds one record."""
    rec = _empty()
    for tag, field in WOS_MAP.items():
        rec[field] = " ".join(f.get(tag, []))
    if not rec["year"]:
        rec["year"] = " ".join(f.get("EA", []))            # early access date, for records not yet in an issue
    authors = f.get("AU") or f.get("AF") or []
    if len(authors) == 1 and ";" in authors[0]:           # tab-delimited: one cell, "Smith, J; Jones, A"
        authors = authors[0].split(";")
    keywords = []
    for tag in ("DE", "ID"):                               # author keywords, then Keywords Plus
        keywords += re.split(r";", " ".join(f.get(tag, [])))
    if not rec["doi"] and f.get("D2"):
        rec["doi"] = " ".join(f["D2"])                     # book DOI
    ar = " ".join(f.get("AR", []))                         # article number, for journals without pages
    ut = " ".join(f.get("UT", []))
    if ut:
        rec["url"] = WOS_RECORD + ut
    rec = _finish(rec, authors, keywords, " ".join(f.get("BP", [])) or ar, " ".join(f.get("EP", [])))
    rec["title"] = rec["title"].rstrip(".")
    return rec


def is_wos_plain(text: str) -> bool:
    head = text.lstrip("\ufeff").lstrip()[:300]
    return bool(re.match(r"^FN (Clarivate|Thomson Reuters)", head) or re.match(r"^FN [^\n]*\nVR ", head)
                or (re.match(r"^PT [A-Z]\s*$", head.split("\n", 1)[0]) and "\nER" in text[:20000]))


def parse_wos(text: str) -> list:
    """Web of Science plain text: a tag in the first two columns, its value from column 4, continuation lines
    indented by three spaces, each record closed by ER and the file by EF."""
    out, f, last = [], None, None
    for line in text.lstrip("\ufeff").splitlines():
        tag, val = line[:2], line[3:].strip()
        if line.startswith("   ") and f is not None and last:
            if val:
                f[last].append(val)
            continue
        if tag in ("FN", "VR", "EF") or not tag.strip():
            continue
        if tag == "ER":
            if f is not None:
                rec = _wos_finish(f)
                if rec["title"] or rec["doi"]:
                    out.append(rec)
            f, last = None, None
            continue
        if f is None:
            f = {}
        f.setdefault(tag, [])
        if val:
            f[tag].append(val)
        last = tag
    return out


def _wos_tab_rows(reader, headers) -> list:
    out = []
    for r in reader:
        f = {}
        for h, orig in headers.items():
            v = (r.get(orig) or "").strip()
            if v:
                f[h.upper()] = [v]
        rec = _wos_finish(f)
        if rec["title"] or rec["doi"]:
            out.append(rec)
    return out


# ---------------------------------------------------------------- CSV
CSV_ALIASES = {
    "title": ["title", "article title", "document title", "primary_title", "ti"],
    "abstract": ["abstract", "ab"],
    "authors": ["authors", "author", "author full names", "au"],
    "year": ["year", "publication year", "published year", "publication_year", "py", "pubyear", "date"],
    "journal": ["journal", "source title", "source", "publication title", "journal/book", "so"],
    "volume": ["volume", "vl"],
    "issue": ["issue", "number", "is"],
    "pages": ["pages", "page"],
    "doi": ["doi", "di"],
    "pmid": ["pmid", "pubmed id", "pubmed_id"],
    "url": ["url", "link", "articleurl"],
    "keywords": ["keywords", "author keywords", "index keywords", "de"],
}


def parse_csv(text: str) -> list:
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    headers = {h.strip().lower(): h for h in (reader.fieldnames or []) if h}
    colmap = {}
    for field, aliases in CSV_ALIASES.items():
        for a in aliases:
            if a in headers:
                colmap[field] = headers[a]
                break
    # Web of Science "Tab delimited file": the columns are the plain-text field tags (PT, AU, TI, SO, BP, UT …)
    if {"pt", "ti", "so", "ut"} <= set(headers) or {"pt", "au", "ti", "py"} <= set(headers):
        return _wos_tab_rows(reader, headers)
    # Scopus CSV: pages in "Page start" / "Page end", keywords in two columns, authors separated by ";"
    # (older exports: ","), and an EID record number
    scopus = "eid" in headers or ("source title" in headers and "page start" in headers)
    # Publish or Perish (Google Scholar and other searches): authors are comma-separated ("J Smith, A Jones"),
    # pages come as StartPage / EndPage
    pop = "gsrank" in headers or ("articleurl" in headers and "cites" in headers)
    out = []
    for r in reader:
        rec = _empty()
        for field, col in colmap.items():
            rec[field] = (r.get(col) or "").strip()
        if not (rec["title"] or rec["doi"]):
            continue
        rec["_row"] = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if isinstance(v, str)}
        if scopus:
            row = rec["_row"]
            authors = rec["authors"]                                  # "Smith J.; Jones A.B." or, older, "Smith J., Jones A.B."
            authors = authors.split(";") if ";" in authors else re.split(r"(?<=\.),\s+", authors)
            keywords = [k for col in ("author keywords", "index keywords") for k in row.get(col, "").split(";")]
            sp, ep = row.get("page start", ""), row.get("page end", "")
            if not sp and row.get("art. no.", ""):
                sp = row["art. no."]
            out.append(_finish(rec, authors, keywords, sp, ep))
            continue
        if pop:
            sp, ep = rec["_row"].get("startpage", ""), rec["_row"].get("endpage", "")
            if sp and not rec["pages"]:
                rec["pages"] = sp + (f"-{ep}" if ep and ep != sp else "")
            authors = [a.strip() for a in rec["authors"].split(",") if a.strip() and a.strip() != "…"]
            keywords = []
            out.append(_finish(rec, authors, keywords))
            continue
        authors = re.split(r";|\s+and\s+", rec["authors"]) if rec["authors"] else []
        keywords = re.split(r";", rec["keywords"]) if rec["keywords"] else []
        out.append(_finish(rec, authors, keywords))
    return out


def detect_and_parse(filename: str, text: str) -> tuple:
    """Return (format_name, records)."""
    text = text.lstrip("﻿")
    name = (filename or "").lower()
    head = text.lstrip()[:2000]
    if name.endswith((".bib", ".bibtex")) or head.startswith("@"):
        return "bibtex", parse_bibtex(text)
    if name.endswith(".nbib") or re.match(r"^PMID-", head):
        return "medline", parse_medline(text)
    if name.endswith((".ris", ".enw")) or re.match(r"^TY  -", head):
        return "ris", parse_ris(text)
    if is_wos_plain(text):
        return "wos", parse_wos(text)
    if name.endswith((".csv", ".tsv", ".txt")):
        return "csv", parse_csv(text)
    # last resort: try them in turn
    for fmt, fn in (("ris", parse_ris), ("medline", parse_medline), ("bibtex", parse_bibtex), ("csv", parse_csv)):
        try:
            recs = fn(text)
        except Exception:
            recs = []
        if recs:
            return fmt, recs
    return "unknown", []


def to_ris(refs: list) -> str:
    lines = []
    for r in refs:
        lines.append("TY  - JOUR")
        for a in (r.get("authors") or "").split(";"):
            if a.strip():
                lines.append(f"AU  - {a.strip()}")
        for tag, key in (("TI", "title"), ("AB", "abstract"), ("PY", "year"), ("JO", "journal"),
                         ("VL", "volume"), ("IS", "issue"), ("DO", "doi"), ("UR", "url"), ("AN", "pmid")):
            if r.get(key):
                lines.append(f"{tag}  - {r[key]}")
        if r.get("pages"):
            sp, _, ep = r["pages"].partition("-")
            lines.append(f"SP  - {sp}")
            if ep:
                lines.append(f"EP  - {ep}")
        for k in (r.get("keywords") or "").split(";"):
            if k.strip():
                lines.append(f"KW  - {k.strip()}")
        lines.append("ER  - ")
        lines.append("")
    return "\n".join(lines)
