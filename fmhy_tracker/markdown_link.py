"""Read names and URLs out of one FMHY wiki line."""

import re
from typing import NamedTuple

from .change_level import STAR_TOKENS

MARKDOWN_LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_INVISIBLE = re.compile(r"[\u200b-\u200d\u2060\ufeff]")
# Labels of extra links to the same site, not sites of their own.
_EXTRA_LABEL = re.compile(
    r"\d+|discord|telegram|github|gitlab|source code|subreddit|reddit|notes?|guides?|"
    r"mirrors?|status|x|matrix|docs|wiki|forum|android|ios|windows|mac|macos|linux|"
    r"extension|firefox|chrome|web ?app|web|app|apk|alt|backups?|proxy|proxies|clones?",
    re.IGNORECASE,
)
# "↪️" lines and wiki URLs only point to another section of the wiki.
_WIKI_POINTER = re.compile(r"freemediaheckyeah/wiki|//(?:www\.)?fmhy\.net", re.I)


def clean_name(text: str) -> str:
    """Drop bold markers, invisible characters and extra spaces."""
    return " ".join(_INVISIBLE.sub("", text.replace("**", "")).split())


def parse_markdown_link(markdown_link: str) -> dict[str, str]:
    """Extract the display name, main URL and description from one FMHY line.

    Only the main (first) link keeps its URL. Every other link in the line,
    such as mirrors, GitHub or Discord, is reduced to its label (owner's
    choice: one URL per entry). A bold plain-text name such as
    `**Electron Tools** - [App Store](...)` names the entry instead of the
    first link's label.
    """
    text = re.sub(r"^\*\s*", "", markdown_link.strip())
    text = re.sub(rf"^(?:{'|'.join(STAR_TOKENS)})\s*", "", text)
    bold_name = re.match(r"\*\*([^*\[\]]+)\*\*", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)

    match = MARKDOWN_LINK.search(text)
    if not match:
        return {"name": text, "url": "", "description": ""}

    description = MARKDOWN_LINK.sub(r"\1", text[match.end() :].strip())
    description = re.sub(r"^[-/,]\s*", "", description)
    description = " ".join(description.split()).replace(" /", " |")
    name = bold_name.group(1) if bold_name else match.group(1)
    return {
        "name": name.strip(),
        "url": match.group(2).strip(),
        "description": description,
    }


class ListedSite(NamedTuple):
    name: str
    url: str
    # In a starred line, FMHY sets the sites the star is for in bold.
    bold: bool


def listed_sites(line: str) -> list[ListedSite]:
    """The sites a line lists, main one first.

    `[A](..), [2](..) / [Discord](..) or [B](..) / [GitHub](..) - text` lists A
    and B. Numbered mirrors and extras such as Discord belong to the site before
    them. The list ends at " - ", or at a " / " that starts anything else.
    """
    if "↪" in line:
        return []
    main = parse_markdown_link(line)
    name = clean_name(main["name"])
    if (
        not re.match(r"https?://", main["url"], re.I)
        or _WIKI_POINTER.search(main["url"])
        or name.lower() in ("note", "notes")
    ):
        return []
    sites = [ListedSite(name, main["url"], True)]
    end = 0
    for index, match in enumerate(MARKDOWN_LINK.finditer(line)):
        between = line[end : match.start()]
        label, url = clean_name(match.group(1)), match.group(2).strip()
        extra = bool(_EXTRA_LABEL.fullmatch(label))
        if (index or match.start() > 60) and (
            re.search(r"\s[-|]\s", between)
            or (not extra and re.search(r"\s/\s", between))
        ):
            break
        end = match.end()
        if (
            index
            and not extra
            and re.match(r"https?://", url, re.I)
            and not _WIKI_POINTER.search(url)
        ):
            bold = line.count("**", 0, match.start()) % 2 == 1
            sites.append(ListedSite(label, url, bold))
    return sites
