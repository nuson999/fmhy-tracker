# FMHY Tracker

A Python utility to track changes in the FMHY (Free Media Heaven) repository, with an HTML dashboard and RSS feed.

## Purpose

This tool monitors the [fmhy/edit](https://github.com/fmhy/edit) repository for commits and identifies:

- Newly added links
- Updated links, such as title-preserving URL changes
- Removed links

It's particularly useful for staying up-to-date with new resources added to the FMHY collection.

## Features

- Tracks commits to the fmhy/edit repository
- Parses commit diffs to identify added, updated, and removed markdown list links
- Maintains state using a commit SHA file to avoid duplicate processing
- Uses GitHub request timeouts, retries, and rate-limit-aware errors
- Provides clear output of changes with commit messages
- Generates RSS 2.0 feed for tracking changes
- RSS feed includes all commits with detailed link changes
- Separate feeds for major changes and for each category
- Autodiscovery support for RSS readers
- Link history page: search every site listed since August 2024 and see when it was added, moved, starred or removed
- Optional Telegram notification when starred (⭐ or 🌟) links are added, updated or removed
- Avoids advancing the stored commit SHA when new commit processing fails
- Warns in the run log after 10 consecutive upstream commits produce no classified link changes

## Installation

1. Clone this repository:

   ```bash
   git clone https://github.com/nuson999/fmhy-tracker.git
   cd fmhy-tracker
   ```

2. Install dependencies:

   ```bash
   pip install -e .
   ```

   For development and tests:

   ```bash
   pip install -e ".[dev]"
   ```

## Usage

### Command Line

```bash
python main.py
```

### As a Module

```python
from fmhy_tracker import FMHYTracker

tracker = FMHYTracker()
tracker.run()
```

## How It Works

1. The tracker fetches the latest commits from the fmhy/edit repository
2. It compares the commits with the last processed commit (stored in `last_commit_sha.txt`)
3. For each new commit, it analyzes the diff to find:
   - Lines starting with "+" that contain markdown list links
   - Lines starting with "-" that contain markdown list links
4. It categorizes same-title removals/additions as updates, pairing each removal with one addition, and grades each update:
   - **major**: the main URL changed, or the line gained or lost its star (new and removed links are always major)
   - **minor**: only secondary links or the description changed
   - **cosmetic**: the line only moved or changed spacing or bold; kept in the data, never listed on the dashboard
5. It outputs the changes, generates the HTML dashboard and RSS feed, and updates the last processed commit SHA only after new commits process successfully

## Configuration

You can customize the tracker by modifying the constructor parameters:

- `repo`: The GitHub repository to monitor (default: "fmhy/edit")
- `folder_path`: The folder path to monitor for changes (default: "docs/")
- `last_commit_sha_file`: The file to store the last processed commit SHA (default: "last_commit_sha.txt")

Environment variables are also supported:

- `FMHY_REPO`
- `FMHY_FOLDER_PATH`
- `FMHY_OUTPUT_FILE`
- `FMHY_LAST_COMMIT_SHA_FILE`
- `FMHY_HISTORY_DIR`
- `FMHY_MIN_COMMITS`
- `FMHY_MAX_HISTORY` (default: `100`; `0` stops creating snapshots and preserves existing archives; negative values are invalid)
- `FMHY_MONTHLY_OUTPUT`
- `FMHY_RSS_DAYS` (default: `30`) and `FMHY_RSS_MAX_KB` (default: `512`); see RSS Feed
- `FMHY_GITHUB_TIMEOUT_SECONDS`
- `FMHY_GITHUB_RETRIES`
- `GITHUB_TOKEN`
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `FMHY_TELEGRAM_URL` (optional; see Telegram notifications)

Timeouts must be positive. Retry counts, minimum displayed commits, and retained history counts must
be non-negative. Invalid values use their documented defaults and emit a warning.

### RSS Feed

The tracker automatically generates an RSS 2.0 feed at `feed.xml`.

**Subscribing to the feed:**

- Feed URL: `https://fmhy-tracker.pages.dev/feed.xml`
- The feed is updated up to 4 times a day automatically (GitHub delays and sometimes skips
  scheduled runs, so expect one or two updates on busy days)
- Each RSS item represents one commit with all its changes, minor ones included
- The feed keeps the last 30 days of commits up to about 512 KB (roughly 2–3 weeks at the usual pace);
  past that the oldest commits drop off, because readers download the whole file on every check

**Smaller feeds:** `feeds/major.xml` holds major changes only, and `feeds/<category>.xml` the major
changes of one category (`feeds/video.xml`, `feeds/ai.xml`, ...), with the same 30 days and size limit.
`feeds.html`, behind the dashboard's RSS icon, lists them all. A category without news keeps its feed.

**Using the feed:**

- Subscribe in your favorite RSS reader (Feedly, NewsBlur, etc.)
- RSS items link to the corresponding GitHub commit for full context
- Click the SHA link in descriptions to view the commit on GitHub

**Skip RSS generation:**

```bash
python main.py --no-rss
```

### Link history

`history.html` searches every site the wiki has listed since August 2024, by name or address, and shows
when it was added, changed address, gained or lost its star, was removed or came back. Each site has a
shareable `?link=` address, and dashboard rows link to it.

- `data/archive/YYYY-MM.json` keeps every past month's commits. `python main.py --generate-history`
  (run by the monitor workflow) replays them with the current month into `data/link_history.json`.
- A site is identified by its address. A new address joins the same history only when one line kept the
  name and swapped the address; unclear cases stay separate. Moves between pages, second listings and
  removals undone within a day are not events.
- Removal reasons are quoted only when one of FMHY's monthly posts states them, with a link to the post
  (`data/removal_reasons.json`). They are never inferred.
- Only addresses FMHY lists today are clickable; past ones are plain text. The page is `noindex`, and
  `_headers` says the same for its data on Cloudflare Pages.
- If a removed entry's address still appears in a tracked wiki list, its history names the pages
  that link to it. A mirror, a guide or another entry can use the same address. The note does
  not change the removal date or make the address clickable.
- Site pages, posts, the unsafe-sites list and the adult page FMHY dropped in 2024 are not tracked.

To rebuild all archives from scratch, use a clone (the GitHub API leaves out large patches):

```bash
git clone --bare --single-branch https://github.com/fmhy/edit.git ../fmhy-edit.git
python -m fmhy_tracker.history_backfill ../fmhy-edit.git
```

### Telegram notifications

After each scheduled run publishes, the workflow sends one Telegram message listing the starred
links (⭐ or 🌟) that this run's new commits added, updated or removed. An update counts when the line
is starred before or after the change and it is a major one (new main URL, star gained or lost); minor
edits stay on the dashboard. The message notes links that gained or lost their star and
the previous URL when it changed. Each entry carries only its main URL; other links on the line
(mirrors, GitHub, Discord and the like) appear as plain labels. Commits shown only to fill the dashboard are ignored, so nothing is
sent when a run finds no new starred changes.

Once a week, the first run after Sunday (UTC) also posts a summary of the finished week: how many sites
were new, moved to a new address or were removed, which gained or lost a star, and which starred entries
were removed (by name only, without their address). It compares the wiki at the start and end of the week,
so changes undone in between don't count. `data/weekly_summary.json` records the last reported week
before the message is sent: a retried run can't post twice, and a failed send is not repeated.

Setup:

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. So that other people can subscribe, create a public channel and add the bot as an admin that
   can only post messages. Its chat ID is the channel's `@username`. (For private alerts only,
   use your own chat ID: message the bot, then read `chat.id` from
   `https://api.telegram.org/bot<token>/getUpdates`.)
3. Add both as repository secrets (Settings → Secrets and variables → Actions → Secrets):
   `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
4. To show a Telegram button in the dashboard header, add a repository *variable* (same page →
   Variables) named `TELEGRAM_CHANNEL_URL`, for example `https://t.me/your_channel`. It is public, so
   it is not a secret. Only `https://t.me/<name>` links are accepted. Without it the button is not
   rendered. The next monitor run puts the button on the page.

The token and chat ID are read only from those secrets: never commit them. Without them the step
skips. A failed send doesn't fail the run. If a token is ever exposed, use `/revoke` in BotFather
and update the secret. To test locally: set both variables and run
`python -m fmhy_tracker.telegram_notifier`.

To check the setup, open Actions → "Monitor fmhy/edit Commits" → Run workflow and tick **Send
Telegram test message**. Before any tracker work, the run posts a short test message to the chat and
fails if the secrets are missing or Telegram rejects the request
(`python -m fmhy_tracker.telegram_notifier --test` locally).

## GitHub Actions

This repository includes a GitHub Actions workflow, scheduled every 6 hours, that monitors for changes.
GitHub runs scheduled workflows on a best-effort basis: runs often start hours late or are skipped.
To use it:

1. Fork this repository
2. Enable GitHub Actions in your fork
3. The workflow will automatically run tests/lint checks, update generated tracker files, and deploy the static dashboard

Publishing runs never overlap: a run triggered while another is publishing waits for it, then starts
from the branch tip the earlier run pushed. (GitHub keeps one waiting run per branch; a newer one
replaces it.)

To summarize recent monitor and Pages runs locally (requires the GitHub CLI to be authenticated):

```bash
fmhy-run-health --limit 10
```

The report counts completed runs only when at least one job started. Runs with no started jobs,
including Actions spending-limit blocks, are listed separately and excluded from the success rate.
Failed runs include the conclusion and names of jobs that failed, timed out, or were cancelled;
skipped jobs are omitted.

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

### Dashboard behavior

- Pages contain up to 50 matching change rows, grouped by commit.
- Compact date headings keep resource names and change labels prominent; commit messages and GitHub links remain available.
- Pagination appears below results, with page buttons, a direct page input, and shareable `page` URLs. Changing a filter resets the page.
- “Starred” shows links marked ⭐ or 🌟 before or after a change. Updates that lose their star
  carry the “Updated · Star removed” badge. Open “What changed?” to see the previous marker.
- Type counts respect search, category, starred, and history selection, ignoring the selected type so alternatives can be compared.
- Category counts respect search, type, starred, and history selection, ignoring the selected category.
- Updated rows expose previous/current text in “What changed?”.
- Expanded change details survive filtering and page navigation during the current visit.
- The “Historical” toggle sits above the list, opposite the update time; its accessible name gives the archive's month. Month history is merged with recent commits and loaded only on request. Failed requests offer Retry.
- The “Minor” switch beside it adds updates that only touch secondary links or the description. It is off by default, its count follows the other filters, the choice is remembered and shared as `minor` in the URL, and an empty list offers to show the minor updates it hides.
- On a return visit, commits that landed since the last one carry a “Since your last visit” badge and a line above the list counts the matching changes. The last visit is stored only in the browser; page loads less than 30 minutes apart count as one visit.
- When a month ends, its commits move to `data/archive/YYYY-MM.json` and the month file starts over; the RSS feed and the link history read both.
- “History” on a row, “All link history” beside the update time and an empty search result lead to `history.html`, which loads its own script and data only there.
- The generator embeds the available archive month before download. Filters reset through their own controls (the All chip, All categories, the search clear button); there is no separate clear-all button or result count.
- Search is debounced by 120 ms; normalized text, rendered link markup, sorted commits, and row collections are cached in memory.
- Facet counts and matching rows are computed together and reused during pagination. Unchanged category controls retain their DOM; off-screen resource layout is deferred by the browser.
- The page is a centered column at most 1120px wide, so wide screens get side margins instead of stretched rows.
- System fonts avoid external font requests. Search and filters scroll naturally with the page. Above 600px the search is a 150px field in the header, before the theme switcher; on phones it takes the header's second row. The phone category select has no visible label (its accessible name is "Filter by category"). When `FMHY_TELEGRAM_URL` is set, a Telegram button follows the RSS icon on the title row at every width. The header holds at most three icons (theme, RSS, Telegram) so they fit beside the title at 320px; the fmhy/edit GitHub link is in the footer.
- The HTML generator writes minified, content-hashed CSS/JS under `static/dist/`. Both Pages workflows include these assets. To keep the published Telegram button during a local rebuild, set `FMHY_TELEGRAM_URL` to the public channel URL in `index.html` first. Rebuild after changing template/source assets using the Python environment where you installed the project dependencies:

  ```bash
  python -c "import json; from pathlib import Path; from fmhy_tracker import HTMLGenerator; HTMLGenerator().generate(json.loads(Path('fmhy_data.json').read_text(encoding='utf-8')))"
  ```

- The generated stylesheet has a 6.5 KiB gzip budget. The generator test checks the actual minified bundle from the source assets, so a source change cannot bypass the guard by leaving `index.html` stale.
- The generated application script has an 11 KiB gzip budget, checked the same way from the source assets.
- Pages publishes `deployment-revision.json` with the requested and deployed commit SHAs. Deployments fail before publication if their requested revision is no longer the default-branch tip.

Frontend regression checks (Node.js required): `node --test tests/frontend.test.cjs`.

Optional real-browser checks: `node tests/browser-check.cjs` with an existing Playwright installation available to Node. Set `CHROME_PATH` to use an installed Chromium/Chrome executable. The script routes local files through an isolated test origin, checks responsive layouts and keyboard interactions, and writes screenshots and timing measurements to `.cache/browser-check/`. It does not access or modify the deployed site.

Run with `--baseline` before committing to compare against `HEAD:index.html` and its generated assets. The benchmark reports the deduplicated row count in the current dataset and 20 warmed samples per operation after four warm-ups. Timings cover synchronous rendering and forced layout, exclude search debounce and network transfer, and are machine-dependent. Live network loading and physical-phone performance are not measured by this check.
