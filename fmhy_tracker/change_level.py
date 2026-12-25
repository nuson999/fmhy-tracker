"""How much an updated line matters: the one definition every output shares.

- major: the main URL changed, or the line gained or lost its star.
- minor: only secondary links or the description changed.
- cosmetic: the visible text and every URL are the same (moved line, spacing, bold).

New and removed links are always major, so only updated items carry a `level`.
"""

import re

STAR_TOKENS = ("⭐", "🌟")
_URL = re.compile(r"\]\(([^)]+)\)")
# Whitespace, bold/list asterisks, and the zero-width characters FMHY puts in titles.
_FORMATTING = re.compile(r"[\s*\u200b-\u200d\u2060\ufeff]")


def is_starred(link: str) -> bool:
    return any(star in link for star in STAR_TOKENS)


def normalize_url(url: str) -> str:
    """The form used to compare addresses: no scheme, no trailing slash."""
    return re.sub(r"^https?://", "", url.strip(), flags=re.IGNORECASE).rstrip("/")


def _main_url(link: str) -> str:
    match = _URL.search(link)
    return normalize_url(match.group(1)) if match else ""


def change_level(link: str, previous: str) -> str:
    """Classify an updated line as "major", "minor" or "cosmetic"."""
    if is_starred(link) != is_starred(previous):
        return "major"
    if _main_url(link) != _main_url(previous):
        return "major"
    if _FORMATTING.sub("", link) == _FORMATTING.sub("", previous):
        return "cosmetic"
    return "minor"


def item_level(item: dict) -> str:
    """Level of a stored change; computed for data saved before levels existed."""
    if item.get("type") != "updated" or not item.get("relatedLink"):
        return "major"
    return item.get("level") or change_level(item.get("link", ""), item["relatedLink"])


def with_levels(commits: list[dict]) -> list[dict]:
    """Copy commits, adding `level` to updated items that lack it."""
    return [
        {
            **commit,
            "added": [
                {**item, "level": item_level(item)}
                if item.get("type") == "updated"
                else item
                for item in commit["added"]
            ],
        }
        if commit.get("added")
        else commit
        for commit in commits
    ]
