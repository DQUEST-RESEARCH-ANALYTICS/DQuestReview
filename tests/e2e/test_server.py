# Copyright (C) 2026 Data Quest Consults Ltd. All rights reserved.
"""A hosted server: accounts, email, teams and browser security, the way users meet them."""
import re

from conftest import expect_toast, go, wait_loaded

RIS = """TY  - JOUR
AU  - Adeyemi, T
TI  - Community health workers and blood pressure control in Nigeria
PY  - 2020
DO  - 10.5555/chw.01
ER  -

TY  - JOUR
AU  - Banda, M
TI  - School meals and attendance in Malawi
PY  - 2017
DO  - 10.5555/meals.02
ER  -
"""


def open_site(server, new_page, watch):
    watch.allow("/api/local-session")      # only the desktop app signs people in automatically
    page = new_page()
    page.goto(server.url)
    wait_loaded(page)
    page.wait_for_selector("#f")
    return page


def sign_up(page, username, password="secret123", email=""):
    page.click("#sw")
    page.fill("[name=username]", username)
    page.fill("[name=password]", password)
    page.fill("[name=display_name]", username.title())
    if email:
        page.fill("[name=email]", email)
    page.check("[name=agree]")
    page.click("#go")
    page.wait_for_selector("#np")
    wait_loaded(page)


def sign_in(page, username, password):
    page.fill("[name=username]", username)
    page.fill("[name=password]", password)
    page.click("#go")


def sign_out(page):
    page.click("#lo")
    page.wait_for_selector("#f")
    wait_loaded(page)


def test_sign_up_needs_consent_and_confirms_the_email(web_server, new_page, watch):
    page = open_site(web_server, new_page, watch)
    page.click("#sw")
    assert page.inner_text("#ah") == "Create your DQuestReview account"
    assert page.get_attribute("a[href='https://example.org/privacy']", "target") == "_blank"
    page.fill("[name=username]", "ada")
    page.fill("[name=password]", "secret123")
    page.fill("[name=display_name]", "Ada Obi")
    page.fill("[name=email]", "ada@example.org")
    page.click("#go")
    expect_toast(page, "Please agree to the terms of use and privacy policy")
    page.check("[name=agree]")
    page.click("#go")
    page.wait_for_selector("#np")
    expect_toast(page, "Check your email to confirm your address")

    # the confirmation link works, and its token does not stay in the address bar
    link = web_server.link_in_last_email("ada@example.org", "#/verify/")
    page.goto(link)
    page.wait_for_selector("text=Email address confirmed")
    assert page.url.endswith("#/verify")
    assert "ada@example.org" in page.inner_text("#app")
    go(page, "#/account")
    assert "ada@example.org" in page.inner_text("#app")

    # wrong password, then the right one
    go(page, "#/")
    sign_out(page)
    watch.allow("HTTP 401 POST " + web_server.url + "/api/login")
    sign_in(page, "ada", "not-the-password")
    expect_toast(page, "Wrong username or password")
    sign_in(page, "ada", "secret123")
    page.wait_for_selector("#np")


def test_forgotten_password_is_reset_by_email(web_server, new_page, watch):
    page = open_site(web_server, new_page, watch)
    sign_up(page, "bola", email="bola@example.org")
    page.goto(web_server.link_in_last_email("bola@example.org", "#/verify/"))
    page.wait_for_selector("text=Email address confirmed")
    go(page, "#/")
    sign_out(page)

    page.click("text=Forgot your password?")
    page.fill("#ff [name=login]", "bola@example.org")
    page.click("#ff button")
    page.wait_for_selector("text=Check your email")
    link = web_server.link_in_last_email("bola@example.org", "#/reset/")
    assert "#/reset/" in link

    page.goto(link)
    page.wait_for_selector("#rf")
    assert page.url.endswith("#/reset")            # token removed from the address bar...
    page.reload()
    page.wait_for_selector("#rf")                  # ...but a reload still shows the form
    assert "bola" in page.inner_text("#app")
    page.fill("#rf [name=password]", "brand-new-pw")
    page.fill("#rf [name=again]", "different")
    page.click("#rf button")
    expect_toast(page, "The two passwords do not match")
    page.fill("#rf [name=again]", "brand-new-pw")
    page.click("#rf button")
    page.wait_for_selector("text=Your password has been changed")
    assert any("password" in subj.lower() for subj, to, _ in web_server.emails()[-1:])

    # the link works once only; the old password no longer works
    watch.allow("/api/password/reset/check", "HTTP 401 POST " + web_server.url + "/api/login")
    page.goto(link)
    page.wait_for_selector("text=This link cannot be used")
    go(page, "#/login")
    sign_in(page, "bola", "secret123")
    expect_toast(page, "Wrong username or password")
    sign_in(page, "bola", "brand-new-pw")
    page.wait_for_selector("#np")


def test_two_reviewers_disagree_and_the_owner_resolves_it(web_server, new_page, watch):
    owner = open_site(web_server, new_page, watch)
    sign_up(owner, "chidi")
    helper = open_site(web_server, new_page, watch)
    sign_up(helper, "dayo")

    owner.fill("#np [name=name]", "Community health workers")
    owner.select_option("#rtype", "systematic_review")
    owner.click("#np button.primary")
    owner.wait_for_url(re.compile(r"#/p/\d+/protocol"))
    pid = int(re.search(r"#/p/(\d+)/", owner.url).group(1))
    owner.evaluate("""async ([pid, ris]) => { const fd = new FormData();
        fd.append('file', new File([ris], 'search.ris')); fd.append('source_name', 'PubMed');
        await api('POST', `/api/projects/${pid}/import`, fd, true); }""", [pid, RIS])

    # add the teammate
    go(owner, f"#/p/{pid}/settings")
    owner.fill("#mf [name=username]", "dayo")
    owner.click("#mf button")
    owner.wait_for_selector("text=@dayo")

    # both screen; they disagree about the school meals study
    def screen(page, decide):
        go(page, f"#/p/{pid}/screen")
        while page.query_selector(".screen-card .title"):
            t = page.inner_text(".screen-card .title")
            page.click(f"button[data-d={decide(t)}]")
            page.wait_for_function("t => document.querySelector('.screen-card .title')?.textContent !== t", arg=t)
            wait_loaded(page)
    helper.reload()
    wait_loaded(helper)
    assert "Community health workers" in helper.inner_text("#app")
    screen(owner, lambda t: "include")
    screen(helper, lambda t: "include" if "health workers" in t else "exclude")

    go(owner, f"#/p/{pid}/conflicts")
    boxes = owner.query_selector_all("#app [data-id]")
    assert len(boxes) == 1 and "School meals" in boxes[0].inner_text()
    boxes[0].query_selector("button[data-res=exclude]").click()
    expect_toast(owner, "Resolved")
    go(owner, f"#/p/{pid}/conflicts")
    assert "No conflicts at this stage" in owner.inner_text("#app")

    # the teammate cannot resolve conflicts or delete the review
    go(helper, f"#/p/{pid}/settings")
    assert not helper.query_selector("#delp")


def test_people_can_delete_their_own_account(web_server, new_page, watch):
    page = open_site(web_server, new_page, watch)
    sign_up(page, "emeka")
    page.fill("#np [name=name]", "My scoping review")
    page.select_option("#rtype", "scoping_review")
    page.click("#np button.primary")
    page.wait_for_url(re.compile(r"#/p/\d+/protocol"))
    go(page, "#/account")
    assert "My scoping review" in page.inner_text("#app")
    page.on("dialog", lambda d: d.accept())
    page.fill("#delme [name=password]", "secret123")
    page.fill("#delme [name=confirm]", "emeka")
    page.click("#delme button")
    page.wait_for_selector("#f")
    watch.allow("HTTP 401 POST " + web_server.url + "/api/login")
    sign_in(page, "emeka", "secret123")
    expect_toast(page, "Wrong username or password")


def test_the_security_policy_blocks_injected_scripts(web_server, new_page, watch):
    page = new_page()
    watch.allow("/api/local-session", "violates the following Content Security Policy directive")
    resp = page.goto(web_server.url)
    assert "script-src 'self'" in resp.headers["content-security-policy"]
    wait_loaded(page)
    # what an attacker would try if they got HTML into the page: an inline script and an inline handler
    page.evaluate("""() => { const s = document.createElement('script'); s.textContent = 'window.__pwned = 1';
        document.body.append(s);
        const i = document.createElement('img'); i.setAttribute('onerror', 'window.__pwned = 2'); i.src = 'data:,x';
        document.body.append(i); }""")
    page.wait_for_timeout(300)
    assert page.evaluate("() => window.__pwned") is None
    blocked = [p for p in watch.problems if "Content Security Policy" in p]
    assert any("inline script" in p for p in blocked) and any("inline event handler" in p for p in blocked), blocked
