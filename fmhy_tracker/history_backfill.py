"""Rebuild data/archive/ from a local clone of the wiki (run by hand, rarely).

    git clone --bare --single-branch https://github.com/fmhy/edit.git <dir>
    python -m fmhy_tracker.history_backfill <dir>

A clone is complete, while GitHub's API leaves out large patches. Rows go through
the tracker's own classifier, so archives and daily runs agree.
"""

import argparse
import json
import logging
import subprocess
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from .link_history import post_month, parse_reasons
from .storage import atomic_write_text
from .tracker import FMHYTracker

logger = logging.getLogger(__name__)


def _git(clone: str, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", clone, "-c", "core.quotepath=off", *arguments],
        capture_output=True,
        check=True,
    )
    return result.stdout.decode("utf-8", "replace")


def _utc(timestamp: str) -> str:
    moment = datetime.fromtimestamp(int(timestamp), timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_diff(diff: str, folder: str = "docs/") -> tuple[list[dict], list[dict]]:
    """Added and removed list lines of a commit, as the tracker reads them."""
    added, removed = [], []
    source = old = None
    in_hunk = False
    for line in diff.split("\n"):
        if line.startswith("diff --git "):
            in_hunk, source = False, None
        elif line.startswith("@@"):
            in_hunk = True
        elif not in_hunk and line.startswith("--- "):
            old = line[4:].strip()
        elif not in_hunk and line.startswith("+++ "):
            new = line[4:].strip()
            path = (old if new == "/dev/null" else new).strip('"')[2:]
            if path.startswith(folder) and path.endswith(".md"):
                source = path.removeprefix(folder).removesuffix(".md")
        elif in_hunk and source and line[:1] in ("+", "-"):
            text = line[1:].strip()
            if text.startswith("* "):
                rows = added if line[0] == "+" else removed
                rows.append({"link": text, "source": source})
    return added, removed


def read_commits(clone: str, tracker: FMHYTracker) -> list[dict]:
    log = _git(
        clone,
        "log",
        "--reverse",
        "--patch",
        "--find-renames",
        "--unified=0",
        "--no-color",
        "--format=%x01%H%x02%at%x02%ct%x02%B%x03",
        "HEAD",
        "--",
        tracker.folder_path,
    )
    commits = []
    for part in log.split("\x01")[1:]:
        head, _, diff = part.partition("\x03")
        sha, authored, committed, message = head.split("\x02")
        added, removed = tracker.categorize_links(
            *parse_diff(diff, tracker.folder_path)
        )
        commit = {
            "sha": sha,
            "date": _utc(authored),
            "message": message.strip(),
            "added": added,
            "removed": removed,
            "isMonthlyHistorical": True,
        }
        if committed != authored:
            commit["committed"] = _utc(committed)
        commits.append(commit)
    return commits


def rebuild(clone: str, output_file: str, tracker: FMHYTracker = None) -> None:
    """Write every month's archive, the current month and FMHY's stated reasons."""
    tracker = tracker or FMHYTracker()
    now = datetime.now(timezone.utc)
    months = defaultdict(list)
    for commit in read_commits(clone, tracker):
        months[commit["date"][:7]].append(commit)
    current = now.strftime("%Y-%m")
    stored = tracker.load_existing_monthly_data(output_file)
    if stored.get("month") == current:
        rebuilt = {commit["sha"] for commit in months[current]}
        months[current] += [
            commit for commit in stored["commits"] if commit["sha"] not in rebuilt
        ]
    for month, commits in months.items():
        archive = tracker.archive_path(output_file, month)
        archive.parent.mkdir(parents=True, exist_ok=True)
        target = output_file if month == current else str(archive)
        tracker._write_monthly_data(target, month, commits, now, len(commits))

    posts = {}
    listing = _git(clone, "ls-tree", "HEAD", f"{tracker.folder_path}posts/")
    for line in listing.splitlines():
        details, path = line.split("\t")
        name = path.rsplit("/", 1)[-1]
        if post_month(name):
            text = _git(clone, "show", f"HEAD:{path}")
            posts[name] = {"sha": details.split()[2], "reasons": parse_reasons(text)}
    atomic_write_text(
        Path(output_file).parent / "data" / "removal_reasons.json",
        json.dumps(posts, ensure_ascii=False, indent=1) + "\n",
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("clone", help="Path to a clone of the wiki repository")
    arguments = parser.parse_args()
    tracker = FMHYTracker()
    rebuild(arguments.clone, tracker.config.monthly_output_file, tracker)
    tracker.generate_link_history()


if __name__ == "__main__":
    main()
