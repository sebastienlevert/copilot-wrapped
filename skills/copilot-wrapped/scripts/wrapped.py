#!/usr/bin/env python3
"""Local, aggregate-only Copilot CLI year in review. Python 3.9+, stdlib only."""

import argparse
import base64
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import webbrowser
import zlib


ROOT = Path(__file__).resolve().parent.parent
TOKEN_FIELDS = ("input", "output", "cache_read", "cache_write")
TOOL_GROUPS = {
    "view": "Read files", "read_file": "Read files",
    "rg": "Search code", "grep": "Search code", "glob": "Find files",
    "apply_patch": "Edit files", "edit": "Edit files", "create": "Edit files",
    "powershell": "Run commands", "bash": "Run commands", "shell": "Run commands",
    "task": "Delegate", "read_agent": "Coordinate agents",
    "write_agent": "Coordinate agents", "skill": "Load skills",
    "web_fetch": "Research", "web_search": "Research",
    "sql": "Query data", "session_store_sql": "Query data",
}


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result
    except ValueError:
        return None


def number(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def model_label(value):
    # Keep known model families/versions, never arbitrary user-supplied model names.
    text = str(value).lower()
    patterns = (
        r"gpt-\d+(?:\.\d+)?(?:-(?:codex|mini|nano|sol|terra|astra|luna|fast))*",
        r"claude-(?:opus|sonnet|haiku)(?:-\d+(?:[.-]\d+)*)?",
        r"gemini-\d+(?:\.\d+)?(?:-(?:pro|flash|neon|preview))*",
        r"(?:o[134](?:-mini)?|auto|hydrafusion(?:-max)?|grok-\d+(?:\.\d+)?)",
    )
    return text if any(re.fullmatch(p, text) for p in patterns) else "Other model"


def tool_label(value):
    text = str(value)
    if text.startswith(("mcp_", "mcp__", "mcp.", "mcp-")):
        return "MCP tools"
    return TOOL_GROUPS.get(text.rsplit(".", 1)[-1], "Other tools")


def longest_streak(days):
    best = current = 0
    previous = None
    for day in sorted(days):
        date = datetime.strptime(day, "%Y-%m-%d").date()
        current = current + 1 if previous and date - previous == timedelta(days=1) else 1
        previous = date
        best = max(best, current)
    return best


def persona(stats):
    tools = dict(stats["tools"])
    if stats["agents"] >= 5:
        return {"name": "The Conductor", "line": "You bring the agents. They bring the ensemble.",
                "reason": "At least five recorded subagent starts."}
    if stats["skills"] >= 10:
        return {"name": "The Alchemist", "line": "A little context. The right skill. Something new.",
                "reason": "At least ten recorded skill invocations."}
    if tools.get("Edit files", 0) >= max(5, stats["tool_calls"] * 0.2):
        return {"name": "The Maker", "line": "Less blank canvas. More things that exist.",
                "reason": "Editing is at least 20% of recorded tool calls, with five or more edits."}
    if stats["streak"] >= 7:
        return {"name": "The Constant", "line": "Not a sprint. A very good habit.",
                "reason": "Prompts on at least seven consecutive calendar days."}
    if stats["prompts"] and sum(stats["hours"][:6] + stats["hours"][22:]) > stats["prompts"] / 2:
        return {"name": "The Night Shift", "line": "Quiet hours. Loud ideas.",
                "reason": "More than half your recorded prompts arrived between 22:00 and 06:00."}
    return {"name": "The Pathfinder", "line": "Every good build starts with a little curiosity.",
            "reason": "Your starting archetype; no specialist threshold was met."}


class Collector:
    def __init__(self, year, zone):
        self.year = year
        self.zone = zone
        self.sessions = set()
        self.prompts = {}
        self.usage = {}
        self.tools = Counter()
        self.skills = 0
        self.agents = 0
        self.logs = 0
        self.index_prompts = 0
        self.warnings = Counter()
        self.usage_ids = set()

    def date(self, value):
        dt = timestamp(value)
        if dt is None:
            return None
        try:
            local = dt.astimezone(self.zone)
        except (OverflowError, OSError, ValueError):
            return None
        return local if self.year is None or local.year == self.year else None

    def add_prompt(self, session, value):
        dt = self.date(value)
        if dt:
            self.sessions.add(session)
            self.prompts.setdefault(session, []).append(dt)

    def add_usage(self, session, model, values, source):
        bucket = self.usage.setdefault(session, {"db": {}, "events": {}})
        entry = bucket[source].setdefault(model_label(model), Counter())
        entry["calls"] += 1
        if any(not isinstance(values.get(k), int) or isinstance(values.get(k), bool)
               or values[k] < 0 for k in ("input", "output")):
            entry["incomplete"] += 1
        entry.update({k: number(values.get(k)) for k in TOKEN_FIELDS})

    def database(self, path):
        if not path.exists():
            return
        if path.is_symlink() or not path.is_file():
            self.warnings["unsafe history paths skipped"] += 1
            return
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
                db.execute("PRAGMA query_only=ON")
                db.execute("BEGIN")
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}

                def columns(table):
                    return {r[1] for r in db.execute("PRAGMA table_info(" + table + ")")}

                if "turns" in tables and {"session_id", "timestamp"} <= columns("turns"):
                    condition = " WHERE user_message IS NOT NULL AND trim(user_message) != ''" if "user_message" in columns("turns") else ""
                    for session, value in db.execute("SELECT session_id,timestamp FROM turns" + condition):
                        self.add_prompt(str(session), value)
                        if self.date(value):
                            self.index_prompts += 1
                if "assistant_usage_events" in tables:
                    cols = columns("assistant_usage_events")
                    needed = {"session_id", "model", "created_at", "input_tokens", "output_tokens"}
                    if needed <= cols:
                        mapping = {"input": "input_tokens", "output": "output_tokens",
                                   "cache_read": "cache_read_tokens", "cache_write": "cache_write_tokens"}
                        names = ["session_id", "model", "created_at"]
                        names += [c for c in (*mapping.values(), "event_id") if c in cols]
                        for row in db.execute("SELECT " + ",".join(names) + " FROM assistant_usage_events"):
                            item = dict(zip(names, row))
                            if not self.date(item["created_at"]):
                                continue
                            sid = str(item["session_id"])
                            key = (sid, item.get("event_id"))
                            if key[1] and key in self.usage_ids:
                                continue
                            if key[1]:
                                self.usage_ids.add(key)
                            self.sessions.add(sid)
                            self.add_usage(sid, item["model"],
                                           {k: item.get(v) for k, v in mapping.items()}, "db")
        except sqlite3.Error:
            self.warnings["unreadable history databases"] += 1

    def events(self, directory):
        if not directory.exists():
            return
        if directory.is_symlink() or not directory.is_dir():
            self.warnings["unsafe history paths skipped"] += 1
            return
        for folder in sorted(directory.iterdir()):
            if folder.is_symlink():
                self.warnings["unsafe history paths skipped"] += 1
                continue
            if not folder.is_dir():
                continue
            path = folder / "events.jsonl"
            if not path.exists():
                continue
            if path.is_symlink() or not path.is_file():
                self.warnings["unsafe history paths skipped"] += 1
                continue
            sid = folder.name
            event_prompts = []
            excluded_prompts = Counter()
            seen = set()
            seen_usage = set()
            has_user_event = False
            try:
                with path.open(encoding="utf-8-sig") as stream:
                    for line in stream:
                        try:
                            event = json.loads(line)
                        except (ValueError, RecursionError):
                            self.warnings["malformed event records skipped"] += 1
                            continue
                        if not isinstance(event, dict):
                            self.warnings["malformed event records skipped"] += 1
                            continue
                        eid = event.get("id")
                        if isinstance(eid, str):
                            if eid in seen:
                                continue
                            seen.add(eid)
                        kind = event.get("type")
                        data = event.get("data")
                        if not isinstance(data, dict):
                            continue
                        if kind == "user.message":
                            has_user_event = True
                        dt = self.date(event.get("timestamp"))
                        if not dt:
                            continue
                        self.sessions.add(sid)
                        if kind == "user.message":
                            source = data.get("source")
                            # Do not mistake peer-agent delivery for a human prompt.
                            if source in (None, "user", "cli"):
                                event_prompts.append(dt)
                            else:
                                excluded_prompts[dt] += 1
                        elif kind == "tool.execution_start":
                            self.tools[tool_label(data.get("toolName"))] += 1
                        elif kind == "skill.invoked":
                            self.skills += 1
                        elif kind == "subagent.started":
                            self.agents += 1
                        elif kind in ("session.usage_record", "assistant.usage"):
                            usage = data.get("usage", data)
                            if not isinstance(usage, dict):
                                continue
                            accounting = usage.get("accounting")
                            accounting = accounting if isinstance(accounting, dict) else {}
                            # A parent can repeat a child's accounting record.
                            origin = accounting.get("sourceSessionId")
                            if origin and origin != sid:
                                continue
                            uid = accounting.get("usageId")
                            if isinstance(uid, str):
                                if uid in seen_usage:
                                    continue
                                seen_usage.add(uid)
                            if "inputTokens" not in usage and "outputTokens" not in usage:
                                continue
                            self.add_usage(sid, usage.get("model"), {
                                "input": usage.get("inputTokens"), "output": usage.get("outputTokens"),
                                "cache_read": usage.get("cacheReadTokens"),
                                "cache_write": usage.get("cacheWriteTokens")}, "events")
                self.logs += 1
                if has_user_event:
                    candidate = Counter(self.prompts.get(sid, []))
                    accepted = Counter(event_prompts)
                    for dt, count in excluded_prompts.items():
                        candidate[dt] -= min(count, max(0, candidate[dt] - accepted[dt]))
                    indexed = list(candidate.elements())
                    # Index and log are alternatives, not additive. Keep the more complete count.
                    self.prompts[sid] = event_prompts if len(event_prompts) >= len(indexed) else indexed
            except (OSError, UnicodeError):
                self.warnings["unreadable event logs"] += 1

    def result(self):
        warnings = self.warnings.copy()
        days = Counter()
        hours = [0] * 24
        weekdays = [0] * 7
        heatmap = [[0] * 24 for _ in range(7)]
        for entries in self.prompts.values():
            for dt in entries:
                days[dt.date().isoformat()] += 1
                hours[dt.hour] += 1
                weekdays[dt.weekday()] += 1
                heatmap[dt.weekday()][dt.hour] += 1
        tokens = Counter({k: 0 for k in TOKEN_FIELDS})
        models = Counter()
        model_tokens = Counter()
        sources = Counter()
        for sid, bucket in self.usage.items():
            source = "db" if bucket["db"] else "events"
            for label, values in bucket[source].items():
                sources[source] += values["calls"]
                models[label] += values["calls"]
                model_tokens[label] += values["input"] + values["output"]
                tokens.update({k: values[k] for k in TOKEN_FIELDS})
                if values["incomplete"]:
                    warnings["usage records with incomplete or invalid token fields"] += values["incomplete"]
        result = {
            "version": 1, "demo": False,
            "period": str(self.year) if self.year else "All time",
            "timezone": str(self.zone),
            "sessions": len(self.sessions),
            "prompts": sum(days.values()), "active_days": len(days),
            "streak": longest_streak(days), "days": dict(sorted(days.items())),
            "hours": hours, "weekdays": weekdays, "heatmap": heatmap,
            "tools": [list(x) for x in self.tools.most_common(6)],
            "tool_calls": sum(self.tools.values()), "skills": self.skills,
            "agents": self.agents, "tokens": dict(tokens),
            "models": [[label, count, model_tokens[label]] for label, count in models.most_common()],
            "coverage": {
                "first_prompt": min(days, default=None), "last_prompt": max(days, default=None),
                "logs_read": self.logs, "usage_calls": sum(sources.values()),
                "usage_sources": dict(sources), "index_prompts": self.index_prompts,
                "warnings": dict(warnings),
            },
        }
        result["persona"] = persona(result)
        return result


def collect(home, year, zone):
    home = Path(home)
    if not home.is_dir():
        raise ValueError("Copilot history directory not found. Use --home or try --demo.")
    if not (home / "session-store.db").exists() and not (home / "session-state").exists():
        raise ValueError("No Copilot CLI history found. Use --home or try --demo.")
    collector = Collector(year, zone)
    collector.database(home / "session-store.db")
    collector.events(home / "session-state")
    result = collector.result()
    if not result["sessions"] and any(k.startswith("unreadable") for k in collector.warnings):
        raise ValueError("History could not be read. Close no apps; check access or try --demo.")
    return result


def demo(year):
    collector = Collector(year, timezone.utc)
    year = year or 2026
    start = datetime(year, 1, 3, 10, tzinfo=timezone.utc)
    for day in range(330):
        date = start + timedelta(days=day)
        if day % 7 in (0, 6) and day % 5:
            continue
        sid = "demo-%d" % day
        for prompt in range(4 + (day * 7) % 29):
            collector.add_prompt(sid, (date + timedelta(minutes=prompt * 17)).isoformat())
        collector.add_usage(sid, ("gpt-5.3-codex", "claude-sonnet-5", "gemini-4-neon")[day % 3],
                            {"input": 32000 + day * 127, "output": 2200 + day * 19,
                             "cache_read": 21000 + day * 90, "cache_write": 1500}, "events")
    collector.tools.update({"Read files": 12840, "Run commands": 8920, "Edit files": 6340,
                            "Search code": 4210, "MCP tools": 1840, "Delegate": 248})
    collector.skills = 427
    collector.agents = 248
    collector.logs = len(collector.sessions)
    result = collector.result()
    result["demo"] = True
    return result


def report_data(stats, include_tokens=False, shareable=False):
    result = dict(stats)
    result["include_tokens"] = include_tokens
    result["local_only"] = not shareable
    if not include_tokens:
        result.pop("tokens", None)
        result["models"] = [row[:2] for row in stats["models"]]
    return result


def github_handle(value):
    name = value.strip()
    if name.startswith("@"):
        name = name[1:]
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9_-]{0,37}[A-Za-z0-9])?", name):
        raise ValueError("Use a GitHub handle of 1-39 letters, numbers, hyphens or underscores.")
    return name


def share_url(stats, handle, include_calendar=False):
    """Encode an allowlisted, token-free v1 summary for the browser viewer."""
    summary = {
        "v": 1, "year": stats["period"], "handle": github_handle(handle), "demo": stats["demo"],
        "prompts": stats["prompts"], "sessions": stats["sessions"],
        "activeDays": stats["active_days"], "streak": stats["streak"],
        "toolCalls": stats["tool_calls"], "skills": stats["skills"], "agents": stats["agents"],
        "hours": stats["hours"], "tools": [row[:2] for row in stats["tools"][:6]],
        "models": [row[:2] for row in stats["models"][:4]], "persona": stats["persona"]["name"],
        "timezone": "UTC" if stats["timezone"] == "UTC" else "Local",
    }
    if include_calendar:
        if stats["period"] == "All time":
            if not stats["coverage"]["last_prompt"]:
                raise ValueError("No recorded prompt dates are available to share.")
            end = datetime.fromisoformat(stats["coverage"]["last_prompt"]).date()
            start = end - timedelta(days=365)
        else:
            year = int(stats["period"])
            start, end = datetime(year, 1, 1).date(), datetime(year, 12, 31).date()
        counts = [stats["days"].get((start + timedelta(days=i)).isoformat(), 0)
                  for i in range((end - start).days + 1)]
        peak = max(counts, default=1) or 1
        summary["calendar"] = {
            "start": start.isoformat(),
            "levels": "".join(str(math.ceil(4 * math.sqrt(n / peak))) if n else "0" for n in counts),
        }
    raw = json.dumps(summary, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    if len(raw) > 16384:
        raise ValueError("This summary is too large for a share link. Use the local report or PNG.")
    encoded = base64.urlsafe_b64encode(zlib.compress(raw)).decode("ascii").rstrip("=")
    if len(encoded) > 2048:
        raise ValueError("This summary is too large for a share link. Use the local report or PNG.")
    return "https://sebastienlevert.github.io/copilot-wrapped/#v=1&data=" + encoded


def render(stats, include_tokens=False, shareable=False):
    template = (ROOT / "assets" / "story.html").read_text(encoding="utf-8")
    def embedded(value):
        return json.dumps(value, ensure_ascii=True).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    payload = embedded(report_data(stats, include_tokens, shareable) if stats is not None else None)
    sample = embedded(report_data(demo(2026), shareable=True))
    share_script = (ROOT / "assets" / "share.js").read_text(encoding="utf-8")
    return template.replace("__SHARE_SCRIPT__", share_script).replace("__DEMO_DATA__", sample).replace("__WRAPPED_DATA__", payload)


def write_report(path, text, force, home):
    path = Path(path).absolute()
    resolved = path.resolve()
    if resolved == home or home in resolved.parents:
        raise ValueError("Choose an output outside the Copilot history directory.")
    if path.is_symlink():
        raise ValueError("Output must not be a symbolic link.")
    if path.exists() and not force:
        raise ValueError("Output already exists. Choose another --output or use --force.")
    if not path.parent.is_dir():
        raise ValueError("Output directory does not exist. Create it first.")
    if not force:
        with path.open("x", encoding="utf-8") as output:
            output.write(text)
    else:
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                             prefix=".copilot-wrapped-", delete=False) as output:
                temporary = Path(output.name)
                output.write(text)
            os.replace(temporary, path)
        finally:
            if temporary and temporary.exists():
                temporary.unlink()
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("period", nargs="?", help="A year or 'all'; defaults to current year (last year in January)")
    parser.add_argument("--year", help="A year or 'all' (alternative to positional period)")
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("COPILOT_HOME", Path.home() / ".copilot")))
    parser.add_argument("--output", "-o", type=Path, help="HTML destination (parent directory must exist)")
    parser.add_argument("--json", action="store_true", help="Print aggregate-only JSON, not HTML")
    parser.add_argument("--include-tokens", action="store_true", help="Opt in to token figures in the story, share card, and JSON")
    parser.add_argument("--shareable", action="store_true", help="Opt in to public-link controls; default output is local-only")
    parser.add_argument("--handle", help="Report owner's GitHub handle; requires --shareable and prints a hosted URL without tokens")
    parser.add_argument("--share-calendar", action="store_true", help="Include activity dates/intensity bands in the returned URL; requires --shareable --handle")
    parser.add_argument("--demo", action="store_true", help="Use synthetic data; never read history")
    parser.add_argument("--no-open", action="store_true", help="Do not launch a browser")
    parser.add_argument("--force", action="store_true", help="Replace an existing output")
    parser.add_argument("--utc", action="store_true", help="Use UTC instead of this machine's local timezone")
    args = parser.parse_args(argv)
    if args.period and args.year:
        parser.error("Choose either a positional period or --year, not both.")
    if args.handle is not None:
        if not args.shareable:
            parser.error("--handle requires --shareable.")
        try:
            args.handle = github_handle(args.handle)
        except ValueError as error:
            parser.error(str(error))
    if args.share_calendar and (not args.shareable or args.handle is None):
        parser.error("--share-calendar requires --shareable and --handle.")
    now = datetime.now().astimezone()
    period = args.period or args.year or str(now.year - (now.month == 1))
    if period != "all" and (not re.fullmatch(r"\d{4}", period) or not 1970 <= int(period) <= 9999):
        parser.error("Period must be a four-digit year (1970-9999) or 'all'.")
    year = None if period == "all" else int(period)
    # None asks astimezone to apply the OS timezone rules at each event's date (including DST).
    zone = timezone.utc if args.utc else None
    try:
        stats = demo(year) if args.demo else collect(args.home, year, zone)
        stats["timezone"] = "UTC" if args.utc or args.demo else "Local time (including daylight saving)"
        url = None
        if args.handle is not None:
            stats["handle"] = args.handle
            url = share_url(stats, args.handle, args.share_calendar)
        if args.json:
            data = report_data(stats, args.include_tokens, args.shareable)
            if url:
                data["share_url"] = url
            print(json.dumps(data, ensure_ascii=True, indent=2))
            return 0
        output = args.output or Path.cwd() / ("copilot-wrapped-%s%s.html" % (
            period, "-demo" if args.demo else ""))
        path = write_report(output, render(stats, args.include_tokens, args.shareable), args.force, args.home.resolve())
        print("Copilot Wrapped%s | %s prompts | %s sessions | %s active days" % (
            " [DEMO]" if stats["demo"] else "", format(stats["prompts"], ","), stats["sessions"], stats["active_days"]))
        print("You are %s. Story: %s" % (stats["persona"]["name"], path))
        if url:
            print("Share URL: " + url)
        if not args.no_open:
            try:
                webbrowser.open(path.as_uri())
            except webbrowser.Error:
                print("Browser did not open; open the HTML file manually.", file=sys.stderr)
        return 0
    except (OSError, ValueError, sqlite3.Error) as error:
        # OS exceptions can contain private paths; do not echo them.
        message = str(error) if isinstance(error, ValueError) else "Could not read history or write the report. Check access and output location."
        print("copilot-wrapped: " + message, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
