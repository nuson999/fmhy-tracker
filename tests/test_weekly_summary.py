"""Tests for the weekly Telegram summary."""

import json
from datetime import date
from unittest.mock import patch

import pytest

from fmhy_tracker import weekly_summary
from fmhy_tracker.telegram_notifier import TelegramError
from fmhy_tracker.weekly_summary import format_summary, last_full_week, week_changes

from .test_link_history import commit

MONDAY = date(2026, 12, 14)


def line(name, starred=False, url=None):
    link = f"[{name}]({url or f'https://{name.lower()}.example'})"
    return ("video", f"* ⭐ **{link}**" if starred else f"* {link}")


def names(sites):
    return [site["name"] for site in sites]


@pytest.mark.parametrize(
    ("today", "monday"),
    [
        (date(2026, 12, 20), date(2026, 12, 7)),  # Sunday: the week is not over
        (date(2026, 12, 21), MONDAY),
        (date(2026, 12, 27), MONDAY),
        (date(2027, 1, 1), date(2026, 12, 21)),
    ],
)
def test_last_full_week(today, monday):
    assert last_full_week(today) == monday


def week():
    old = [line("Gone", True), line("Plain"), line("Fades", True), line("Rises")]
    return [
        commit(1, [*old, line("Moves")], day="2026-12-01"),
        commit(2, [line("Fresh", True), line("Brief", True)], day="2026-12-14"),
        commit(3, [], [line("Brief", True), line("Gone", True)], day="2026-12-16"),
        commit(4, [line("Fades")], [line("Fades", True)], day="2026-12-17"),
        commit(5, [line("Rises", True)], [line("Rises")], day="2026-12-17"),
        commit(
            6,
            [line("Moves", url="https://new.example")],
            [line("Moves")],
            day="2026-12-18",
        ),
        commit(7, [], [line("Plain")], day="2026-12-20"),
        commit(8, [line("Later")], day="2026-12-21"),
    ]


def test_week_changes_are_net_of_what_was_undone_within_the_week():
    changes = week_changes(week(), MONDAY)
    assert {key: names(sites) for key, sites in changes.items()} == {
        "new": ["Fresh"],
        "moved": ["Moves"],
        "removed": ["Gone", "Plain"],
        "starred": ["Rises", "Fresh"],
        "unstarred": ["Fades"],
        "removed_starred": ["Gone"],
    }


def test_message_has_one_url_per_entry_and_none_for_removed_sites():
    message = format_summary(week_changes(week(), MONDAY), MONDAY)
    assert message.startswith(
        "FMHY week in review: Dec 14 - Dec 20\nNew 1 · Address changed 1 · Removed 2\n"
    )
    assert "• [video] Fresh (new)\nhttps://fresh.example" in message
    assert message.endswith("Removed starred entries (1)\n• [video] Gone")
    assert "gone.example" not in message
    assert "fmhy-tracker" not in message
    assert format_summary(week_changes(week(), date(2026, 11, 2)), MONDAY) == ""


def test_a_week_is_reported_once(tmp_path):
    monthly = tmp_path / "monthly_commits.json"
    (tmp_path / "data").mkdir()
    monthly.write_text(json.dumps({"commits": week()}), encoding="utf-8")
    assert weekly_summary.prepare(monthly, date(2026, 12, 22)) is True
    assert weekly_summary.prepare(monthly, date(2026, 12, 23)) is False
    assert weekly_summary.prepare(monthly, date(2026, 12, 28)) is True


def test_send_posts_the_stored_message_and_reports_failure(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    state = {"week": "2026-12-14", "message": "hello"}
    (tmp_path / "data" / "weekly_summary.json").write_text(json.dumps(state))
    settings = weekly_summary.config
    monkeypatch.setattr(settings, "monthly_output_file", str(tmp_path / "m.json"))
    monkeypatch.setattr(settings, "telegram_bot_token", "")
    monkeypatch.setattr(settings, "telegram_chat_id", "")
    with patch.object(weekly_summary, "send_message") as send:
        assert weekly_summary.main(["--send"]) == 0
        send.assert_not_called()
        monkeypatch.setattr(settings, "telegram_bot_token", "test-token")
        monkeypatch.setattr(settings, "telegram_chat_id", "@test")
        assert weekly_summary.main(["--send"]) == 0
        send.assert_called_once_with("hello", "test-token", "@test")
        send.side_effect = TelegramError("no")
        assert weekly_summary.main(["--send"]) == 1
