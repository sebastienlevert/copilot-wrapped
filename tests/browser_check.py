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


def check_fixed_frame(page, width, height):
    page.set_viewport_size({"width": width, "height": height})
    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    baseline = None
    for index in range(page.locator("#progress button").count()):
        page.locator("#progress button").nth(index).click()
        frame = page.evaluate("""() => {
            const stage = document.querySelector("main").getBoundingClientRect();
            const layout = document.querySelector(".slide:not([hidden]) .layout");
            return {
                height: document.documentElement.scrollHeight,
                width: document.documentElement.scrollWidth,
                bodyHeight: document.body.scrollHeight,
                bodyWidth: document.body.scrollWidth,
                stage: stage.toJSON(),
                navTop: document.querySelector(".nav").getBoundingClientRect().top,
                footerBottom: document.querySelector(".footer").getBoundingClientRect().bottom,
                content: [layout, ...layout.querySelectorAll("h1,h2,p,.panel,canvas,.actions,.swatches")]
                    .map(element => element.getBoundingClientRect().toJSON())
            };
        }""")
        label = (width, height, index)
        assert frame["height"] <= height + 1 and frame["bodyHeight"] <= height + 1, label
        assert frame["width"] <= width + 1 and frame["bodyWidth"] <= width + 1, label
        assert frame["footerBottom"] <= height + 1, label
        stage = frame["stage"]
        for content in frame["content"]:
            assert content["top"] >= stage["top"] - 1 and content["bottom"] <= stage["bottom"] + 1, (label, content, stage)
            assert content["left"] >= stage["left"] - 1 and content["right"] <= stage["right"] + 1, (label, content, stage)
        if baseline:
            assert abs(frame["navTop"] - baseline["navTop"]) <= 1, label
            assert abs(stage["height"] - baseline["stage"]["height"]) <= 1, label
        else:
            baseline = frame
        assert page.locator(".slide:visible").count() == 1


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
        assert page.locator(".slide").count() == 10
        assert page.get_by_role("button", name="Your project rotation", exact=True).count() == 0
        assert page.get_by_role("button", name="The receipts and the limits", exact=True).count() == 0
        labels = page.locator(".slide .eyebrow").all_text_contents()[1:]
        assert [label.split(" /", 1)[0] for label in labels] == [f"{n:02}" for n in range(1, 10)]
        assert page.locator(".nav-hint").text_content() == "Arrow keys to explore"
        footer = page.locator(".footer")
        assert footer.get_by_role("link", name="Make your own Copilot Wrapped").get_attribute("href") == "https://github.com/sebastienlevert/copilot-wrapped"
        assert "BUILT LOCALLY" not in footer.inner_text() and "Not affiliated" not in footer.inner_text()
        if args.artifacts:
            page.screenshot(path=str(directory / "preview.png"), full_page=True, animations="disabled")
        page.get_by_role("button", name="Unwrap my year").click()
        assert page.locator("#page-number").inner_text() == "02 / 10"
        page.keyboard.press("ArrowRight")
        assert page.locator("#calendar .day").count() == 365
        page.get_by_role("button", name="Your model lineup", exact=True).click()
        assert page.locator("#top-model").inner_text() != "Not recorded"
        page.get_by_role("button", name="The context behind the code", exact=True).click()
        assert page.locator("#token-total").inner_text() != "Unknown"
        assert "cache" not in page.locator("main").inner_text().lower()
        page.get_by_role("button", name="Your coding personality", exact=True).click()
        page.get_by_role("button", name="Next chapter").click()
        assert page.locator("#page-number").inner_text() == "10 / 10"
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
        assert page.locator("#page-number").inner_text() == "02 / 10"
        page.emulate_media(reduced_motion="reduce")
        for width, height in ((1920, 950), (1440, 1000), (1366, 768), (768, 900),
                              (375, 667), (375, 900), (844, 390)):
            check_fixed_frame(page, width, height)
        assert page.locator(".slide:visible").evaluate("element => getComputedStyle(element).animationName") == "none"
        page.set_viewport_size({"width": 375, "height": 667})
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        with page.expect_download():
            page.get_by_role("button", name="Save share card").click()
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        assert page.locator(".slide:visible .layout").evaluate(
            "element => element.getBoundingClientRect().bottom <= document.querySelector('main').getBoundingClientRect().bottom + 1")
        page.emulate_media(media="print", reduced_motion="reduce")
        printed = page.locator(".slide").evaluate_all("slides => slides.map(slide => slide.getBoundingClientRect().top)")
        assert all(second > first for first, second in zip(printed, printed[1:]))
        page.emulate_media(media="screen", reduced_motion="reduce")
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
        assert "receipts" not in page.locator("#demo-notice").inner_text().lower()
        page.get_by_role("button", name="The context behind the code", exact=True).click()
        assert page.locator("#token-total").inner_text() == "Unknown"
        page.keyboard.press("End")
        with page.expect_download():
            page.get_by_role("button", name="Save share card").click()
        assert not errors, errors
        assert not network, network
        browser.close()
    print("PASS: 10 fixed-height chapters at 7 viewports; content fits without scrolling; repo footer; keyboard/swipe; print; reduced motion; demo/empty PNG export; no browser errors or network requests.")
