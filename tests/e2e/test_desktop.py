# Copyright (C) 2026 Data Quest Consults Ltd. All rights reserved.
"""The desktop app, used the way a reviewer uses it: one person, signed in automatically."""
import io
import re

from conftest import expect_toast, go, make_pdf, wait_loaded

RIS = """TY  - JOUR
AU  - Okafor, C
TI  - Metformin versus placebo for glycaemic control in adults with type 2 diabetes
AB  - Randomised trial of metformin in 300 adults; HbA1c fell by 1.1 percentage points.
PY  - 2019
JO  - Diabetes Care
DO  - 10.5555/met.2019.01
ER  -

TY  - JOUR
AU  - Mensah, K
TI  - Metformin and weight in adolescents with obesity: a randomised trial
AB  - 120 adolescents received metformin or placebo for 12 months.
PY  - 2021
JO  - Pediatrics
DO  - 10.5555/met.2021.02
ER  -

TY  - JOUR
AU  - Silva, R
TI  - Hospital parking charges and visitor satisfaction
AB  - Survey of 500 hospital visitors about parking.
PY  - 2018
JO  - Health Policy
DO  - 10.5555/park.2018.03
ER  -

TY  - JOUR
AU  - Okafor, C.
TI  - Metformin vs placebo for glycaemic control in adults with type 2 diabetes.
PY  - 2019
JO  - Diabetes care
DO  - https://doi.org/10.5555/MET.2019.01
ER  -
"""


def open_app(server, new_page):
    page = new_page()
    page.goto(server.url)
    wait_loaded(page)
    page.wait_for_selector("#np")          # list of reviews: signed in without a password
    assert "Sign out" in page.inner_text("#userbox")
    return page


def create_review(page, name, review_type):
    page.fill("#np [name=name]", name)
    page.select_option("#rtype", review_type)
    page.click("#np button.primary")
    page.wait_for_url(re.compile(r"#/p/\d+/protocol"))
    wait_loaded(page)
    return int(re.search(r"#/p/(\d+)/", page.url).group(1))


def screen_all(page, decide):
    """Screen every record in the queue with the keyboard; decide(title) returns 'i' or 'e'."""
    seen = []
    while page.query_selector(".screen-card .title"):
        title = page.inner_text(".screen-card .title")
        seen.append(title)
        page.keyboard.press(decide(title))
        page.wait_for_function("t => { const el = document.querySelector('.screen-card .title');"
                               " return !el || el.textContent !== t; }", arg=title)
        wait_loaded(page)
        assert len(seen) < 20
    assert "Nothing left for you here" in page.inner_text("#app")
    return seen


def test_review_from_import_to_export(desktop_server, new_page, tmp_path):
    page = open_app(desktop_server, new_page)
    pid = create_review(page, "Metformin in type 2 diabetes", "systematic_review")

    # import a database search
    go(page, f"#/p/{pid}/import")
    ris = tmp_path / "medline.ris"
    ris.write_text(RIS)
    page.set_input_files("#imf [name=file]", str(ris))
    page.fill("#imf [name=source_name]", "MEDLINE (Ovid)")
    page.click("#imf button.primary")
    expect_toast(page, "Imported 4 records")
    wait_loaded(page)
    assert "MEDLINE (Ovid)" in page.inner_text("#app")

    # the same trial was imported twice: merge it
    go(page, f"#/p/{pid}/duplicates")
    assert "1 near-certain" in page.inner_text("#app")
    page.click("#auto")
    expect_toast(page, "Merged 1 duplicates")

    # title/abstract screening with the keyboard
    go(page, f"#/p/{pid}/screen")
    titles = screen_all(page, lambda t: "i" if "Metformin" in t else "e")
    assert len(titles) == 3

    # full text: an exclusion needs a reason
    go(page, f"#/p/{pid}/fulltext")
    page.click("button[data-d=exclude]")
    expect_toast(page, "Choose an exclusion reason")

    # upload a PDF; it must open inside the app (same-origin frame, not blocked by the security headers)
    first = page.inner_text(".screen-card .title")
    with page.expect_response(lambda r: r.url.split("?")[0].endswith("/pdf") and r.request.method == "GET") as resp:
        page.set_input_files("#pdff [name=file]", files=[{"name": "okafor2019.pdf", "mimeType": "application/pdf",
                                                           "buffer": make_pdf()}])
        page.click("#pdff button")
    r = resp.value
    assert r.status == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers.get("x-frame-options", "SAMEORIGIN") == "SAMEORIGIN"
    assert "content-security-policy" not in r.headers
    page.wait_for_selector("iframe.pdf")
    assert "okafor2019.pdf" in page.inner_text("#app")
    assert page.inner_text(".screen-card .title") == first
    page.click("button[data-d=include]")
    page.wait_for_function("t => document.querySelector('.screen-card .title')?.textContent !== t", arg=first)
    wait_loaded(page)
    page.select_option("#reason", index=1)
    page.click("button[data-d=exclude]")
    page.wait_for_selector("text=Nothing left for you here")

    # PRISMA flow diagram reflects all of the above, and downloads as SVG and PNG
    go(page, f"#/p/{pid}/prisma")
    svg = page.inner_text(".prisma-wrap")
    for line in ["(n = 4)", "Duplicate records (n = 1)", "Records screened (n = 3)"]:
        assert line in svg, line
    with page.expect_download() as d:
        page.click("#dpng")
    assert d.value.suggested_filename == "prisma_flow.png"
    assert open(d.value.path(), "rb").read(8) == b"\x89PNG\r\n\x1a\n"
    with page.expect_download() as d:
        page.click("#dsvg")
    assert open(d.value.path(), encoding="utf-8").read().lstrip().startswith("<svg")

    # exports
    go(page, f"#/p/{pid}/export")
    with page.expect_download() as d:
        page.click("text=Excel (.xlsx)")
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(open(d.value.path(), "rb").read()))
    assert len(wb.sheetnames) >= 3
    with page.expect_download() as d:
        page.click("a.btn:has-text('RIS')")
    ris_out = open(d.value.path(), encoding="utf-8").read()
    assert first.split(":")[0][:40] in ris_out
    assert "parking" not in ris_out

    # the records table lists the three unique records
    go(page, f"#/p/{pid}/records")
    text = page.inner_text("#app")
    assert "Hospital parking charges" in text and "adolescents" in text


def test_every_screen_opens_for_every_review_type(desktop_server, new_page):
    page = open_app(desktop_server, new_page)
    types = page.evaluate("async () => Object.keys((await api('GET', '/api/methods')).review_types)")
    assert len(types) >= 8
    for t in types:
        pid = page.evaluate("""async ([t, ris]) => {
            const p = await api('POST', '/api/projects', { name: 'Every screen: ' + t, review_type: t });
            const fd = new FormData();
            fd.append('file', new File([ris], 'search.ris'));
            fd.append('source_name', 'Embase'); fd.append('source_type', 'database');
            await api('POST', `/api/projects/${p.id}/import`, fd, true);
            return p.id; }""", [t, RIS])
        go(page, f"#/p/{pid}/overview")
        tabs = page.evaluate("() => projectTabs().map(t => t[0])")
        assert {"overview", "screen", "prisma", "export"} <= set(tabs), (t, tabs)
        for tab in tabs:
            go(page, f"#/p/{pid}/{tab}")
            assert page.query_selector(f"#tabs a.active[href$='/{tab}']"), (t, tab)
            assert page.inner_text("#app").strip(), (t, tab)
    go(page, "#/account")
    assert "Delete my account" in page.inner_text("#app")


def test_leaving_a_review_while_it_loads(desktop_server, new_page):
    """Clicking away while a screen is still loading must not draw the old screen over the new one,
    or fail because the review it was loading is no longer open."""
    page = open_app(desktop_server, new_page)
    pid = page.evaluate("""async (ris) => {
        const p = await api('POST', '/api/projects', { name: 'Click away' });
        const fd = new FormData(); fd.append('file', new File([ris], 'search.ris'));
        await api('POST', `/api/projects/${p.id}/import`, fd, true);
        return p.id; }""", RIS)
    slow = lambda route: (page.wait_for_timeout(400), route.continue_())  # noqa: E731
    page.route("**/api/projects/*/**", slow)
    for tab in ("records", "rob", "settings", "export", "prisma"):
        page.evaluate("h => { location.hash = h; }", f"#/p/{pid}/{tab}")
        page.wait_for_timeout(50)
        page.evaluate("() => { location.hash = '#/account'; }")
        page.wait_for_timeout(1500)
        assert "Delete my account" in page.inner_text("#app"), tab
    page.unroute("**/api/projects/*/**")
