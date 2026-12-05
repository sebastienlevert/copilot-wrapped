"""Verify the real static SPA over HTTP, using synthetic data and volatile state."""

import argparse
import base64
from datetime import date, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import zlib
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--artifacts", type=Path)
args = parser.parse_args()
requests = []
temporary = tempfile.TemporaryDirectory()
local_story = Path(temporary.name) / "local.html"
subprocess.run([sys.executable, str(ROOT / "skills/copilot-wrapped/scripts/wrapped.py"),
                "--demo", "--year", "2026", "--no-open", "--shareable", "--output", str(local_story)], check=True)


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        requests.append(self.path)
        super().do_GET()

    def log_message(self, *args):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(ROOT / "docs")))
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
base = "http://127.0.0.1:%s/" % server.server_address[1]
try:
    with sync_playwright() as pw:
        edge = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"
        browser = pw.chromium.launch(executable_path=str(edge) if edge.exists() else None)
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        context.add_init_script("""
            window.storageWrites = [];
            Storage.prototype.setItem = function(){ window.storageWrites.push("storage"); throw new Error("No storage allowed"); };
            const cookie = Object.getOwnPropertyDescriptor(Document.prototype, "cookie");
            Object.defineProperty(Document.prototype, "cookie", {get:cookie.get,set(){window.storageWrites.push("cookie");throw new Error("No cookies allowed");}});
            if(window.indexedDB)indexedDB.open = function(){window.storageWrites.push("indexedDB");throw new Error("No database allowed");};
        """)
        page = context.new_page()
        errors, network = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
        page.on("request", lambda request: network.append(request.url))
        response = page.goto(base)
        assert response.status == 200
        page.locator("#landing").wait_for(state="visible")
        assert page.locator(".shell").is_hidden()
        assert page.locator("#demo-handle").input_value() == ""
        page.locator("#demo-handle").fill("memory-only")
        page.reload()
        page.locator("#landing").wait_for(state="visible")
        assert page.locator("#demo-handle").input_value() == ""
        for width in (375, 768):
            page.set_viewport_size({"width": width, "height": 900})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        page.set_viewport_size({"width": 1440, "height": 1000})
        if args.artifacts:
            args.artifacts.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(args.artifacts / "site-preview.png"), full_page=True, animations="disabled")
        page.locator("#demo-handle").fill("<script>bad</script>")
        page.get_by_role("button", name="Try my demo").click()
        assert page.locator("#demo-error").inner_text()
        page.locator("#demo-handle").fill("@demo-builder")
        page.get_by_role("button", name="Try my demo").click()
        page.locator(".shell").wait_for(state="visible")
        assert page.locator("#report-owner").inner_text() == "@demo-builder"
        assert page.locator("#period-badge").inner_text() == "DEMO / 2026"
        assert page.locator(".slide").count() == 9
        page.keyboard.press("End")
        page.get_by_role("button", name="Share link", exact=True).click()
        page.locator("#share-dialog").wait_for(state="visible")
        assert page.locator("#share-token-option").is_hidden()
        assert not page.locator("#share-calendar").is_checked()
        page.locator("#share-handle").fill("@reader-one")
        page.get_by_role("button", name="Copy share link", exact=True).click()
        page.locator("#share-url").wait_for(state="visible")
        shared_url = page.locator("#share-url").input_value()
        assert shared_url.startswith("https://sebastienlevert.github.io/copilot-wrapped/#v=1&data=")
        assert len(shared_url) < 2100 and urlsplit(shared_url).query == ""
        summary = page.evaluate("async url => WrappedShare.decode(new URL(url).hash)", shared_url)
        assert summary["handle"] == "reader-one" and "tokens" not in summary
        assert not ({"calendar", "days", "coverage", "paths", "session_id"} & set(summary))
        assert page.evaluate("window.storageWrites") == []
        page.goto(base + "#" + urlsplit(shared_url).fragment)
        page.locator("#report-owner").wait_for(state="visible")
        assert page.locator("#report-owner").inner_text() == "@reader-one"
        assert page.locator("#report-owner").get_attribute("href") == "https://github.com/reader-one"
        assert page.locator(".slide").count() == 9
        page.get_by_role("button", name="Your year, one day at a time", exact=True).click()
        assert "constellation" in page.locator("#calendar-title").inner_text().lower()
        assert len(summary["hours"]) == 24
        page.reload()
        page.locator("#report-owner").wait_for(state="visible")
        assert page.locator("#report-owner").inner_text() == "@reader-one"
        page.keyboard.press("End")
        page.get_by_role("button", name="Share link", exact=True).click()
        assert page.locator("#share-calendar-option").is_hidden()
        page.get_by_role("button", name="Close sharing dialog").click()

        # Calendar dates and bands require their own explicit sharing choice.
        fixture = json.loads((ROOT / "docs/demo.html").read_text(encoding="utf-8").split(
            '<script id="wrapped-data" type="application/json">')[1].split("</script>")[0])
        page.goto(base + "#demo")
        page.keyboard.press("End")
        page.get_by_role("button", name="Share link", exact=True).click()
        assert page.locator("#share-calendar-option").is_visible()
        assert not page.locator("#share-calendar").is_checked()
        page.locator("#share-handle").fill("calendar-owner")
        page.locator("#share-calendar").check()
        page.get_by_role("button", name="Copy share link", exact=True).click()
        page.locator("#share-url").wait_for(state="visible")
        calendar_url = page.locator("#share-url").input_value()
        banded = page.evaluate("async url => WrappedShare.decode(new URL(url).hash)", calendar_url)
        assert "tokens" not in banded and set(banded["calendar"]) == {"start", "levels"}
        expected = []
        peak = max(fixture["days"].values())
        for offset in range(365):
            count = fixture["days"].get((date(2026, 1, 1) + timedelta(days=offset)).isoformat(), 0)
            expected.append(str(math.ceil(4 * math.sqrt(count / peak))) if count else "0")
        assert banded["calendar"] == {"start": "2026-01-01", "levels": "".join(expected)}
        page.goto(base + "#" + urlsplit(calendar_url).fragment)
        page.wait_for_function("() => currentStory?.data.shared_summary && currentStory.data.calendar && currentStory.data.handle === 'calendar-owner'")
        page.get_by_role("button", name="Your year, one day at a time", exact=True).click()
        assert page.locator("#calendar-title").text_content() == "Your prompt intensity calendar"
        assert page.locator("#calendar .day").count() == 365
        assert page.locator("#calendar .day").evaluate_all("dots => dots.map(dot => dot.dataset.intensity).join('')") == banded["calendar"]["levels"]
        assert page.locator("#calendar .day").last.get_attribute("title") == "2026-12-31: No recorded prompts"
        assert page.locator("#calendar-legend").is_visible()
        assert "Exact daily counts stay local" in page.locator("#calendar-note").inner_text()
        assert page.evaluate("currentStory.data.days") == {}
        assert "prompts." not in page.locator("#busiest-day").inner_text()
        if args.artifacts:
            page.screenshot(path=str(args.artifacts / "shared-preview.png"), full_page=True, animations="disabled")
        page.keyboard.press("End")
        page.get_by_role("button", name="Share link", exact=True).click()
        assert not page.locator("#share-calendar").is_checked()
        page.locator("#share-calendar").check()
        page.get_by_role("button", name="Copy share link", exact=True).click()
        page.locator("#share-url").wait_for(state="visible")
        reshared = page.evaluate("async url => WrappedShare.decode(new URL(url).hash)", page.locator("#share-url").input_value())
        assert reshared["calendar"] == banded["calendar"]
        page.get_by_role("button", name="Close sharing dialog").click()
        page.reload()
        page.get_by_role("button", name="Your year, one day at a time", exact=True).click()
        assert page.locator("#calendar .day").count() == 365

        # Leap years, a bounded all-time window, and an empty year stay truthful.
        for year in ("2024", "All time", "2025"):
            sample = dict(fixture)
            start = date(2025, 3, 1) if year == "All time" else date(int(year), 1, 1)
            length = 365 if year == "2025" else 366
            days = {(start + timedelta(days=i)).isoformat(): (0, 1, 9, 36, 100)[(i + 1) % 5]
                    for i in range(length)} if year != "2025" else {}
            if year == "All time":
                days["2024-02-29"] = 10000
            prompts = sum(days.values())
            sample.update(period=year, days=days, prompts=prompts, active_days=sum(n > 0 for n in days.values()),
                          streak=0, hours=[prompts] + [0] * 23,
                          coverage={"last_prompt": max(k for k, n in days.items() if n) if prompts else None})
            fragment = page.evaluate("""async stats => WrappedShare.encode(WrappedShare.fromStats(stats,"a".repeat(39),false,true))""", sample)
            assert len(fragment) < 2100
            decoded = page.evaluate("fragment => WrappedShare.decode(fragment)", fragment)
            assert decoded["calendar"]["start"] == start.isoformat()
            assert len(decoded["calendar"]["levels"]) == length
            assert set(decoded["calendar"]["levels"]) == ({"0"} if not prompts else set("01234"))
            page.goto(base + "#" + fragment)
            page.wait_for_function("year => currentStory?.data.shared_summary && currentStory.data.period === year", arg=year)
            page.get_by_role("button", name="Your year, one day at a time", exact=True).click()
            assert page.locator("#calendar .day").count() == length
            assert page.locator("#calendar .day").evaluate_all("dots => new Set(dots.map(dot => getComputedStyle(dot).backgroundColor)).size") == len(set(decoded["calendar"]["levels"]))
            if year == "2024":
                assert page.locator('#calendar .day[title^="2024-02-29:"]').count() == 1
            if year == "All time":
                assert "Last 366" in page.locator("#calendar-note").inner_text()
                assert page.locator('#calendar .day[title^="2024-02-29:"]').count() == 0
            for width, height in ((1366, 768), (375, 667)):
                page.set_viewport_size({"width": width, "height": height})
                page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
                assert page.evaluate("document.documentElement.scrollHeight <= innerHeight + 1 && document.documentElement.scrollWidth <= innerWidth + 1")
                assert page.locator(".slide:not([hidden]) .layout").evaluate("""layout => {
                    const content=layout.getBoundingClientRect(),stage=document.querySelector("main").getBoundingClientRect();
                    return content.top>=stage.top-1 && content.bottom<=stage.bottom+1 && content.left>=stage.left-1 && content.right<=stage.right+1;
                }""")
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.get_by_role("link", name="copilot-wrapped", exact=True).click()
        page.locator("#landing").wait_for(state="visible")
        page.locator("#demo-handle").fill("second-user")
        page.get_by_role("button", name="Try my demo").click()
        page.locator("#report-owner").wait_for(state="visible")
        page.keyboard.press("ArrowRight")
        assert page.locator("#page-number").inner_text() == "02 / 9"

        # A local token-inclusive fixture must require a separate sharing choice.
        fixture = json.loads((ROOT / "docs/demo.html").read_text(encoding="utf-8").split(
            '<script id="wrapped-data" type="application/json">')[1].split("</script>")[0])
        fixture["include_tokens"] = True
        fixture["tokens"] = {"input": 1234567, "output": 7654321}
        fragment = page.evaluate("""async stats => WrappedShare.encode(WrappedShare.fromStats(stats,"token-demo",true))""", fixture)
        page.goto(base + "#" + fragment)
        page.locator("#report-owner").wait_for(state="visible")
        assert page.locator(".slide").count() == 10
        page.keyboard.press("End")
        page.get_by_role("button", name="Share link", exact=True).click()
        assert page.locator("#share-token-option").is_visible()
        assert not page.locator("#share-tokens").is_checked()
        assert page.locator("#share-calendar-option").is_hidden()
        page.get_by_role("button", name="Copy share link", exact=True).click()
        page.locator("#share-url").wait_for(state="visible")
        public_default = page.locator("#share-url").input_value()
        assert "tokens" not in page.evaluate("async u => WrappedShare.decode(new URL(u).hash)", public_default)
        page.locator("#share-tokens").check()
        page.get_by_role("button", name="Copy share link", exact=True).click()
        page.wait_for_function("previous => document.getElementById('share-url').value !== previous", arg=public_default)
        opted = page.evaluate("async u => WrappedShare.decode(new URL(u).hash)", page.locator("#share-url").input_value())
        assert opted["tokens"] == fixture["tokens"]

        invalid = ["#v=2&data=eA", "#v=1&data=bad", "#v=1&data=" + "a" * 2100]
        for change in ({"handle": "<img src=x onerror=alert(1)>"},
                       {"private_path": "secret-client-path"},
                       {"__proto__": {"polluted": True}}):
            forged = dict(summary)
            forged.update(change)
            raw = json.dumps(forged).encode("utf-8")
            encoded = base64.urlsafe_b64encode(zlib.compress(raw)).decode().rstrip("=")
            invalid.append("#v=1&data=" + encoded)
        for calendar in (
                None,
                {"start": "2026-02-30", "levels": "0" * 365},
                {"start": "2025-01-01", "levels": banded["calendar"]["levels"]},
                {"start": "2026-01-01", "levels": "5" * 365},
                {"start": "2026-01-01", "levels": banded["calendar"]["levels"] + "0"},
                {"start": "2026-01-01", "levels": "0" * 367},
                {"start": "2026-01-01", "levels": "0" * 365},
                {**banded["calendar"], "counts": [1] * 365}):
            forged = {**banded, "calendar": calendar}
            encoded = base64.urlsafe_b64encode(zlib.compress(json.dumps(forged).encode())).decode().rstrip("=")
            invalid.append("#v=1&data=" + encoded)
        forged = {**banded, "year": "All time",
                  "calendar": {"start": "2026-02-30", "levels": banded["calendar"]["levels"] + "0"}}
        encoded = base64.urlsafe_b64encode(zlib.compress(json.dumps(forged).encode())).decode().rstrip("=")
        invalid.append("#v=1&data=" + encoded)
        invalid.append("#" + page.evaluate("""async () => {
            const raw=new TextEncoder().encode(" ".repeat(100000));
            const bytes=new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new CompressionStream("deflate"))).arrayBuffer());
            return "v=1&data="+btoa(String.fromCharCode(...bytes)).replaceAll("+","-").replaceAll("/","_").replace(/=+$/,"");
        }"""))
        for fragment in invalid:
            page.goto(base + fragment)
            page.locator("#site-error").wait_for(state="visible")
            assert page.locator("#landing").is_visible()
            assert page.locator(".shell").is_hidden()
        for change in ({"handle": "<img src=x onerror=alert(1)>"},
                       {"private_path": "secret-client-path"}, {"prompts": -1},
                       {"models": [["<script>alert(1)</script>", 1]]}):
            rejected = page.evaluate("""async change => {
                const sample=JSON.parse(document.getElementById("wrapped-demo").textContent);
                const value=WrappedShare.fromStats(sample,"safe-user");
                Object.assign(value,change);
                try{await WrappedShare.encode(value);return false;}catch{return true;}
            }""", change)
            assert rejected
        long_handle = "a" * 39
        page.goto(base)
        page.locator("#demo-handle").fill(long_handle)
        page.get_by_role("button", name="Try my demo").click()
        page.locator("#report-owner").wait_for(state="visible")
        page.set_viewport_size({"width": 375, "height": 667})
        assert page.locator("#report-owner").get_attribute("title") == "@" + long_handle
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        page.goto(local_story.as_uri())
        page.keyboard.press("End")
        page.get_by_role("button", name="Share link", exact=True).click()
        assert page.locator("#share-handle").input_value() == ""
        assert not page.locator("#share-calendar").is_checked()
        page.locator("#share-handle").fill("file-owner")
        page.locator("#share-calendar").check()
        page.get_by_role("button", name="Copy share link", exact=True).click()
        page.locator("#share-url").wait_for(state="visible")
        local_link = page.locator("#share-url").input_value()
        assert urlsplit(local_link).netloc == "sebastienlevert.github.io"
        page.goto(base + "#" + urlsplit(local_link).fragment)
        page.wait_for_function("() => currentStory?.data.shared_summary && currentStory.data.calendar && currentStory.data.handle === 'file-owner'")
        page.locator("#report-owner").wait_for(state="visible")
        assert page.locator("#report-owner").inner_text() == "@file-owner"
        assert page.locator(".slide").count() == 9
        page.get_by_role("button", name="Your year, one day at a time", exact=True).click()
        assert page.locator("#calendar .day").count() == 365
        for period, include_calendar in (("2024", False), ("2024", True), ("all", True)):
            cli_story = Path(temporary.name) / ("cli-%s-%s.html" % (period, include_calendar))
            result = subprocess.run(
                [sys.executable, str(ROOT / "skills/copilot-wrapped/scripts/wrapped.py"),
                 period, "--demo", "--shareable", "--handle", "@cli-owner", "--include-tokens",
                 "--no-open", "--output", str(cli_story), *(["--share-calendar"] if include_calendar else [])],
                capture_output=True, text=True, check=True)
            cli_url = next(line.removeprefix("Share URL: ") for line in result.stdout.splitlines()
                           if line.startswith("Share URL: "))
            cli_stats = json.loads(cli_story.read_text(encoding="utf-8").split(
                '<script id="wrapped-data" type="application/json">')[1].split("</script>")[0])
            assert cli_stats["handle"] == "cli-owner" and cli_stats["include_tokens"]
            decoded = page.evaluate("url => WrappedShare.decode(new URL(url).hash)", cli_url)
            expected = page.evaluate(
                "([stats,calendar]) => WrappedShare.fromStats(stats,'cli-owner',false,calendar)",
                [cli_stats, include_calendar])
            assert decoded == expected and "tokens" not in decoded
            page.goto(base + "#" + urlsplit(cli_url).fragment)
            page.wait_for_function(
                "([year,calendar]) => currentStory?.data.handle === 'cli-owner' && currentStory.data.shared_summary && currentStory.data.period === year && !!currentStory.data.calendar === calendar",
                arg=[decoded["year"], include_calendar])
            assert page.locator(".slide").count() == 9
            page.get_by_role("button", name="Your year, one day at a time", exact=True).click()
            if include_calendar:
                assert page.locator("#calendar .day").count() == 366
                if period == "2024":
                    assert page.locator('#calendar .day[title^="2024-02-29:"]').count() == 1
            else:
                assert "constellation" in page.locator("#calendar-title").inner_text().lower()
        assert page.evaluate("window.storageWrites") == []
        assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
        assert page.evaluate("({}).polluted === undefined")
        assert context.cookies() == []
        assert all(url.startswith(base) or url == local_story.as_uri() for url in network), network
        assert all("?" not in path and "data=" not in path and "reader-one" not in path for path in requests), requests
        assert set(requests) == {"/"}, requests
        assert not errors, errors
        browser.close()
    print("PASS: stateless HTTP sharing, optional dated intensity bands, legacy links, leap/all-time/empty calendars, independent token consent, bounded codec/errors, no storage/cookies or report data in requests.")
finally:
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)
    assert not thread.is_alive()
    temporary.cleanup()
