"""Functional checks through the real generator and an offline browser."""

import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--artifacts", type=Path, help="Optional directory for synthetic screenshots and story")
args = parser.parse_args()

with tempfile.TemporaryDirectory() as temporary:
    directory = args.artifacts or Path(temporary)
    directory.mkdir(parents=True, exist_ok=True)
    story = directory / "demo.html"
    subprocess.run([sys.executable, str(ROOT / "skills/copilot-wrapped/scripts/wrapped.py"),
                    "--demo", "--year", "2026", "--no-open", "--force", "--output", str(story)], check=True)
    with sync_playwright() as playwright:
        edge = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"
        browser = playwright.chromium.launch(executable_path=str(edge) if edge.exists() else None)
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        page = context.new_page()
        errors, network = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
        page.on("request", lambda request: network.append(request.url) if request.url.startswith(("http:", "https:")) else None)
        page.goto(story.resolve().as_uri())
        page.get_by_role("heading", name="You built. Let's rewind.").wait_for()
        assert page.locator(".slide:visible").count() == 1
        assert page.locator(".slide").count() == 11
        assert page.get_by_role("button", name="Your project rotation", exact=True).count() == 0
        if args.artifacts:
            page.screenshot(path=str(directory / "preview.png"), full_page=True)
        page.get_by_role("button", name="Unwrap my year").click()
        assert page.locator("#page-number").inner_text() == "02 / 11"
        page.keyboard.press("ArrowRight")
        assert page.locator("#calendar .day").count() == 365
        page.get_by_role("button", name="Your model lineup", exact=True).click()
        assert page.locator("#top-model").inner_text() != "Not recorded"
        page.get_by_role("button", name="The context behind the code", exact=True).click()
        assert page.locator("#token-total").inner_text() != "Unknown"
        assert "cache" not in page.locator("main").inner_text().lower()
        page.keyboard.press("End")
        assert page.locator("#page-number").inner_text() == "11 / 11"
        assert page.get_by_role("button", name="Next chapter").is_disabled()
        page.get_by_role("button", name="Lilac card").click()
        assert page.get_by_role("button", name="Lilac card").get_attribute("aria-pressed") == "true"
        with page.expect_download() as downloaded:
            page.get_by_role("button", name="Save share card").click()
        image = directory / "share-card.png"
        downloaded.value.save_as(image)
        content = image.read_bytes()
        assert content[:8] == b"\x89PNG\r\n\x1a\n"
        assert struct.unpack(">II", content[16:24]) == (1080, 1350)
        page.get_by_role("button", name="Copy caption").click()
        assert page.locator("#share-status").inner_text()
        page.keyboard.press("Home")
        assert page.get_by_role("button", name="Previous chapter").is_disabled()
        page.set_viewport_size({"width": 375, "height": 900})
        touch = context.new_cdp_session(page)
        touch.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": 300, "y": 350}]})
        touch.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": 100, "y": 350}]})
        touch.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        assert page.locator("#page-number").inner_text() == "02 / 11"
        for width in (375, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            for index in range(11):
                page.locator("#progress button").nth(index).click()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, index)
                assert page.locator(".slide:visible").count() == 1
        page.emulate_media(reduced_motion="reduce")
        assert page.locator(".slide:visible").evaluate("element => getComputedStyle(element).animationName") == "none"
        assert not errors, errors
        assert not network, network
        payload = json.loads(page.locator("#wrapped-data").text_content())
        assert payload["demo"] and "content" not in payload and "cwd" not in payload
        assert "projects" not in payload and "project_count" not in payload
        assert "project_names" not in payload["coverage"]
        empty_home = Path(temporary) / "empty-home"
        (empty_home / "session-state").mkdir(parents=True)
        empty_story = Path(temporary) / "empty.html"
        subprocess.run([sys.executable, str(ROOT / "skills/copilot-wrapped/scripts/wrapped.py"),
                        "--home", str(empty_home), "--year", "2026", "--no-open",
                        "--output", str(empty_story)], check=True)
        page.goto(empty_story.as_uri())
        page.get_by_role("button", name="The context behind the code", exact=True).click()
        assert page.locator("#token-total").inner_text() == "Unknown"
        page.keyboard.press("End")
        with page.expect_download():
            page.get_by_role("button", name="Save share card").click()
        assert not errors, errors
        assert not network, network
        browser.close()
    print("PASS: 11 chapters; no project chapter or data; desktop/tablet/mobile; keyboard; reduced motion; demo/empty PNG export; unknown metrics; no page errors or network requests.")
