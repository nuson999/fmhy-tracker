"""Tests for the per-link history, with line shapes from real fmhy/edit commits."""

import json
import subprocess

import pytest

from fmhy_tracker import FMHYTracker
from fmhy_tracker.history_backfill import parse_diff, rebuild
from fmhy_tracker.link_history import (
    LinkHistory,
    attach_reasons,
    build_index,
    load_commits,
    page_name,
    parse_reasons,
    post_month,
)
from fmhy_tracker.markdown_link import listed_sites


def commit(number, added=(), removed=(), day=None, **extra):
    """A commit classified by the tracker, from (page, line) pairs."""
    rows = [
        [{"source": page, "link": line} for page, line in side]
        for side in (added, removed)
    ]
    new, gone = FMHYTracker().categorize_links(*rows)
    return {
        "sha": f"{number:040x}",
        "date": f"{day or f'2026-01-{number:02d}'}T00:00:00Z",
        "message": "",
        "added": new,
        "removed": gone,
        **extra,
    }


def replay(*commits):
    history = LinkHistory()
    for item in commits:
        history.apply(item)
    return history


def kinds(site):
    return "".join(event["kind"] for event in site["events"])


ALPHA = ("video", "* [Alpha](https://alpha.example/) - Movies")


def test_listed_sites_skips_mirrors_extras_and_wiki_pointers():
    line = (
        "* ⭐ **[Alpha](https://a.example)**, [2](https://a2.example), "
        "[Beta](https://b.example) or [Gamma](https://c.example) - TV / "
        "[Discord](https://discord.gg/x) / [Delta](https://d.example)"
    )
    assert [s.name for s in listed_sites(line)] == ["Alpha", "Beta", "Gamma"]
    feature = "* [Alpha](https://a.example) / [Dark Theme](https://t.example)"
    assert [s.name for s in listed_sites(feature)] == ["Alpha"]
    pointer = "* ↪️ **[Anime](https://www.reddit.com/r/FREEMEDIAHECKYEAH/wiki/video)**"
    assert listed_sites(pointer) == []
    assert listed_sites("* **Note** - Use an adblocker.") == []
    assert listed_sites("* [Script](javascript:alert(1))") == []


def test_added_address_change_removed_and_added_again_is_one_history():
    moved = ("video", "* [Alpha](https://alpha.new/) - Movies")
    history = replay(
        commit(1, [ALPHA]),
        commit(5, [moved], [ALPHA]),
        commit(10, [], [moved]),
        commit(15, [moved]),
    )
    (site,) = history.sites
    assert kinds(site) == "aura"
    assert site["events"][1]["old_url"] == "https://alpha.example/"
    assert site["url"] == "https://alpha.new/"


def test_moves_between_pages_and_second_listings_are_not_events():
    other = ("audio", "* ⭐ **[Alpha](http://alpha.example)** - Also music")
    history = replay(
        commit(1, [ALPHA]),
        commit(2, [other]),
        commit(3, [], [ALPHA]),
        commit(4, [], [other]),
    )
    (site,) = history.sites
    assert kinds(site) == "asr"


def test_same_name_on_another_page_stays_a_separate_site():
    history = replay(
        commit(1, [("video", "* [Arc](https://arc.example)")]),
        commit(
            2,
            [("misc", "* [Arc](https://other.example)")],
            [("video", "* [Arc](https://arc.example)")],
        ),
    )
    assert [kinds(site) for site in history.sites] == ["ar", "a"]


def test_star_changes_are_events_but_a_star_on_arrival_is_not():
    starred = ("video", "* ⭐ **[Alpha](https://alpha.example/)** - Movies")
    history = replay(commit(1, [starred]), commit(2, [ALPHA], [starred]))
    assert kinds(history.sites[0]) == "an"


def test_swapping_two_sites_in_one_line_is_not_a_removal():
    """fmhy/edit, December 2026: the second site was read as part of the first."""
    gddp = "**[GDDP](https://gddp.pro/)** / [Discord](https://discord.gg/gddp)"
    ladder = (
        "**[GD Demon Ladder](https://gdladder.com/)** / "
        "[Discord](https://discord.gg/gddl)"
    )
    before = ("gaming-tools", f"* ⭐ {gddp} or {ladder} - Practice")
    after = ("gaming-tools", f"* ⭐ {ladder} or {gddp} - Practice")
    history = replay(commit(1, [before]), commit(2, [after], [before]))
    assert [(s["names"][-1], kinds(s), s["starred"]) for s in history.sites] == [
        ("GDDP", "a", True),
        ("GD Demon Ladder", "a", True),
    ]


def test_only_bold_sites_of_a_starred_line_are_starred():
    line = "* ⭐ **[Alpha](https://a.example)**, **[Beta](https://b.example)** or [C](https://c.example)"
    history = replay(commit(1, [("video", line)]))
    assert [site["starred"] for site in history.sites] == [True, True, False]


def test_reused_address_does_not_show_two_sites_as_listed():
    old = ("video", "* [Alpha](https://one.example)")
    new = ("video", "* [Alpha](https://two.example)")
    reuse = ("video", "* [Beta](https://one.example)")
    history = replay(commit(1, [old]), commit(2, [new], [old]), commit(3, [reuse]))
    assert [(s["names"][-1], history.pages(s)) for s in history.sites] == [
        ("Alpha", ["video"]),
        ("Beta", ["video"]),
    ]


def test_renamed_pages_continue_and_untracked_pages_are_ignored():
    assert page_name("videopiracyguide") == "video"
    assert page_name("unsafe") is page_name("posts/dec-2026") is None


def test_planify_github_address_remains_as_an_extra_link():
    """fmhy/edit f3542c547 moved Planify's GitHub link into its other listing."""
    todo = "* [todo](https://github.com/sioodmy/todo/)"
    app = "* [\u2060Planify](https://useplanify.com/) - Task Manager / To Do App"
    github = "https://github.com/alainm23/planify"
    before = [
        ("linux-macos", f"{todo} or [Planify]({github}) - To-Do Apps"),
        ("linux-macos", app),
    ]
    after = [
        ("linux-macos", f"{todo} - To-Do Apps"),
        ("linux-macos", f"{app} / [GitHub]({github})"),
    ]
    commits = [commit(1, before), commit(2, after, before)]
    sites = {s[1]: s for s in json.loads(build_index(commits, {}))["sites"]}
    assert sites[github][3:] == [[], [["a", 0], ["r", 1]], [], ["linux-macos"]]
    assert sites["https://useplanify.com/"][3:] == [[0], [["a", 0]]]


def test_mentions_follow_current_rows_including_pointers_and_duplicates():
    pointer = "* ↪️ [Alpha](http://alpha.example)"
    first = ("audio", pointer)
    other = ("videopiracyguide", pointer)
    ignored = [("unsafe", pointer), ("posts/jan-2026", pointer)]
    commits = [
        commit(1, [ALPHA]),
        commit(2, [first, first, other, *ignored], [ALPHA]),
        commit(3, [], [first]),
    ]

    def alpha():
        (site,) = json.loads(build_index(commits, {}))["sites"]
        return site

    assert alpha()[6] == ["audio", "video"]
    commits.append(commit(4, [], [("video", pointer)]))
    assert alpha()[6] == ["audio"]
    commits.append(
        commit(5, [("audio", "* ↪️ [Alpha](https://alpha.example/sub)")], [first])
    )
    assert len(alpha()) == 5


def test_address_reused_by_a_listed_site_only_marks_the_removed_history():
    other = ("video", "* [Beta](https://beta.example)")
    moved = ("video", "* [Beta](https://alpha.example/)")
    commits = [
        commit(1, [ALPHA, other]),
        commit(2, [], [ALPHA]),
        commit(3, [moved], [other]),
    ]
    sites = {site[0]: site for site in json.loads(build_index(commits, {}))["sites"]}
    assert sites["Alpha"][3] == []
    assert sites["Alpha"][6] == ["video"]
    assert sites["Beta"][3] == [0]
    assert len(sites["Beta"]) == 5


def test_removal_pasted_back_within_a_day_is_left_out():
    index = json.loads(
        build_index(
            [
                commit(1, [ALPHA]),
                commit(2, [], [ALPHA], day="2026-02-01"),
                commit(3, [ALPHA], day="2026-02-01"),
                commit(4, [], [ALPHA], day="2026-03-01"),
                commit(5, [ALPHA], day="2026-03-09"),
            ],
            {},
        )
    )
    assert [event[0] for event in index["sites"][0][4]] == ["a", "r", "a"]


def test_index_keeps_page_order_so_the_published_file_stays_stable():
    lines = [("video", f"* [S{n}](https://s{n}.example)") for n in range(40)]
    index = build_index([commit(1, lines)], {})
    assert [s[0] for s in json.loads(index)["sites"]] == [f"S{n}" for n in range(40)]
    assert index.count("\n") > 40  # one site per line


def test_reasons_come_only_from_a_post_naming_the_site_in_that_month():
    post = (
        "- Removed Alpha from Live Sports as they've [shut down](https://x.y) / "
        "[2](https://z.y).\n"
        "- Removed Beta.\n"
        "- Unstarred Gamma as it's slow.\n"
    )
    reasons = parse_reasons(post)
    assert [(r["kind"], r["subject"], r["text"]) for r in reasons] == [
        ("r", "Alpha", "Removed Alpha from Live Sports as they've shut down."),
        ("n", "Gamma", "Unstarred Gamma as it's slow."),
    ]
    sports = ("video", "* [Live Sports](https://ls.example)")
    history = replay(commit(1, [ALPHA, sports]), commit(2, [], [ALPHA, sports]))
    alpha, live = history.sites
    assert attach_reasons(history.sites, {"dec-2025.md": {"reasons": reasons}}) == 0
    assert attach_reasons(history.sites, {"jan-2026.md": {"reasons": reasons}}) == 1
    assert alpha["events"][-1]["reason"][1] == "jan-2026"
    assert "reason" not in live["events"][-1]


@pytest.mark.parametrize(
    ("name", "month"),
    [
        ("sept-2026.md", "2026-09"),
        ("Nov-2025.md", "2025-11"),
        ("march-2024.md", "2024-03"),
        ("FCC.md", None),
        ("changelog-sites.md", None),
    ],
)
def test_post_month_reads_every_naming_style(name, month):
    assert post_month(name) == month


def test_commits_replay_in_landing_order(tmp_path):
    archive = tmp_path / "data" / "archive"
    archive.mkdir(parents=True)
    late = commit(1, [], [ALPHA], day="2025-12-01", committed="2026-01-09T00:00:00Z")
    first = commit(2, [ALPHA], day="2026-01-02")
    (archive / "2025-12.json").write_text(json.dumps({"commits": [late]}))
    monthly = tmp_path / "monthly_commits.json"
    monthly.write_text(json.dumps({"commits": [first]}))
    assert kinds(replay(*load_commits(monthly)).sites[0]) == "ar"


def test_parse_diff_reads_hunks_only_and_follows_deleted_files():
    diff = (
        "diff --git a/docs/video.md b/docs/video.md\n--- a/docs/video.md\n"
        "+++ b/docs/video.md\n@@ -1 +1,2 @@\n-* [A](https://a.example)\n"
        "+  * [B](https://b.example)\n+plain text\n"
        "diff --git a/docs/old.md b/docs/old.md\n--- a/docs/old.md\n"
        "+++ /dev/null\n@@ -1 +0,0 @@\n-* [C](https://c.example)\n"
        "diff --git a/docs/x.js b/docs/x.js\n--- a/docs/x.js\n+++ b/docs/x.js\n"
        "@@ -1 +1 @@\n-* [D](https://d.example)\n"
    )
    added, removed = parse_diff(diff)
    assert added == [{"link": "* [B](https://b.example)", "source": "video"}]
    assert [row["source"] for row in removed] == ["video", "old"]


def test_rebuild_from_a_clone_follows_renames(tmp_path, monkeypatch):
    clone = tmp_path / "wiki"
    (clone / "docs" / "posts").mkdir(parents=True)

    def git(*arguments, date="2025-01-05T00:00:00Z"):
        monkeypatch.setenv("GIT_AUTHOR_DATE", date)
        monkeypatch.setenv("GIT_COMMITTER_DATE", date)
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run(
            ["git", "-C", str(clone), *identity, *arguments],
            check=True,
            capture_output=True,
        )

    lines = "".join(f"* [Site{n}](https://s{n}.example)\n" for n in range(9))
    page = clone / "docs" / "videopiracyguide.md"
    page.write_text(lines, encoding="utf-8")
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "start")
    git("mv", "docs/videopiracyguide.md", "docs/video.md")
    (clone / "docs" / "posts" / "feb-2025.md").write_text(
        "- Removed Site8 as it died.\n"
    )
    text = lines.replace("* [Site8](https://s8.example)\n", "")
    (clone / "docs" / "video.md").write_text(text, encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "rename", date="2025-02-05T00:00:00Z")

    monthly = tmp_path / "out" / "monthly_commits.json"
    monthly.parent.mkdir()
    rebuild(str(clone), str(monthly), FMHYTracker())

    names = sorted(p.name for p in (monthly.parent / "data" / "archive").iterdir())
    assert names == ["2025-01.json", "2025-02.json"]
    posts = json.loads((monthly.parent / "data" / "removal_reasons.json").read_text())
    index = json.loads(build_index(load_commits(monthly), posts))
    events = {site[0]: "".join(e[0] for e in site[4]) for site in index["sites"]}
    assert events == {**{f"Site{n}": "a" for n in range(8)}, "Site8": "ar"}
    assert index["reasons"] == [["Removed Site8 as it died.", "feb-2025"]]
