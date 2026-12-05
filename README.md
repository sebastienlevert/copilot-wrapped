# copilot-wrapped

**You built. Let's rewind.**

Your year of agentic coding, told as an interactive story. The prompts, the
streaks, the model lineup, the agentic toolkit, and the coding personality hiding
in your terminal. Finish with a share card. Keep your history to yourself.

An original, unofficial GitHub Copilot CLI skill. No account. No uploads.
No runtime dependencies beyond **Python 3.9+**. Not affiliated with GitHub,
Microsoft, or Spotify.

![Copilot Wrapped opening chapter, using fictional demo data](https://raw.githubusercontent.com/sebastienlevert/copilot-wrapped/main/docs/preview.png)

## Try it

```shell
git clone https://github.com/sebastienlevert/copilot-wrapped.git
cd copilot-wrapped
python skills/copilot-wrapped/scripts/wrapped.py --demo
```

Use `python3` if that's your Python command. On Windows, `python` or `py -3`
works; PowerShell also accepts backslashes in these script paths.

Remove `--demo` for your own recap. No history is touched in demo mode.

```shell
python skills/copilot-wrapped/scripts/wrapped.py
python skills/copilot-wrapped/scripts/wrapped.py 2025
python skills/copilot-wrapped/scripts/wrapped.py all
python skills/copilot-wrapped/scripts/wrapped.py --json
python skills/copilot-wrapped/scripts/wrapped.py --shareable
python skills/copilot-wrapped/scripts/wrapped.py --shareable --handle your-handle
python skills/copilot-wrapped/scripts/wrapped.py --include-tokens
```

Each run saves one self-contained HTML file in your current directory and opens
it in your browser. Existing files are preserved; select another `--output` or
explicitly pass `--force` to replace one.
The default is local-only: no sharing controls, handle prompt or hosted routing.
Use `--shareable` only if you want to enable the optional public-link flow.

## Install the skill

From your checkout:

```shell
copilot skill add ./skills
```

This registers the local skill directory; keep the checkout where you installed
it. Start a new Copilot CLI session, then ask for **"my Copilot Wrapped"** or run
`/copilot-wrapped`. It runs the same local generator without sending your raw
history to the agent.

Natural requests work too:

| Ask Copilot | Result |
|---|---|
| "Give me my Copilot Wrapped for 2026" | Private local HTML by default |
| "Keep my Wrapped offline, without token figures" | Local-only, no handle or sharing prompt |
| "Make my Wrapped shareable with a public link" | Local HTML with explicit sharing controls |
| "Include token figures, but keep the page private" | Local-only with the optional token chapter |

The skill handles the flags. Conflicting privacy/public-link requests are
clarified rather than silently choosing public sharing.

Or install the repository directly as a plugin:

```shell
copilot plugin install sebastienlevert/copilot-wrapped
```

Use one method, not both. A same-named skill from another source can take
precedence. Installing just the raw `SKILL.md` URL is **not** enough: this skill
also needs its bundled script and template.

## Unwrap it

Nine chapters by default. Opt into a tenth with `--include-tokens`.
Arrow keys, chapter buttons, or swipe. No timer to race.

| Chapter | The reveal |
|---|---|
| The conversation | Prompts, sessions, and prompts per session |
| Showing up | Active days and a day-by-day calendar |
| A good habit | Your longest consecutive-day streak |
| Your clock | Prompt activity by hour, with local daylight-saving rules |
| Your co-stars | Models ranked by recorded usage calls |
| Context (opt-in) | Recorded input and output tokens, when explicitly requested |
| The toolkit | Tools by category, skill invocations, and subagent starts |
| The reveal | Your coding archetype, with its exact selection rule |
| The share card | A 1080 x 1350 PNG in lime, lilac, or ice, plus a caption |

The count includes the opening chapter. The generated page works offline, including
fonts, charts, and PNG export. Every chapter fits the viewport and keeps navigation
in place. It supports small screens, reduced-motion preferences, keyboard
navigation, and printing.

## Options

| Option | Meaning |
|---|---|
| `2025`, `--year 2025` | One calendar year; don't supply both forms |
| `all`, `--year all` | All retained history; calendar visual shows the last 366 days |
| `--demo` | Deterministic fictional history; never reads your Copilot home |
| `--json` | Aggregate-only JSON to stdout instead of HTML |
| `--include-tokens` | Opt into token figures in the story, share card, and JSON |
| `--shareable` | Enable optional public-link controls; without it, output is local-only |
| `--handle HANDLE` | With `--shareable`, personalize the report and print its hosted URL without token figures |
| `--share-calendar` | With `--shareable --handle`, include activity dates/intensity bands in that URL |
| `--home PATH` | Copilot home; otherwise `COPILOT_HOME`, then `~/.copilot` |
| `--output FILE` | HTML destination; parent directory must already exist |
| `--no-open` | Save without launching a browser |
| `--utc` | Group dates/hours in UTC instead of local time |
| `--force` | Replace existing output, never a history file |

Default period: this calendar year, or the previous year in January.
Token figures are off by default. Without `--include-tokens`, neither the
embedded HTML data nor JSON contains token amounts, including per-model amounts.
The default share card shows sessions instead. There is no browser toggle that
reveals hidden amounts; regenerate with the flag only if you want to share them.

## Share a public link

First generate with `--shareable`, or ask the skill to make a public share link.
The skill asks for your report's GitHub handle if you did not supply it, then
returns **both your local report and a clickable online Wrapped URL** directly
in the conversation. No browser automation, authentication or upload is needed.
The requested URL can remain in chat history; anyone with it can read its summary.
It is not posted anywhere else on your behalf.

For the same result from the command line, add `--handle your-handle`. Normal
output prints `Share URL: ...`; `--json` includes a `share_url` field instead.
Add `--share-calendar` only to explicitly include dates and intensity bands.
CLI-created links always omit token figures, including when `--include-tokens`
is used for the local report. The browser dialog remains available for separate
token-sharing consent. With no handle, `--shareable` keeps its manual flow.

Shareable HTML also includes the final chapter's **Share link** button, which asks for your GitHub handle and shows
what will be public. It creates a versioned, compressed URL fragment for the
Pages viewer. The handle personalizes the story and image; it is not used to
look up your profile, avatar, repositories, or activity.

Local-only reports ignore hosted/demo/share fragment routes and do not expose
link creation or require a handle, account, hosted assets or network. Their
navigation, themes, printing and PNG export work with networking disabled.

The link contains an allowlisted aggregate summary: your handle, year, activity
totals, hourly activity, top tools/models and archetype. Prompts, paths, session
IDs, internal metadata and project/skill names stay out. By default, exact dates
stay out too: summaries use an active-day constellation.

Check **Include daily intensity calendar** to share the real 365/366-day calendar
with inactive days and four relative intensity bands. This reveals activity
dates, but never encodes exact daily prompt counts. Tooltips show dates and
intensity labels, not counts. Bands are relative to the busiest day in the
displayed window; all-time reports show the last 366 calendar days through the
latest prompt while their totals still cover all history. Older links keep their
date-free constellation; missing dates are never invented. Calendar sharing
is unchecked by default and independent of token sharing. Shared figures are
self-reported, not authenticated.

Token figures are excluded from links by default **even if your local report
includes them**. The share dialog offers a separate unchecked opt-in when those
figures are available. Anyone with the link can decode its contents: compression
is not encryption. Review the disclosure before sharing.

The app uses no cookies, localStorage, sessionStorage, IndexedDB, account login,
analytics, database, report upload or backend API. Form state is in memory;
deliberately shared summaries live in their URLs. A fresh visit without a report
payload starts at the marketing/how-to page, with a fictional personalized demo.
Normal static-host access logs cannot receive the URL fragment. Other people
and services can retain a link you give them.

### Static site preview

The same bundled renderer produces the standalone reports and the data-free
Pages entry point:

```shell
python scripts/build_site.py
python -m http.server 8000 --directory docs
```

Open `http://localhost:8000`. The generated site lives in `docs/index.html`;
`docs/.nojekyll` makes it ready for static Pages hosting. This change does
**not** enable Pages, change repository settings, merge the PR or deploy a site.
The canonical copied-link target is
`https://sebastienlevert.github.io/copilot-wrapped/`; it works publicly once
the site is published. Generic social previews and downloadable PNGs are used;
personalized server-rendered previews and short-link storage are not included.

## The math, without the mythology

The collector reads only `session-store.db` and
`session-state/<session-id>/events.jsonl` under the selected Copilot home.
SQLite is opened read-only; events are streamed. It never reads authentication
stores, settings, source repositories, or other Copilot clients.

- **Prompts:** timestamped user messages. Event logs exclude known non-user
  message sources. The index supplies retained turns when logs are absent or
  shorter. These sources are alternatives per session, not added together.
  Known non-user events are removed from indexed candidates by matching normalized
  timestamps before comparing completeness; unmatched retained turns are preserved.
  Index-only turns cannot reliably identify all injected or automated prompts.
- **Sessions:** sessions with any timestamped event, prompt, or supported usage
  record in the selected period, not just sessions created that year.
- **Calendar:** prompt dates in the OS local timezone at each event's date,
  including daylight saving; `--utc` makes comparisons reproducible. Streaks
  span consecutive prompt dates within the selected period.
- **Models/tokens:** per-call indexed `assistant_usage_events` when supported,
  otherwise `session.usage_record` or legacy `assistant.usage` events, choosing
  **one source per session**. The index can lag a live log. Event IDs/usage IDs
  deduplicate records; mirrored child accounting is not added to parent totals.
  Session shutdown/checkpoint totals are never added to per-call usage.
- **Token total:** input plus output. Unknown/missing records are not a
  zero-usage claim. Model names outside
  recognized families are grouped into "Other model"; rankings cover recorded
  calls only, not a model selection or billing multiplier.
- **Tools/skills/agents:** event-log counts only. Tool names become categories.
  Unknown tool names and all skill names stay private.
- **Persona:** first matching rule: five subagent starts (Conductor), ten skill
  invocations (Alchemist), at least five edits and 20% editing tool calls (Maker),
  seven-day streak (Constant), majority of prompts from 22:00 to 06:00 (Night
  Shift), otherwise Pathfinder. It's playful, not a psychological assessment.

There are **no invented hours worked, dollar savings, global rankings, or
productivity scores**. This isn't your GitHub contribution graph, billing
statement, or account-wide usage. It doesn't count IDE completions, VS Code
chats, cloud-agent history, other computers, or logs already deleted.
Copilot's on-disk formats are not a stable public analytics API. Unsupported
older versions may lack metrics. Malformed/unreadable data produces count-only
warnings, and a live, growing log may have an incomplete final line.

## Your history stays yours

The generator makes no network requests. The page has a restrictive Content
Security Policy and no analytics, remote images, external fonts, or libraries.
Only clicking the public source link navigates outside the page.

**Both HTML and JSON exclude** prompts, responses, summaries,
session IDs, filesystem paths, project names, skill names, and arbitrary custom
tool/model names. Projects are not collected or reported. Data is computed,
not AI-summarized.

Your dates, work patterns, totals, and model preferences are still personal
information. Review any artifact before sharing it. Nothing is posted
automatically. The CLI writes only your requested
report; a browser download is a separate user action. No persistent ledger or
cache of your history is created.

Missing history? Check `COPILOT_HOME` or pass `--home`. Empty periods render an
empty story, not fictional usage. An absent/unreadable history root fails with
an actionable error; `--demo` always works without history.

## Development

```shell
python -m unittest discover -s tests -v
python -m compileall -q skills tests
```

Browser verification only (not needed to generate a story):

```shell
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python tests/browser_check.py
python tests/site_check.py
python scripts/build_site.py --check
```

The browser check uses installed Edge on Windows or Playwright Chromium
elsewhere. It runs the real CLI against synthetic data and checks all chapters,
three viewport widths, keyboard controls, reduced motion, PNG download,
console errors, and absence of network requests. `--artifacts FOLDER` also saves
the fictional story, opening screenshot, and share card.

The static-site check serves the actual generated app on an ephemeral loopback
port and tests demo/share/reload flows, separate token consent, malformed and
oversize links, safe text handling, no storage writes/cookies and no report data
in HTTP requests. It stops its test server before exiting. `--artifacts FOLDER`
saves only synthetic marketing and shared-story screenshots.

CI runs the standard-library tests on Windows, macOS, and Linux with Python
3.9/3.12, plus the browser flow on Linux. No personal-history fixtures belong
in this repository.

## Inspiration and alternatives

The year-in-review idea was inspired by
[Claude Wrapped by Nate Herk](https://github.com/nateherkai/claude-wrapped).
This project shares no implementation, assets, music, or branding.

Existing projects worth knowing:
[David Risney's Copilot Wrapped skill](https://github.com/david-risney/PwshProfile/tree/main/plugins/copilot-wrapped)
and [cypher-30/wrapped](https://github.com/cypher-30/wrapped), which supports
multiple coding tools. This isn't the first Copilot recap: it's an independent,
Copilot CLI-first take with private-by-default output and transparent counting.

MIT licensed.
