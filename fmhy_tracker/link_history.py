"""Build the per-link history that history.html searches.

Replays every stored commit (data/archive/*.json, then the current month) and
tracks which pages list each site, so a line that moves, is reformatted or is
listed twice causes no event. Only real changes do: added, removed, new
address, star gained or lost.

A site is identified by its URL. A new address joins the same history only when
one line kept the site's name and swapped the URL; unclear cases stay separate.
"""

import json
import logging
import re
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from .change_level import is_starred, normalize_url
from .markdown_link import MARKDOWN_LINK, clean_name, listed_sites
from .storage import atomic_write_text

logger = logging.getLogger(__name__)

# FMHY renamed its pages in 2024-2025; old names continue under today's.
PAGE_NAMES = {
    "adblockvpnguide": "privacy",
    "android-iosguide": "mobile",
    "audiopiracyguide": "audio",
    "devtools": "developer-tools",
    "downloadpiracyguide": "downloading",
    "edupiracyguide": "educational",
    "gamingpiracyguide": "gaming",
    "img-tools": "image-tools",
    "linuxguide": "linux-macos",
    "miscguide": "misc",
    "readingpiracyguide": "reading",
    "torrentpiracyguide": "torrenting",
    "unsafesites": "unsafe",
    "videopiracyguide": "video",
}
# Not recommendations: site pages, posts, the warning list (its links are
# evidence, not sites) and the adult page FMHY dropped in 2024.
SKIPPED_PAGES = {
    "feedback",
    "index",
    "nsfwpiracy",
    "posts",
    "sandbox",
    "startpage",
    "unsafe",
}

ADDED, REMOVED, MOVED, STARRED, UNSTARRED = "a", "r", "u", "s", "n"


def page_name(source: str) -> str | None:
    """Today's name of a wiki page, or None when its links are not tracked."""
    name = PAGE_NAMES.get(source, source)
    return None if "/" in name or name in SKIPPED_PAGES else name


def commit_order(commit: dict) -> str:
    """Commits apply in the order they landed, not the order they were written."""
    return commit.get("committed") or commit.get("date", "")


class LinkHistory:
    """Replays commits into sites with dated events."""

    def __init__(self):
        self.sites: list[dict] = []
        self._by_url: dict[str, dict] = {}
        self._lines: dict[str, Counter] = {}
        self._wiki_rows: Counter[tuple[str, str]] = Counter()

    def _state(self, url: str) -> tuple[bool, bool]:
        rows = [row for row, count in self._lines.get(url, {}).items() if count > 0]
        return bool(rows), any(starred for _, _, _, starred in rows)

    def pages(self, site: dict) -> list[str]:
        url = normalize_url(site["url"])
        # Another site may have moved to this address since.
        rows = self._lines.get(url, {}) if self._by_url.get(url) is site else {}
        return sorted({row[0] for row, count in rows.items() if count > 0})

    def mention_pages(self, addresses: set[str]) -> dict[str, set[str]]:
        """Find current links to removed addresses, including extras and wiki pointers."""
        mentions: dict[str, set[str]] = {}
        for (page, line), count in self._wiki_rows.items():
            if count <= 0:
                continue
            for match in MARKDOWN_LINK.finditer(line):
                url = match[2].strip()
                if url.lower().startswith(("http://", "https://")):
                    address = normalize_url(url)
                    if address in addresses:
                        mentions.setdefault(address, set()).add(page)
        return mentions

    def apply(self, commit: dict) -> None:
        changes: list[tuple[str, str, int]] = []
        swaps = []
        for item in commit.get("removed") or []:
            changes.append((item["link"], item.get("source", ""), -1))
        for item in commit.get("added") or []:
            source = item.get("source", "")
            changes.append((item["link"], source, 1))
            previous = item.get("relatedLink")
            if item.get("type") == "updated" and previous:
                old_source = item.get("relatedSource", source)
                changes.append((previous, old_source, -1))
                if page_name(old_source) == page_name(source):
                    swaps.append((previous, item["link"]))

        entries = []
        for link, source, step in changes:
            page = page_name(source)
            if not page:
                continue
            # Keep duplicate lines until their last copy goes away. Only scan
            # for mentions once replay is complete, separately from listings.
            line = link.strip()
            if line.startswith("* "):
                key = (page, line)
                self._wiki_rows[key] += step
                if not self._wiki_rows[key]:
                    del self._wiki_rows[key]
            for name, url, bold in listed_sites(link):
                row = (page, name, url, bold and is_starred(link))
                entries.append((normalize_url(url), row, step))
        before = {url: self._state(url) for url, _, _ in entries}
        latest = {}
        for url, row, step in entries:
            self._lines.setdefault(url, Counter())[row] += step
            if step > 0:
                latest[url] = row
        after = {url: self._state(url) for url in before}

        gone = {url for url in before if before[url][0] and not after[url][0]}
        fresh = {url for url in before if not before[url][0] and after[url][0]}
        moved = self._address_changes(swaps, gone, fresh)

        for old, new in moved.items():
            site = self._by_url[old]
            self._event(site, MOVED, commit, site["url"])
            self._by_url[new] = site
        for url in sorted(gone - set(moved)):
            self._event(self._by_url[url], REMOVED, commit)
        arrived = fresh - set(moved.values())
        # In page order, never set order: that changes per run and would rewrite
        # the whole published file.
        for url in (url for url in latest if url in arrived):
            site = self._by_url.get(url)
            current = normalize_url(site["url"]) if site else url
            # The URL once belonged to a site that is still listed elsewhere.
            if site is None or (current != url and self._state(current)[0]):
                site = {"names": [], "url": "", "events": [], "starred": False}
                self.sites.append(site)
                self._by_url[url] = site
            self._event(site, ADDED, commit)
        for url, row in latest.items():
            if not after[url][0]:
                continue
            site = self._by_url[url]
            site["url"] = row[2]
            if row[1] in site["names"]:
                site["names"].remove(row[1])
            site["names"].append(row[1])
        for url in before:
            site = self._by_url.get(url)
            listed, starred = after[url]
            if site is None or not listed or site["starred"] == starred:
                continue
            # A star on arrival is part of being added, not an event of its own.
            if url not in fresh or url in moved.values():
                self._event(site, STARRED if starred else UNSTARRED, commit)
            site["starred"] = starred

    @staticmethod
    def _event(site: dict, kind: str, commit: dict, old_url: str = "") -> None:
        site["events"].append({"kind": kind, "commit": commit, "old_url": old_url})

    @staticmethod
    def _address_changes(swaps, gone: set, fresh: set) -> dict[str, str]:
        """Old URL -> new URL where one line kept a site's name and swapped its URL."""
        pairs = set()
        for previous, current in swaps:
            old = {s.name.lower(): normalize_url(s.url) for s in listed_sites(previous)}
            new = {s.name.lower(): normalize_url(s.url) for s in listed_sites(current)}
            pairs |= {(old[name], new[name]) for name in old.keys() & new.keys()}
        pairs = {(a, b) for a, b in pairs if a in gone and b in fresh}
        olds = Counter(a for a, _ in pairs)
        news = Counter(b for _, b in pairs)
        return {a: b for a, b in pairs if olds[a] == news[b] == 1}


def drop_brief_removals(events: list[dict]) -> list[dict]:
    """Leave out removals undone within a day: editors cut a line in one commit
    and paste it elsewhere in the next, which is a move, not news."""
    kept = []
    for event in events:
        if event["kind"] == ADDED and kept and kept[-1]["kind"] == REMOVED:
            gap = _landed(event["commit"]) - _landed(kept[-1]["commit"])
            if gap <= timedelta(days=1):
                kept.pop()
                continue
        kept.append(event)
    return kept


def _landed(commit: dict) -> datetime:
    return datetime.fromisoformat(commit_order(commit).replace("Z", "+00:00"))


def load_commits(monthly_file: str | Path) -> list[dict]:
    """Every stored commit once, in landing order (current month wins)."""
    monthly = Path(monthly_file)
    files = sorted((monthly.parent / "data" / "archive").glob("*.json"))
    commits = {}
    for path in [*files, monthly]:
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            # Files are newest first; reverse so equal times keep landing order.
            for commit in reversed(data.get("commits", [])):
                commits[commit["sha"]] = commit
    return sorted(commits.values(), key=commit_order)


# "Removed X as they shut down": the sentence names sites before the reason.
_REASON = re.compile(
    r"^\s*[-*]\s*\**(Removed|Unstarred)\s+(.+?)"
    r"((?:,)?\s+(?:as|since|because|due to|after)\s.+)$",
    re.IGNORECASE,
)
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def post_month(name: str) -> str | None:
    """`sept-2026.md` -> `2026-09`; None for posts that are not monthly."""
    match = re.fullmatch(r"([a-z]+)-(\d{4})\.md", name, re.IGNORECASE)
    if not match or match[1][:3].lower() not in _MONTHS:
        return None
    return f"{match[2]}-{_MONTHS.index(match[1][:3].lower()) + 1:02d}"


def parse_reasons(markdown: str) -> list[dict]:
    """Removal and unstar sentences of one monthly post, as plain text."""
    reasons = []
    for line in markdown.splitlines():
        match = _REASON.match(line)
        if match:
            text = re.sub(r"\s*/\s*\[\d+\]\([^)]*\)", "", line)
            text = clean_name(re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text))
            text = re.sub(r"^[-*]\s*", "", text)
            subject = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", match[2])
            # "Removed X from Live Sports": the section is not a site.
            subject = re.split(r"\s(?:from|in)\s", subject)[0]
            if len(text) > 240:
                text = text[:240].rsplit(" ", 1)[0] + "…"
            reasons.append(
                {
                    "kind": REMOVED if match[1].lower() == "removed" else UNSTARRED,
                    "subject": clean_name(subject),
                    "text": text,
                }
            )
    return reasons


def _month_distance(first: str, second: str) -> int:
    (y1, m1), (y2, m2) = (map(int, value.split("-")[:2]) for value in (first, second))
    return (y1 - y2) * 12 + m1 - m2


def attach_reasons(sites: list[dict], posts: dict[str, dict]) -> int:
    """Give events the reason FMHY's own monthly post states. Never guesses:
    the post must name the site, and cover the month of the event."""
    attached = 0
    for name in sorted(posts):
        month = post_month(name)
        for reason in posts[name]["reasons"]:
            subject = reason["subject"].lower()
            matches = []
            for site in sites:
                if not any(
                    len(n) > 2  # "X" or "4K" would match ordinary words
                    and re.search(rf"(?<!\w){re.escape(n.lower())}(?!\w)", subject)
                    for n in site["names"]
                    if n.lower() in subject
                ):
                    continue
                for event in reversed(site["events"]):
                    if (
                        event["kind"] == reason["kind"]
                        and "reason" not in event
                        and 0 <= _month_distance(month, event["commit"]["date"]) <= 1
                    ):
                        matches.append(event)
                        break
            for event in matches:
                event["reason"] = (reason["text"], name.removesuffix(".md"))
                attached += 1
    return attached


def build_index(commits: list[dict], posts: dict[str, dict]) -> str:
    """Compact JSON for the page, one site per line so Git stores small deltas."""
    history = LinkHistory()
    for commit in commits:
        history.apply(commit)
    for site in history.sites:
        site["events"] = drop_brief_removals(site["events"])
    attached = attach_reasons(history.sites, posts)

    # Number commits by age: a new event must not renumber every older line.
    used = {e["commit"]["sha"] for site in history.sites for e in site["events"]}
    shas = {
        sha: number
        for number, sha in enumerate(c["sha"] for c in commits if c["sha"] in used)
    }
    reasons = {}
    listings = [(site, history.pages(site)) for site in history.sites]
    pages = sorted({p for _, listed in listings for p in listed})
    mentions = history.mention_pages(
        {normalize_url(site["url"]) for site, listed in listings if not listed}
    )
    lines = []
    for site, listed in listings:
        events = []
        for event in site["events"]:
            commit = event["commit"]
            row = [event["kind"], shas[commit["sha"]]]
            if event["old_url"]:
                row.append(event["old_url"])
            elif "reason" in event:
                row.append(reasons.setdefault(event["reason"], len(reasons)))
            events.append(row)
        where = [pages.index(page) for page in listed]
        old_names = site["names"][:-1]
        entry = [site["names"][-1], site["url"], int(site["starred"]), where, events]
        # A different listing may now use this address. Mention-only pages
        # need not be in the listing page table, so store their names directly.
        linked = mentions.get(normalize_url(site["url"])) if not listed else None
        if old_names or linked:
            entry.append(old_names)
        if linked:
            entry.append(sorted(linked))
        lines.append(json.dumps(entry, ensure_ascii=False, separators=(",", ":")))

    by_sha = {commit["sha"]: commit for commit in commits}
    head = {
        "since": commits[0]["date"] if commits else "",
        "pages": pages,
        "commits": [[sha[:10], by_sha[sha]["date"][:10]] for sha in shas],
        "reasons": [list(reason) for reason in reasons],
    }
    logger.info(
        "Link history: %s sites from %s commits, %s stated reasons",
        len(lines),
        len(commits),
        attached,
    )
    body = json.dumps(head, ensure_ascii=False, separators=(",", ":"))[:-1]
    return body + ',"sites":[\n' + ",\n".join(lines) + "\n]}\n"


def write_index(monthly_file: str | Path) -> Path:
    """Rebuild data/link_history.json next to the monthly file."""
    data_dir = Path(monthly_file).parent / "data"
    reasons_file = data_dir / "removal_reasons.json"
    posts = (
        json.loads(reasons_file.read_text(encoding="utf-8"))
        if reasons_file.is_file()
        else {}
    )
    output = data_dir / "link_history.json"
    data_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(output, build_index(load_commits(monthly_file), posts))
    return output
