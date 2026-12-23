# Copyright (C) 2026 Data Quest Consults Ltd. All rights reserved.
"""Browser tests: a real DQuestReview server and a real Chromium, driven by Playwright.

Run them with:
    pip install -r tests/e2e/requirements.txt
    python -m playwright install chromium     # once
    python -m pytest tests/e2e

They are skipped when Playwright is not installed, so the ordinary test run is unchanged.

Every test fails if the page logs a JavaScript error, the browser blocks something under the
Content-Security-Policy, or a request returns an error, unless the test expects that error
(`watch.allow(...)`). On failure a screenshot is saved in test-results/.
"""
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api", reason="browser tests need: pip install -r tests/e2e/requirements.txt")
from playwright.sync_api import Error as PlaywrightError, sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "test-results"


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    """DQuestReview running in its own process with an empty data folder."""

    def __init__(self, tmp: Path, desktop: bool, extra_env=None):
        self.port = _free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.data = tmp / "data"
        self.outbox = tmp / "outbox"
        self.data.mkdir(parents=True)
        self.outbox.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("DQUEST_") and k != "ANTHROPIC_API_KEY"}
        env.update(DQUEST_DATA=str(self.data), PYTHONUNBUFFERED="1")
        if desktop:
            env["DQUEST_DESKTOP"] = "1"
        env.update(extra_env or {})
        env = {k: v.replace("{url}", self.url).replace("{outbox}", str(self.outbox)) for k, v in env.items()}
        self.log = open(tmp / "server.log", "w")
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "dquest.main:app", "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=ROOT, env=env, stdout=self.log, stderr=subprocess.STDOUT)
        deadline = time.time() + 30
        while True:
            try:
                urllib.request.urlopen(self.url + "/api/health", timeout=1)
                break
            except Exception:
                if self.proc.poll() is not None or time.time() > deadline:
                    self.stop()
                    raise RuntimeError("server did not start:\n" + (tmp / "server.log").read_text())
                time.sleep(0.2)

    def emails(self):
        """Emails the app has 'sent', oldest first, as (subject, to, body text)."""
        import email
        from email import policy
        out = []
        for f in sorted(self.outbox.glob("*.eml"), key=lambda p: p.stat().st_mtime):
            m = email.message_from_bytes(f.read_bytes(), policy=policy.default)
            body = m.get_body(preferencelist=("plain",)).get_content()
            out.append((m["Subject"], m["To"], body))
        return out

    def link_in_last_email(self, to, containing=""):
        """The first link in the newest email to `to` whose link contains `containing`. Emails are sent in the
        background, so the page can say "check your email" a moment before the message exists: wait for it."""
        deadline = time.time() + 10
        while True:
            links = [l for _, t, body in self.emails() if to in t for l in re.findall(r"https?://\S+", body)[:1]]
            links = [l for l in links if containing in l]
            if links:
                return links[-1]
            assert time.time() < deadline, f"no email to {to} with a link containing {containing!r}"
            time.sleep(0.2)

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.log.close()


@pytest.fixture(scope="module")
def desktop_server(tmp_path_factory):
    """The Windows desktop app's mode: the person at the computer is signed in automatically."""
    s = Server(tmp_path_factory.mktemp("desktop"), desktop=True)
    yield s
    s.stop()


@pytest.fixture(scope="module")
def web_server(tmp_path_factory):
    """A hosted server: sign-up with consent, email for password resets (written to a folder)."""
    s = Server(tmp_path_factory.mktemp("web"), desktop=False, extra_env={
        "DQUEST_REGISTRATION": "open",
        "DQUEST_TERMS_URL": "https://example.org/terms",
        "DQUEST_PRIVACY_URL": "https://example.org/privacy",
        "DQUEST_PUBLIC_URL": "{url}",
        "DQUEST_MAIL_OUTBOX": "{outbox}",
        "DQUEST_MAIL_FROM": "DQuestReview <no-reply@example.org>",
    })
    yield s
    s.stop()


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


class Watch:
    """Collects everything that went wrong in the browser during a test."""

    def __init__(self):
        self.problems = []
        self.allowed = []

    def allow(self, *patterns):
        """Expected failures, matched against the problem text (usually part of a URL)."""
        self.allowed += patterns

    def add(self, text):
        self.problems.append(text)

    def unexpected(self):
        return [p for p in self.problems if not any(a in p for a in self.allowed)]

    def attach(self, page):
        def on_console(m):
            t = m.text
            if m.type == "error" and t.startswith("Failed to load resource"):
                return  # reported (with its URL) by on_response
            if m.type == "error" or re.search(r"Content.Security.Policy|Refused to", t):
                self.add(f"console {m.type}: {t} ({m.location.get('url', '')})")
        page.on("console", on_console)
        page.on("pageerror", lambda e: self.add(f"page error: {e}"))
        page.on("response", lambda r: r.status >= 400 and self.add(f"HTTP {r.status} {r.request.method} {r.url}"))
        # ERR_ABORTED is how Chromium ends a link that became a download, or a PDF frame in headless mode
        page.on("requestfailed", lambda r: "ERR_ABORTED" not in (r.failure or "")
                and self.add(f"request failed: {r.url} {r.failure}"))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    rep = (yield).get_result()
    setattr(item, "rep_" + rep.when, rep)


def _new_page(request, browser, watch, **ctx):
    context = browser.new_context(accept_downloads=True, viewport={"width": 1280, "height": 900}, **ctx)
    context.set_default_timeout(10_000)
    # count the app's requests in flight, so tests can wait for a screen to finish loading
    context.add_init_script("""(() => { const f = window.fetch; window.__inflight = 0;
      window.fetch = (...a) => { window.__inflight++; return f(...a).finally(() => setTimeout(() => window.__inflight--, 0)); }; })()""")
    page = context.new_page()
    watch.attach(page)
    request.node._pages = getattr(request.node, "_pages", []) + [page]
    return page


@pytest.fixture()
def watch(request):
    w = Watch()
    yield w
    failed = getattr(request.node, "rep_call", None) is not None and request.node.rep_call.failed
    pages = getattr(request.node, "_pages", [])
    if failed:
        if w.problems:
            print("Problems in the browser before the failure:\n  " + "\n  ".join(w.problems))
        RESULTS.mkdir(exist_ok=True)
        for i, pg in enumerate(pages):
            try:
                pg.screenshot(path=str(RESULTS / f"{request.node.name}-{i}.png"), full_page=True)
            except PlaywrightError:
                pass
    for pg in pages:
        pg.context.close()
    if not failed:
        bad = w.unexpected()
        assert not bad, "problems in the browser:\n  " + "\n  ".join(bad)


@pytest.fixture()
def new_page(request, browser, watch):
    """Open a fresh browser window (separate sign-in) as often as the test needs."""
    return lambda **ctx: _new_page(request, browser, watch, **ctx)


# ---------------------------------------------------------------- helpers used by the tests

def wait_loaded(page):
    """Wait until the current screen has finished drawing."""
    page.wait_for_function("() => { const a = document.querySelector('#app');"
                           " return a && a.textContent.trim() && !/^(Loading…|Scanning for duplicates…)$/.test(a.textContent.trim())"
                           " && window.__inflight === 0; }")


def go(page, hash_):
    """Open a screen by its address; opening the current screen again redraws it."""
    page.evaluate("h => { if (location.hash === h) route(); else location.hash = h; }", hash_)
    wait_loaded(page)


def expect_toast(page, text):
    """Wait for the pop-up message to say `text` (it can still show the previous message for a moment)."""
    try:
        page.wait_for_function("t => { const e = document.querySelector('#toast');"
                               " return e.classList.contains('show') && e.textContent.includes(t); }", arg=text)
    except PlaywrightError:
        raise AssertionError(f"expected the message {text!r}, the page shows {page.inner_text('#toast')!r}")


def make_pdf(text="Metformin and glycaemic control"):
    """A small, valid one-page PDF with real text."""
    stream = f"BT /F1 14 Tf 40 150 Td ({text}) Tj ET".encode()
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 400 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n" % len(stream) + stream + b"\nendstream",
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)
