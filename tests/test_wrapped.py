import contextlib
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import zlib


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "copilot-wrapped" / "scripts" / "wrapped.py"
spec = importlib.util.spec_from_file_location("wrapped", SCRIPT)
wrapped = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wrapped)
UTC = timezone.utc


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "history"
        self.home.mkdir()
        (self.home / "session-state").mkdir()

    def log(self, sid, events, trailing=""):
        folder = self.home / "session-state" / sid
        folder.mkdir(exist_ok=True)
        path = folder / "events.jsonl"
        path.write_text("\n".join(json.dumps(e) for e in events) + "\n" + trailing, encoding="utf-8")
        return path

    def event(self, kind, data=None, date="2026-03-08T10:00:00Z", eid=None):
        event = {"type": kind, "timestamp": date, "data": data or {}}
        if eid:
            event["id"] = eid
        return event

    def db(self):
        db = sqlite3.connect(self.home / "session-store.db")
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE sessions(id TEXT, repository TEXT, cwd TEXT);
            CREATE TABLE turns(session_id TEXT, timestamp TEXT, user_message TEXT);
            CREATE TABLE assistant_usage_events(
                session_id TEXT, model TEXT, created_at TEXT, input_tokens INTEGER,
                output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER,
                event_id TEXT);
        """)
        return db

    def stats(self, year=2026):
        return wrapped.collect(self.home, year, UTC)

    def test_log_deduplication_filtering_streak_and_privacy(self):
        events = [
            self.event("session.start", {"context": {"cwd": r"C:\secret-client\project"}}),
            self.event("user.message", {"content": "API_KEY_PRIVATE_CONTENT"}, eid="one"),
            self.event("user.message", {"content": "API_KEY_PRIVATE_CONTENT"}, eid="one"),
            self.event("user.message", date="2026-03-09T10:00:00Z"),
            self.event("user.message", date="2025-03-09T10:00:00Z"),
            self.event("user.message", {"source": "agent"}),
            self.event("user.message", {"source": "memory"}),
            self.event("tool.execution_start", {"toolName": "functions.apply_patch"}),
            self.event("tool.execution_start", {"toolName": "mcp_private_company_tool"}),
            self.event("skill.invoked", {"name": "secret-client-skill"}),
        ]
        self.log("a", events)
        stats = self.stats()
        self.assertEqual((stats["prompts"], stats["streak"], stats["sessions"]), (2, 2, 1))
        self.assertEqual(stats["tools"], [["Edit files", 1], ["MCP tools", 1]])
        self.assertNotIn("projects", stats)
        self.assertNotIn("project_count", stats)
        self.assertNotIn("project_names", stats["coverage"])
        output = json.dumps(stats) + wrapped.render(stats)
        for secret in ("API_KEY_PRIVATE_CONTENT", "secret-client", "private_company", "secret-client-skill"):
            self.assertNotIn(secret, output)

    def test_index_and_events_are_alternatives_and_read_only(self):
        db = self.db()
        db.execute("INSERT INTO sessions VALUES('a','owner/private-project','E:/private')")
        db.execute("INSERT INTO turns VALUES('a','2026-03-08T10:00:00Z','PRIVATE PROMPT')")
        db.commit()
        db.close()
        path = self.log("a", [self.event("user.message")])
        before = {p: hashlib.sha256(p.read_bytes()).digest() for p in (path, self.home / "session-store.db")}
        stats = self.stats()
        self.assertEqual(stats["prompts"], 1)
        self.assertNotIn("project_count", stats)
        self.assertEqual(before, {p: hashlib.sha256(p.read_bytes()).digest() for p in before})

    def test_database_usage_preferred_over_duplicate_log_usage(self):
        db = self.db()
        db.execute("INSERT INTO assistant_usage_events VALUES(?,?,?,?,?,?,?,?)",
                   ("a", "gpt-5.3-codex", "2026-03-08T10:00:00Z", 100, 20, 70, 5, "usage-1"))
        db.execute("INSERT INTO assistant_usage_events SELECT * FROM assistant_usage_events")
        db.commit()
        self.log("a", [self.event("session.usage_record", {"usage": {
            "model": "gpt-5.3-codex", "inputTokens": 100, "outputTokens": 20,
            "cacheReadTokens": 70, "accounting": {"sourceSessionId": "a", "usageId": "usage-1"}}})])
        stats = self.stats()
        self.assertEqual(stats["tokens"], {"input": 100, "output": 20, "cache_read": 70, "cache_write": 5})
        self.assertEqual(stats["models"], [["gpt-5.3-codex", 1, 120]])
        self.assertEqual(stats["coverage"]["usage_calls"], 1)

    def test_injected_index_turn_is_excluded_without_losing_retained_turns(self):
        db = self.db()
        db.executemany("INSERT INTO turns VALUES(?,?,?)", [
            ("a", "2026-03-08T10:00:00Z", "human"),
            ("a", "2026-03-08 10:01:00+00:00", "injected"),
            ("a", "2026-03-08T10:02:00Z", "retained human")])
        db.commit()
        self.log("a", [self.event("user.message"),
                       self.event("user.message", {"source": "memory"}, date="2026-03-08T10:01:00Z")])
        self.assertEqual(self.stats()["prompts"], 2)

    def test_excluded_event_absent_from_index_does_not_remove_human_turns(self):
        db = self.db()
        db.executemany("INSERT INTO turns VALUES(?,?,?)", [
            ("a", "2026-03-08T10:00:00Z", "human"),
            ("a", "2026-03-08T10:02:00Z", "retained human")])
        db.commit()
        self.log("a", [self.event("user.message"),
                       self.event("user.message", {"source": "memory"}, date="2026-03-08T10:01:00Z")])
        self.assertEqual(self.stats()["prompts"], 2)

    def test_injected_timestamp_collision_preserves_known_human_turn(self):
        db = self.db()
        db.executemany("INSERT INTO turns VALUES(?,?,?)", [
            ("a", "2026-03-08T10:00:00Z", "human"),
            ("a", "2026-03-08T10:02:00Z", "retained human")])
        db.commit()
        self.log("a", [self.event("user.message"),
                       self.event("user.message", {"source": "memory"})])
        self.assertEqual(self.stats()["prompts"], 2)

    def test_new_usage_records_deduplicate_child_mirrors_and_checkpoints(self):
        usage = {"usage": {"model": "claude-sonnet-5", "inputTokens": 1000, "outputTokens": 50,
                           "cacheReadTokens": 800, "cacheWriteTokens": 100,
                           "accounting": {"sourceSessionId": "child", "usageId": "same"}}}
        self.log("parent", [self.event("session.usage_record", usage),
                            self.event("session.usage_checkpoint", {"totalNanoAiu": 999999999}),
                            self.event("session.shutdown", {"tokenDetails": {"input": 999999}})])
        self.log("child", [self.event("session.usage_record", usage),
                           self.event("session.usage_record", usage)])
        stats = self.stats()
        self.assertEqual(stats["tokens"]["input"], 1000)
        self.assertEqual(stats["coverage"]["usage_calls"], 1)

    def test_partial_jsonl_and_invalid_shapes_do_not_discard_good_data(self):
        self.log("a", [[], self.event("user.message"), {"type": "x", "data": []}], '{"unfinished":')
        stats = self.stats()
        self.assertEqual(stats["prompts"], 1)
        self.assertEqual(stats["coverage"]["warnings"]["malformed event records skipped"], 2)

    def test_old_schema_and_missing_metrics_are_unknown(self):
        db = sqlite3.connect(self.home / "session-store.db")
        db.execute("CREATE TABLE unrelated(x)")
        db.commit()
        db.close()
        self.log("a", [self.event("user.message")])
        stats = self.stats()
        self.assertEqual(stats["prompts"], 1)
        self.assertEqual(stats["coverage"]["usage_calls"], 0)
        self.assertFalse(stats["models"])

    def test_index_works_without_events_including_sessions_spanning_years(self):
        db = self.db()
        db.executemany("INSERT INTO turns VALUES(?,?,?)", [
            ("a", "2025-12-31T23:59:00Z", "old"), ("a", "2026-01-01T00:01:00Z", "new"),
            ("a", "2026-01-02T00:00:00Z", None), ("a", "2026-01-02T00:00:00Z", "")])
        db.commit()
        stats = self.stats()
        self.assertEqual(stats["prompts"], 1)
        self.assertEqual(stats["coverage"]["first_prompt"], "2026-01-01")
        self.assertEqual(self.stats(None)["prompts"], 2)

    def test_timezone_applied_before_year_filtering(self):
        self.log("a", [self.event("user.message", date="2025-12-31T23:30:00Z")])
        stats = wrapped.collect(self.home, 2026, timezone(timedelta(hours=2)))
        self.assertEqual(stats["prompts"], 1)
        self.assertEqual(stats["hours"][1], 1)
        self.assertEqual(stats["coverage"]["first_prompt"], "2026-01-01")

    def test_unparseable_timestamps_and_negative_token_values(self):
        self.log("a", [self.event("user.message", date="not-a-date"),
                       self.event("assistant.usage", {"model": "PRIVATE_MODEL",
                                                    "inputTokens": -10, "outputTokens": 15})])
        stats = self.stats()
        self.assertEqual(stats["prompts"], 0)
        self.assertEqual(stats["tokens"]["input"], 0)
        self.assertEqual(stats["models"][0][0], "Other model")
        self.assertEqual(stats["coverage"]["warnings"]["usage records with incomplete or invalid token fields"], 1)

    def test_partial_usage_rows_warn_instead_of_claiming_complete_totals(self):
        self.log("a", [self.event("session.usage_record", {"usage": {
            "model": "gpt-5.3-codex", "inputTokens": None, "outputTokens": 15}})])
        stats = self.stats()
        self.assertEqual(stats["tokens"]["output"], 15)
        self.assertEqual(stats["coverage"]["warnings"]["usage records with incomplete or invalid token fields"], 1)

    def test_embedded_html_is_inert(self):
        self.log("a", [self.event("user.message")])
        stats = self.stats()
        stats["persona"]["line"] = "__SHARE_SCRIPT__ __DEMO_DATA__ </script><script>alert(1)</script>"
        rendered = wrapped.render(stats)
        self.assertNotIn("</script><script>alert", rendered)
        payload = rendered.split('<script id="wrapped-data" type="application/json">')[1].split("</script>")[0]
        self.assertEqual(json.loads(payload)["persona"]["line"], stats["persona"]["line"])

    def test_default_report_redacts_token_figures_without_mutating_stats(self):
        stats = wrapped.demo(2026)
        original = json.loads(json.dumps(stats))
        rendered = wrapped.render(stats)
        payload = json.loads(rendered.split('<script id="wrapped-data" type="application/json">')[1].split("</script>")[0])
        self.assertFalse(payload["include_tokens"])
        self.assertTrue(payload["local_only"])
        self.assertNotIn("tokens", payload)
        self.assertTrue(all(len(row) == 2 for row in payload["models"]))
        self.assertEqual(payload["prompts"], stats["prompts"])
        self.assertEqual(stats, original)
        opted_in = wrapped.report_data(stats, include_tokens=True)
        self.assertEqual(opted_in["tokens"], stats["tokens"])
        self.assertEqual(opted_in["models"], stats["models"])

    def test_static_site_has_no_embedded_personal_report(self):
        rendered = wrapped.render(None)
        payload = rendered.split('<script id="wrapped-data" type="application/json">')[1].split("</script>")[0]
        sample = rendered.split('<script id="wrapped-demo" type="application/json">')[1].split("</script>")[0]
        self.assertIsNone(json.loads(payload))
        self.assertTrue(json.loads(sample)["demo"])
        self.assertFalse(json.loads(sample)["local_only"])
        self.assertNotIn("tokens", json.loads(sample))
        self.assertNotIn("__SHARE_SCRIPT__", rendered)

    def test_corrupt_database_can_fall_back_to_logs(self):
        (self.home / "session-store.db").write_bytes(b"not sqlite")
        self.log("a", [self.event("user.message")])
        stats = self.stats()
        self.assertEqual(stats["prompts"], 1)
        self.assertEqual(stats["coverage"]["warnings"]["unreadable history databases"], 1)

    def test_corrupt_only_history_fails_actionably(self):
        (self.home / "session-store.db").write_bytes(b"not sqlite")
        with self.assertRaisesRegex(ValueError, "could not be read"):
            self.stats()

    def test_symlink_history_does_not_follow_outside_files(self):
        target = self.home.parent / "outside"
        target.mkdir()
        (target / "events.jsonl").write_text(json.dumps(self.event("user.message")), encoding="utf-8")
        link = self.home / "session-state" / "linked"
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError:
            self.skipTest("Symlink creation unavailable")
        self.assertEqual(self.stats()["prompts"], 0)

    def test_empty_period_and_all_time(self):
        self.log("a", [self.event("user.message", date="2024-02-29T10:00:00Z")])
        self.assertEqual(self.stats()["sessions"], 0)
        self.assertEqual(self.stats(None)["active_days"], 1)
        self.assertEqual(self.stats(None)["period"], "All time")


class CLITests(unittest.TestCase):
    def share_data(self, url):
        parsed = urlsplit(url)
        self.assertEqual(parsed.netloc, "sebastienlevert.github.io")
        self.assertEqual(parsed.path, "/copilot-wrapped/")
        self.assertFalse(parsed.query)
        params = parse_qs(parsed.fragment)
        self.assertEqual(params["v"], ["1"])
        encoded = params["data"][0]
        self.assertLessEqual(len(encoded), 2048)
        return json.loads(zlib.decompress(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))))

    def test_demo_does_not_read_history_and_json_is_valid(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "--demo", "--json", "--year", "2026",
                                 "--home", "not-a-real-home"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        stats = json.loads(result.stdout)
        self.assertTrue(stats["demo"])
        self.assertGreater(stats["prompts"], 0)
        self.assertEqual(stats["persona"]["name"], "The Conductor")
        self.assertFalse(stats["include_tokens"])
        self.assertTrue(stats["local_only"])
        self.assertNotIn("tokens", stats)
        self.assertNotIn("share_url", stats)
        self.assertTrue(all(len(row) == 2 for row in stats["models"]))

    def test_cli_token_opt_in_includes_usage_figures(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "--demo", "--json", "--include-tokens",
                                 "--year", "2026"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        stats = json.loads(result.stdout)
        self.assertTrue(stats["include_tokens"])
        self.assertGreater(stats["tokens"]["input"], 0)
        self.assertTrue(all(len(row) == 3 for row in stats["models"]))

    def test_cli_shareable_export_requires_explicit_opt_in(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "--demo", "--json", "--shareable",
                                 "--year", "2026"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        stats = json.loads(result.stdout)
        self.assertFalse(stats["local_only"])
        self.assertFalse(stats["include_tokens"])
        self.assertNotIn("tokens", stats)
        self.assertNotIn("share_url", stats)

    def test_cli_returns_personalized_share_url_without_local_token_figures(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            result = wrapped.main(["2026", "--demo", "--json", "--shareable", "--handle", "@reader-one",
                                   "--include-tokens"])
        self.assertEqual(result, 0)
        local = json.loads(output.getvalue())
        self.assertEqual(local["handle"], "reader-one")
        self.assertIn("tokens", local)
        shared = self.share_data(local["share_url"])
        self.assertEqual(shared["handle"], "reader-one")
        self.assertEqual(shared["prompts"], local["prompts"])
        self.assertNotIn("tokens", shared)
        self.assertTrue(all(len(row) == 2 for row in shared["models"]))
        self.assertFalse({"days", "coverage", "paths", "session_id", "calendar"} & set(shared))

    def test_cli_returned_calendar_requires_its_own_opt_in(self):
        for enabled in (False, True):
            with self.subTest(calendar=enabled), contextlib.redirect_stdout(io.StringIO()) as output:
                result = wrapped.main(["2024", "--demo", "--json", "--shareable", "--handle", "reader",
                                       *(["--share-calendar"] if enabled else [])])
                self.assertEqual(result, 0)
                shared = self.share_data(json.loads(output.getvalue())["share_url"])
                self.assertEqual("calendar" in shared, enabled)
                if enabled:
                    self.assertEqual(set(shared["calendar"]), {"start", "levels"})
                    self.assertEqual(shared["calendar"]["start"], "2024-01-01")
                    self.assertEqual(len(shared["calendar"]["levels"]), 366)
                    self.assertLessEqual(set(shared["calendar"]["levels"]), set("01234"))

    def test_invalid_share_options_fail_before_collecting_history(self):
        for args in (["--handle", "reader"], ["--share-calendar"],
                     ["--shareable", "--share-calendar"],
                     ["--shareable", "--handle", "../private"],
                     ["--shareable", "--handle", "@@reader"],
                     ["--shareable", "--handle", ""]):
            with self.subTest(args=args), patch.object(wrapped, "collect") as collect:
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                    wrapped.main(args)
                self.assertEqual(exc.exception.code, 2)
                collect.assert_not_called()

    def test_cli_writes_html_preserves_existing_and_force_replaces(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "story.html"
            args = ["--demo", "--year", "2026", "--no-open", "--output", str(output)]
            self.assertEqual(wrapped.main(args), 0)
            self.assertIn("You built.", output.read_text(encoding="utf-8"))
            output.write_text("KEEP ME", encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(wrapped.main(args), 1)
            self.assertEqual(output.read_text(), "KEEP ME")
            self.assertEqual(wrapped.main(args + ["--force"]), 0)
            self.assertNotEqual(output.read_text(), "KEEP ME")

    def test_output_cannot_overwrite_history_even_with_force(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            path = home / "session-store.db"
            path.write_bytes(b"KEEP ME")
            with self.assertRaisesRegex(ValueError, "outside"):
                wrapped.write_report(path, "NO", True, home.resolve())
            self.assertEqual(path.read_bytes(), b"KEEP ME")

    def test_invalid_period_and_conflicting_period_flags(self):
        for args in (["--year", "tomorrow"], ["2026", "--year", "2025"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                wrapped.main(args)
            self.assertEqual(exc.exception.code, 2)

    def test_missing_history_error_contains_no_private_paths(self):
        with patch.dict(os.environ, {"COPILOT_HOME": "secret-client-path"}):
            result = subprocess.run([sys.executable, str(SCRIPT), "--no-open"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("--demo", result.stderr)
        self.assertNotIn("secret-client-path", result.stderr)

    def test_january_defaults_to_previous_year(self):
        class January(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2027, 1, 5, tzinfo=UTC)
        with patch.object(wrapped, "datetime", January), contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(wrapped.main(["--demo", "--json"]), 0)
        self.assertEqual(json.loads(output.getvalue())["period"], "2026")


if __name__ == "__main__":
    unittest.main()
