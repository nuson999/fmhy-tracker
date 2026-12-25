"""Weekly Telegram summary: what the last full week changed, on balance.

Compares the link history at the start and end of a Monday-to-Sunday week (UTC),
so a link that was cut and pasted back, or added and dropped again, is no news.

Runs in two steps because GitHub skips many scheduled runs: every monitor run
asks `--prepare` whether the last full week is still unreported. The answer is
published with the data before `--send` posts it, so a retried run can't post
twice; the cost is that a failed send is not repeated.

Same message rules as telegram_notifier.py: no dashboard URL, one URL per entry.
Removed sites carry no URL at all: their addresses may be unsafe by now.
"""

import argparse
import json
import logging
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .config import config
from .link_history import LinkHistory, commit_order, load_commits
from .storage import atomic_write_text
from .telegram_notifier import TelegramError, send_message

logger = logging.getLogger(__name__)
STATE_FILE = "weekly_summary.json"


def last_full_week(today: date) -> date:
    """Monday of the most recent week that is completely over."""
    return today - timedelta(days=today.weekday() + 7)


def _snapshot(history: LinkHistory) -> list[dict]:
    return [
        {
            "pages": history.pages(site),
            "starred": site["starred"],
            "url": site["url"],
            "name": site["names"][-1],
        }
        for site in history.sites
    ]


def week_changes(commits: list[dict], monday: date) -> dict[str, list[dict]]:
    """Net changes between the start and the end of a week."""
    start, end = monday.isoformat(), (monday + timedelta(days=7)).isoformat()
    history = LinkHistory()
    for commit in commits:
        if commit_order(commit) < start:
            history.apply(commit)
    before = _snapshot(history)
    for commit in commits:
        if start <= commit_order(commit) < end:
            history.apply(commit)
    after = _snapshot(history)
    before += [{"pages": [], "starred": False, "url": ""}] * (len(after) - len(before))

    changes = {"new": [], "moved": [], "removed": [], "starred": [], "unstarred": []}
    changes["removed_starred"] = []
    for old, now in zip(before, after):
        if old["pages"] and not now["pages"]:
            # The page it was last on: a removed site has none of its own.
            gone = {**now, "pages": old["pages"]}
            changes["removed"].append(gone)
            if old["starred"]:
                changes["removed_starred"].append(gone)
        elif now["pages"]:
            if not old["pages"]:
                changes["new"].append(now)
            elif old["url"].rstrip("/") != now["url"].rstrip("/"):
                changes["moved"].append(now)
            if now["starred"] and not (old["pages"] and old["starred"]):
                changes["starred"].append({**now, "new": not old["pages"]})
            elif old["pages"] and old["starred"] and not now["starred"]:
                changes["unstarred"].append(now)
    return changes


def format_summary(changes: dict[str, list[dict]], monday: date) -> str:
    """The message, or an empty string for a week without changes."""
    if not any(changes.values()):
        return ""
    sunday = monday + timedelta(days=6)
    lines = [
        f"FMHY week in review: {monday:%b} {monday.day} - {sunday:%b} {sunday.day}",
        f"New {len(changes['new'])} · Address changed {len(changes['moved'])}"
        f" · Removed {len(changes['removed'])}",
    ]
    for key, heading in (
        ("starred", "Gained a star"),
        ("unstarred", "Lost their star"),
        ("removed_starred", "Removed starred entries"),
    ):
        if not changes[key]:
            continue
        lines += ["", f"{heading} ({len(changes[key])})"]
        for site in sorted(changes[key], key=lambda s: (s["pages"], s["name"].lower())):
            note = " (new)" if site.get("new") else ""
            lines.append(f"• [{', '.join(site['pages'])}] {site['name']}{note}")
            if key != "removed_starred":
                lines.append(site["url"])
    return "\n".join(lines)


def prepare(monthly_file: str | Path, today: date) -> bool:
    """Store last week's summary; True when it still has to be sent."""
    monday = last_full_week(today)
    state_file = Path(monthly_file).parent / "data" / STATE_FILE
    if state_file.is_file():
        state = json.loads(state_file.read_text(encoding="utf-8"))
        if state["week"] >= monday.isoformat():
            return False
    message = format_summary(week_changes(load_commits(monthly_file), monday), monday)
    state = {"week": monday.isoformat(), "message": message}
    atomic_write_text(
        state_file, json.dumps(state, ensure_ascii=False, indent=1) + "\n"
    )
    return bool(message)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    step = parser.add_mutually_exclusive_group(required=True)
    step.add_argument("--prepare", action="store_true", help="store a due summary")
    step.add_argument("--send", action="store_true", help="post the stored summary")
    arguments = parser.parse_args(argv)
    monthly_file = config.monthly_output_file
    if arguments.prepare:
        due = prepare(monthly_file, datetime.now(timezone.utc).date())
        logger.info("Weekly summary due: %s", due)
        if os.getenv("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                output.write(f"due={str(due).lower()}\n")
        return 0

    token, chat_id = config.telegram_bot_token, config.telegram_chat_id
    if not token or not chat_id:
        logger.info("Telegram is not configured; skipping the weekly summary.")
        return 0
    state_file = Path(monthly_file).parent / "data" / STATE_FILE
    message = json.loads(state_file.read_text(encoding="utf-8"))["message"]
    try:
        send_message(message, token, chat_id)
    except TelegramError as exc:
        logger.error("%s", exc)
        return 1
    logger.info("Sent the weekly summary.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
