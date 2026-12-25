"""Which updates count as major, minor or cosmetic. Lines are real FMHY updates (2026-12)."""

import pytest

from fmhy_tracker.change_level import change_level, item_level, with_levels
from fmhy_tracker.tracker import FMHYTracker

SIST2 = "* [sist2](https://github.com/simon987/sist2) - Simple Incremental Search Tool"
DEEPSEEK = (
    "* ⭐ **[DeepSeek](https://chat.deepseek.com/)** - DeepSeek V4.1 Flash 1017 / "
    "Sign-Up"
)
PROSE = "* [\u2060Prose](https://prose.org/) - XMPP Client / Windows, macOS, Web"
ANIXO = (
    "* ⭐ **[\u2060AniXo](https://anixo.live/)**, [2](https://anixo.cfd/) - "
    "Sub / Dub / Auto-Next"
)


@pytest.mark.parametrize(
    ("previous", "current", "level"),
    [
        (SIST2, SIST2.replace("simon987", "sist2app"), "major"),
        (DEEPSEEK, DEEPSEEK.replace("⭐ ", "").replace("**", ""), "major"),
        (ANIXO, ANIXO + " / [Discord](https://discord.gg/example)", "minor"),
        (DEEPSEEK, DEEPSEEK.replace("Flash 1017", "Flash"), "minor"),
        (SIST2, SIST2.replace("https://", "http://"), "minor"),
        (PROSE, PROSE, "cosmetic"),
        (PROSE, PROSE.replace("\u2060", "") + " ", "cosmetic"),
    ],
    ids=["url", "star", "extra-link", "text", "scheme", "moved", "spacing"],
)
def test_change_level(previous, current, level):
    assert change_level(current, previous) == level


def test_tracker_stores_the_level_on_updates_only():
    added = [{"link": PROSE, "source": "a"}, {"link": SIST2, "source": "a"}]
    cat_added, _ = FMHYTracker().categorize_links(
        added, [{"link": PROSE, "source": "a"}]
    )
    assert [item.get("level") for item in cat_added] == ["cosmetic", None]


def test_levels_are_filled_for_older_data_without_changing_it():
    item = {"type": "updated", "link": ANIXO + " / x", "relatedLink": ANIXO}
    commits = [{"sha": "a", "added": [item], "removed": []}, {"sha": "b"}]
    assert with_levels(commits)[0]["added"][0]["level"] == "minor"
    assert "level" not in item
    # Nothing to compare with: show it rather than hide it.
    assert item_level({"type": "updated", "link": ANIXO}) == "major"
