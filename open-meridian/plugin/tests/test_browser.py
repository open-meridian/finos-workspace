"""Workspace's own UI in a browser, on the wrapper with the stand-in
sidecar (tests/dev.py): at 375, 582 and 1280 wide, no horizontal scroll;
the starter dashboard shows EUR/USD; each screen its sidebar leads to (Apps,
Widgets) fits too, and neither draws a connection's address or control;
every request the page makes is to its own origin; and with the entitlement
withdrawn the rates show the refusal.

Needs the front end built into web/ (open-meridian/ci/frontend.sh) and
Playwright's Chromium; skipped without them, except where BROWSER_REQUIRED=1
(the fork's CI), where either missing fails the run instead. Screenshots go
to $BROWSER_SHOTS when it is set.
"""

from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).parent
WEB = HERE.parent / "web"
WIDTHS = (375, 582, 1280)
#: The width this workspace is stated to work at, at the least (its docs).
MINIMUM = 375

#: Workspace's own screens its sidebar leads to, besides a dashboard. Its
#: build has no Connections page: data enters through data plugins alone.
SCREENS = ("/app", "/app/widgets")

if os.environ.get("BROWSER_REQUIRED") == "1":
    import playwright.sync_api as playwright

    if not (WEB / "index.html").is_file():
        raise RuntimeError("the front end is not built into web/, and BROWSER_REQUIRED=1")
else:
    playwright = pytest.importorskip("playwright.sync_api")
    pytestmark = pytest.mark.skipif(not (WEB / "index.html").is_file(), reason="the front end is not built")


def free_port() -> int:
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        return held.getsockname()[1]


def serve(entitled: bool):
    port = free_port()
    env = dict(os.environ, WORKSPACE_WEB=str(WEB), WORKSPACE_ENTITLED="1" if entitled else "0")
    process = subprocess.Popen([sys.executable, str(HERE / "dev.py"), str(port)], env=env)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            return process, base
        except OSError:
            time.sleep(0.1)
    process.kill()
    raise RuntimeError("the wrapper did not start")


def app_card(where, name: str):
    """The name on the Apps page's card of the app `name`. Each card is
    tagged with its connection's name first, which is the app's own name
    here, and the tag does not open the app."""
    names = where.locator("div[role=button] div.font-bold")
    return names.filter(has_text=re.compile("^" + re.escape(name) + "$")).first


def open_dashboard(page, base: str, name: str = "European Central Bank") -> None:
    page.goto(base + "/")
    page.wait_for_url("**/app", timeout=30_000)
    app_card(page, name).click(timeout=30_000)
    page.wait_for_selector("iframe", timeout=30_000)


def frame_text(page, title: str) -> str:
    """The text of the widget titled so: its view is a frame of its own."""
    for _ in range(60):
        for frame in page.frames:
            try:
                text = frame.inner_text("body", timeout=500)
            except Exception:
                continue
            if title in text:
                return text
        page.wait_for_timeout(500)
    return ""


def test_the_starter_dashboard_at_each_width_reaches_only_its_own_origin() -> None:
    process, base = serve(entitled=True)
    shots = os.environ.get("BROWSER_SHOTS")
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            for width in WIDTHS:
                page = browser.new_page(viewport={"width": width, "height": 900})
                asked: list[str] = []
                page.on("request", lambda r: asked.append(r.url))
                open_dashboard(page, base)
                assert frame_text(page, "From ecb:ecb_fx"), f"no ECB widget at {width}"
                page.wait_for_timeout(1000)
                scroll = page.evaluate("document.documentElement.scrollWidth")
                assert scroll <= width, f"{scroll}px wide at {width}"
                if shots:
                    Path(shots).mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=f"{shots}/dashboard-{width}.png")
                elsewhere = sorted({u for u in asked if not u.startswith(base) and not u.startswith(("data:", "blob:", "about:"))})
                assert elsewhere == [], elsewhere
                page.close()
            browser.close()
    finally:
        process.kill()


def test_each_of_its_own_screens_at_each_width_fits_and_reaches_only_its_own_origin() -> None:
    process, base = serve(entitled=True)
    shots = os.environ.get("BROWSER_SHOTS")
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            for width in WIDTHS:
                for screen in SCREENS:
                    page = browser.new_page(viewport={"width": width, "height": 900})
                    asked: list[str] = []
                    page.on("request", lambda r: asked.append(r.url))
                    page.goto(base + screen)
                    page.wait_for_load_state("load", timeout=30_000)
                    page.wait_for_timeout(2000)
                    assert "/login" not in page.url, f"{screen} at {width} sent to {page.url}"
                    scroll = page.evaluate("document.documentElement.scrollWidth")
                    assert scroll <= width, f"{screen}: {scroll}px wide at {width}"
                    if shots:
                        Path(shots).mkdir(parents=True, exist_ok=True)
                        name = screen.strip("/").replace("/", "-")
                        page.screenshot(path=f"{shots}/{name}-{width}.png")
                    elsewhere = sorted({u for u in asked if not u.startswith(base) and not u.startswith(("data:", "blob:", "about:"))})
                    assert elsewhere == [], (screen, width, elsewhere)
                    page.close()
            browser.close()
    finally:
        process.kill()


def test_the_widgets_library_draws_no_connection_address_and_no_connection_control() -> None:
    process, base = serve(entitled=True)
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.goto(base + "/app/widgets")
            page.wait_for_load_state("load", timeout=30_000)
            # The library lists each source the plugin holds.
            page.get_by_text("European Central Bank").first.wait_for(timeout=30_000)
            text = page.inner_text("body")
            assert ".invalid" not in text
            assert "Add Data" not in text
            assert "Backend Widgets" not in text
            assert page.get_by_role("button", name="Add Data").count() == 0
            page.goto(base + "/app/connections")
            page.wait_for_load_state("load", timeout=30_000)
            page.wait_for_timeout(1000)
            assert "Add Data" not in page.inner_text("body")
            browser.close()
    finally:
        process.kill()


def test_the_apps_page_draws_no_connection_address_control_or_backend_filter() -> None:
    process, base = serve(entitled=True)
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.goto(base + "/app")
            page.wait_for_load_state("load", timeout=30_000)
            # The page lists each source's app; the source apps filter by source.
            app_card(page, "European Central Bank").wait_for(timeout=30_000)
            text = page.inner_text("body")
            assert ".invalid" not in text
            assert "Add Data" not in text
            assert "backend" not in text.lower()
            # A source's app offers no control that removes its connection.
            card = app_card(page, "European Central Bank").locator("xpath=ancestor::div[@role='button'][1]")
            assert card.locator("[aria-haspopup=menu]").count() == 0
            browser.close()
    finally:
        process.kill()


def test_with_the_entitlement_withdrawn_the_rates_show_the_refusal() -> None:
    process, base = serve(entitled=False)
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            # The ECB's app goes with its entitlement; the Open Meridian
            # app's rates, which read it, say why they cannot.
            open_dashboard(page, base, "Open Meridian")
            text = frame_text(page, "Refused")
            assert "not entitled to ecb:ecb_fx" in text
            browser.close()
    finally:
        process.kill()
