# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Data Quest Consults Ltd
"""Read screening decisions from other review tools' exports.

Supported:
  * ASReview LAB  - CSV/TSV/Excel export with an `asreview_label` column (1 relevant, 0 irrelevant,
                    empty not seen; older versions call it `included` or `label_included`), or a RIS
                    export whose notes say ASReview_relevant / ASReview_irrelevant / ASReview_not_seen.
  * Rayyan        - CSV or RIS export. Each record's notes hold
                    `RAYYAN-INCLUSION: {"Ann"=>"Included", "Bo"=>"Excluded"}`, `RAYYAN-LABELS: a,b`
                    and `RAYYAN-EXCLUSION-REASONS: wrong population`.
  * Covidence     - CSV or RIS export of one list (for example "Irrelevant" or "Excluded at full text").
                    The file does not say which list it came from, so the person chooses it.

Each function takes the records returned by parsers.detect_and_parse (which keep raw RIS tags in
`_tags` and raw CSV columns in `_row`) and adds a `_dec` dict:
  {"ta": include|exclude|None, "ft": include|exclude|None, "reason": str, "labels": [str], "note": str}
"""
import re

TOOLS = ("asreview", "rayyan", "covidence")
COVIDENCE_LISTS = {
    "ta_include": ("include", None, "Sent to full text"),
    "ta_exclude": ("exclude", None, "Excluded at title/abstract (Irrelevant)"),
    "ft_include": ("include", "include", "Included studies"),
    "ft_exclude": ("include", "exclude", "Excluded at full text"),
}


def _notes(rec) -> list:
    """All free-text note values of a record, from RIS N1/NO/AD tags or CSV notes columns."""
    out = []
    for tag in ("N1", "NO", "RN"):
        out += rec.get("_tags", {}).get(tag, [])
    row = rec.get("_row", {})
    for col in ("notes", "note", "n1"):
        if row.get(col):
            out.append(row[col])
    return out


def _blank():
    return {"ta": None, "ft": None, "reason": "", "labels": [], "note": ""}


# ---------------------------------------------------------------- ASReview
ASR_COLS = ("asreview_label", "included", "label_included", "final_included", "label")


def asreview(recs: list) -> list:
    for rec in recs:
        d = _blank()
        row = rec.get("_row", {})
        val = None
        for c in ASR_COLS:
            if c in row:
                val = row[c].strip().lower()
                break
        if val is None:
            notes = " ".join(_notes(rec)).lower()
            if "asreview_relevant" in notes:
                val = "1"
            elif "asreview_irrelevant" in notes:
                val = "0"
            else:
                val = ""
        if val in ("1", "1.0", "true", "yes", "relevant", "included"):
            d["ta"] = "include"
        elif val in ("0", "0.0", "false", "no", "irrelevant", "excluded"):
            d["ta"] = "exclude"
        note = row.get("asreview_note") or row.get("asreview_notes") or ""
        d["note"] = ("ASReview note: " + note) if note else ""
        rec["_dec"] = d
    return recs


# ---------------------------------------------------------------- Rayyan
_RAY_INC = re.compile(r"RAYYAN-INCLUSION:\s*\{(.*?)\}", re.I | re.S)
_RAY_PAIR = re.compile(r'"([^"]*)"\s*=>\s*"([^"]*)"')
_RAY_LABELS = re.compile(r"RAYYAN-LABELS:\s*(.*?)(?:\s*\|\s*RAYYAN-|$)", re.I | re.S)
_RAY_REASONS = re.compile(r"RAYYAN-EXCLUSION-REASONS:\s*(.*?)(?:\s*\|\s*RAYYAN-|$)", re.I | re.S)


def _split_list(s: str) -> list:
    return [x.strip() for x in re.split(r"[,;]", s or "") if x.strip()]


def rayyan(recs: list, stage: str = "ta") -> list:
    """Rayyan decisions apply to one stage (title/abstract by default). Unanimous include or exclude
    becomes the decision; a split, a Maybe or no decision leaves the record to screen again."""
    stage = "ft" if stage == "ft" else "ta"
    for rec in recs:
        d = _blank()
        text = " | ".join(_notes(rec))
        votes = {}
        m = _RAY_INC.search(text)
        if m:
            votes = {k.strip(): v.strip().lower() for k, v in _RAY_PAIR.findall(m.group(1))}
        decided = {("include" if v.startswith("incl") else "exclude" if v.startswith("excl") else "maybe")
                   for v in votes.values()}
        final = decided.pop() if len(decided) == 1 else None
        if final == "maybe":
            final = None
        if stage == "ft":
            d["ta"] = "include" if final else None
            d["ft"] = final
        else:
            d["ta"] = final
        m = _RAY_LABELS.search(text)
        d["labels"] = _split_list(m.group(1)) if m else []
        m = _RAY_REASONS.search(text)
        reasons = _split_list(m.group(1)) if m else []
        if final == "exclude" and reasons:
            d["reason"] = reasons[0][:1].upper() + reasons[0][1:]
        if votes:
            d["note"] = "Rayyan: " + "; ".join(f"{k} {v}" for k, v in votes.items())
            if not final:
                d["labels"].append("Rayyan: undecided or split")
        rec["_dec"] = d
    return recs


# ---------------------------------------------------------------- Covidence
def covidence(recs: list, which: str) -> list:
    if which not in COVIDENCE_LISTS:
        raise ValueError("Choose which Covidence list this file was exported from.")
    ta, ft, _ = COVIDENCE_LISTS[which]
    for rec in recs:
        d = _blank()
        d["ta"], d["ft"] = ta, ft
        row = rec.get("_row", {})
        reason = row.get("exclusion reason") or row.get("reason for exclusion") or row.get("exclusion_reason") or ""
        if ft == "exclude" and reason:
            d["reason"] = reason.strip()
        tags = row.get("tags") or "; ".join(rec.get("_tags", {}).get("LB", []))
        d["labels"] = _split_list(tags)
        cov_id = row.get("covidence #") or row.get("covidence id") or ""
        d["note"] = f"Covidence #{cov_id.lstrip('#')}" if cov_id else ""
        rec["_dec"] = d
    return recs


def apply(tool: str, recs: list, stage: str = "ta", covidence_list: str = "") -> list:
    if tool == "asreview":
        return asreview(recs)
    if tool == "rayyan":
        return rayyan(recs, stage)
    if tool == "covidence":
        return covidence(recs, covidence_list)
    raise ValueError(f"Unknown tool {tool!r}")


def xlsx_to_csv(raw: bytes) -> str:
    """First worksheet of an Excel file as CSV text (ASReview can export .xlsx)."""
    import csv
    import io
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(raw), read_only=True, data_only=True).worksheets[0]
    buf = io.StringIO()
    w = csv.writer(buf)
    for r in ws.iter_rows(values_only=True):
        w.writerow(["" if v is None else v for v in r])
    return buf.getvalue()
