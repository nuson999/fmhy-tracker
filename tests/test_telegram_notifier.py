"""Telegram notifier: starred-link selection, formatting, and token safety."""

import json
from pathlib import Path

import pytest
import requests

from fmhy_tracker import telegram_notifier as tn

ROOT = Path(__file__).resolve().parent.parent
FAKE_TOKEN = "123456:TEST-not-a-real-token"

# Real lines from data/history.
EMAILNATOR = (
    "* ⭐ **[Emailnator](https://emailnator.com/)** - "
    "Gmail / Forever / 1 Day / 6 Domains"
)
WINDHAWK = (
    "* ⭐ **[Windhawk](https://windhawk.net/)**, [MajorGeeks Windows Tweaks]"
    "(https://www.majorgeeks.com/files/details/majorgeeks_registry_tweaks.html) "
    "or [Winaero](https://winaero.com/) / [2](https://winaerotweaker.com/) - "
    "System Tweaking Tools"
)


def _data():
    return {
        "commits": [
            {
                "isHistorical": False,
                "added": [
                    {"link": EMAILNATOR, "source": "internet-tools", "type": "new"},
                    {
                        "link": "* [Plain](https://p.example)",
                        "source": "x",
                        "type": "new",
                    },
                    {"link": WINDHAWK, "source": "system-tools", "type": "updated"},
                ],
                "removed": [
                    {"link": WINDHAWK, "source": "system-tools", "type": "removed"},
                ],
            },
            {
                "isHistorical": True,
                "added": [{"link": EMAILNATOR, "source": "old", "type": "new"}],
            },
        ]
    }


class FakeResponse:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = body if body is not None else {"ok": True}

    def json(self):
        return self._body


class FakeSession:
    def __init__(self, response=None, exc=None):
        self.calls = []
        self.response = response or FakeResponse()
        self.exc = exc

    def post(self, url, data, timeout):
        self.calls.append((url, data))
        if self.exc:
            raise self.exc
        return self.response


def test_collects_only_this_runs_starred_links():
    changes = tn.collect_starred_link_changes(_data())
    assert [(c["change_type"], c["source"]) for c in changes] == [
        ("new", "internet-tools"),
        ("updated", "system-tools"),
        ("removed", "system-tools"),
    ]


def test_parse_real_link_keeps_name_url_description():
    parsed = tn.parse_markdown_link(EMAILNATOR)
    assert parsed == {
        "name": "Emailnator",
        "url": "https://emailnator.com/",
        "description": "Gmail | Forever | 1 Day | 6 Domains",
    }


def test_message_groups_changes():
    message = tn.format_notification_message(tn.collect_starred_link_changes(_data()))
    # Counts for all three kinds come first.
    assert message.splitlines()[1] == "New 1 · Updated 1 · Removed 1"
    # A kind with no changes still shows its zero.
    removed_only = [
        c
        for c in tn.collect_starred_link_changes(_data())
        if c["change_type"] == "removed"
    ]
    summary = tn.format_notification_message(removed_only).splitlines()[1]
    assert summary == "New 0 · Updated 0 · Removed 1"
    # A blank line separates each heading from its first item.
    assert "New starred links (1)\n\n1. [" in message
    assert "New starred links (1)" in message
    assert "Removed starred links (1)" in message
    assert "https://windhawk.net/" in message


def test_split_message_respects_limit():
    chunks = tn.split_message("\n".join(["x" * 50] * 10), limit=120)
    assert all(len(c) <= 120 for c in chunks)
    assert "".join(chunks).replace("\n", "") == "x" * 500


def test_skips_without_secrets(tmp_path):
    data_file = tmp_path / "d.json"
    data_file.write_text(json.dumps(_data()), encoding="utf-8")
    session = FakeSession()
    assert not tn.notify_starred_links(str(data_file), "", "1", session)
    assert not tn.notify_starred_links(str(data_file), FAKE_TOKEN, "", session)
    assert session.calls == []


def test_sends_one_message_when_starred_changes_exist(tmp_path):
    data_file = tmp_path / "d.json"
    data_file.write_text(json.dumps(_data()), encoding="utf-8")
    session = FakeSession()
    assert tn.notify_starred_links(str(data_file), FAKE_TOKEN, "42", session)
    assert len(session.calls) == 1
    assert session.calls[0][1]["chat_id"] == "42"


@pytest.mark.parametrize(
    "session",
    [
        FakeSession(
            exc=requests.ConnectionError(
                f"Max retries exceeded with url: /bot{FAKE_TOKEN}/sendMessage"
            )
        ),
        FakeSession(
            response=FakeResponse(
                401, {"ok": False, "description": f"Unauthorized {FAKE_TOKEN}"}
            )
        ),
    ],
)
def test_errors_never_contain_the_token(session):
    with pytest.raises(tn.TelegramError) as info:
        tn.send_message("hi", FAKE_TOKEN, "42", session)
    assert FAKE_TOKEN not in str(info.value)
    assert info.value.__cause__ is None
    assert info.value.__context__ is None or info.value.__suppress_context__


def test_no_telegram_secret_is_committed():
    """Telegram secrets live in Actions secrets, never in tracked files."""
    token_pattern = __import__("re").compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b")
    for path in ROOT.glob("**/*"):
        if not path.is_file() or path.suffix not in {".py", ".yml", ".md", ".toml"}:
            continue
        if any(p in {"venv", ".venv", ".git", "node_modules"} for p in path.parts):
            continue
        assert not token_pattern.search(
            path.read_text(encoding="utf-8", errors="ignore")
        ), path


def test_workflow_notifies_after_publish_from_secrets_without_failing_run():
    workflow = (ROOT / ".github" / "workflows" / "monitor.yml").read_text(
        encoding="utf-8"
    )
    step = workflow.index("- name: Send Telegram notification")
    assert workflow.index("- name: Commit and push last commit SHA") < step
    notify = workflow[step:]
    assert "continue-on-error: true" in notify
    assert "TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}" in notify
    assert "TELEGRAM_CHAT_ID: ${{ secrets.TELEGRAM_CHAT_ID }}" in notify


# Real line from data/history; FMHY also marks top picks with 🌟.
KOTOPLAY = (
    "* 🌟 **[KotoPlay](https://kotoplay.to/)** or [Anisuge](https://animesuge.cz/) "
    "- Sub / Dub / Auto-Next"
)


def test_glowing_star_links_count_as_starred():
    data = {
        "commits": [
            {
                "isHistorical": False,
                "added": [{"link": KOTOPLAY, "source": "video", "type": "new"}],
            }
        ]
    }
    changes = tn.collect_starred_link_changes(data)
    assert [c["source"] for c in changes] == ["video"]
    parsed = tn.parse_markdown_link(KOTOPLAY)
    assert parsed["name"] == "KotoPlay"
    assert parsed["url"] == "https://kotoplay.to/"


# Real updates from data/history: one gains its star, one changes its main URL,
# one only edits its description.
GOOGLE_AI_STUDIO = {
    "link": "* ⭐ **[Google AI Studio](https://aistudio.google.com/app/prompts/new_chat)**"
    " - Gemini 4 Hydrogen / Google Sign-Up",
    "relatedLink": "* [Google AI Studio](https://aistudio.google.com/app/apps)"
    " - Gemini 4 Hydrogen / Gemini 3.8 Flash / Google Sign-Up",
    "source": "ai",
    "type": "updated",
}
WEALTH = {
    "link": "* ⭐ **[Wealth Shown to Scale](https://wealth-inequality.sucks.lt/)**"
    " - Global Wealth Inequality Visualization",
    "relatedLink": "* ⭐ **[Wealth Shown to Scale](https://litekin.github.io/pixel-wealth/)**"
    " - Global Wealth Inequality Visualization",
    "source": "educational",
    "type": "updated",
}
QWEN = {
    "link": "* ⭐ **[Qwen Studio](https://chat.qwen.ai/)** - Qwen4 Max / No Sign-Up",
    "relatedLink": "* ⭐ **[Qwen Studio](https://chat.qwen.ai/)**"
    " - Qwen4 Max Preview / Qwen3.8 Max / No Sign-Up",
    "source": "ai",
    "type": "updated",
}
UNSTARRED = {
    "link": "* [Qwen Studio](https://chat.qwen.ai/) - Qwen4 Max",
    "relatedLink": QWEN["link"],
    "source": "ai",
    "type": "updated",
}
PLAIN_UPDATE = {
    "link": "* [Plain](https://p.example/new)",
    "relatedLink": "* [Plain](https://p.example/old)",
    "source": "x",
    "type": "updated",
}


def _updates():
    return {
        "commits": [
            {
                "isHistorical": False,
                "added": [GOOGLE_AI_STUDIO, WEALTH, QWEN, UNSTARRED, PLAIN_UPDATE],
            }
        ]
    }


def test_updated_links_count_when_starred_before_or_after():
    changes = tn.collect_starred_link_changes(_updates())
    # QWEN only edits its description, so it stays out of the channel.
    assert [c["link"] for c in changes] == [
        GOOGLE_AI_STUDIO["link"],
        WEALTH["link"],
        UNSTARRED["link"],
    ]
    assert changes[0]["previous_link"] == GOOGLE_AI_STUDIO["relatedLink"]


def test_updated_message_shows_star_changes_and_old_url():
    message = tn.format_notification_message(
        tn.collect_starred_link_changes(_updates())
    )
    assert "Updated starred links (3)" in message
    assert "1. [ai] Google AI Studio (now starred)" in message
    assert "Was: https://aistudio.google.com/app/apps" in message
    assert "Was: https://litekin.github.io/pixel-wealth/" in message
    assert "3. [ai] Qwen Studio (no longer starred)" in message
    # Same URL: no "Was" line for the link that only lost its star.
    assert message.count("Was: ") == 2
    assert "Plain" not in message


# Real updated lines from fmhy_data.json (2026-12) with several secondary links.
WAY2MOVIES = (
    "* ⭐ **[Way2Movies](https://beta.way2movies.live/)**, [2](https://way2movies.live/), "
    "[3](httpsld.way2movies.vip), [4](httpsway2movies.vip) - 4K / Dual Audio / "
    "External Subs / Ad-Toggle / [Telegram](https://t.me/Way2MoviesFun) / "
    "[Discord](https://discord.gg/mH4zsaAmv7)"
)
ELECTRON_TOOLS = (
    "* ⭐ **Electron Tools** - [App Store](https://www.electronjs.org/) / "
    "[Debugger](https://github.com/pd4d10/debugtron) / "
    "[Builder](https://www.electron.build/)"
)
PIHOLE_TOOLS = (
    "* ⭐ **Pi-Hole Tools** - [Filters](https://github.com/zachlagden/Pi-hole-Optimized-Blocklists)"
    " / [DNS Resolver](https://www.nlnetlabs.nl/projects/unbound/) / "
    "[Tray App](https://github.com/PinchToDebug/Pihole-Tray/) / "
    "[Android Server](https://github.com/DesktopECHO/Pi-hole-for-Android) (root) / "
    "Windows, Android"
)


def test_only_the_main_link_keeps_its_url():
    # Owner's choice: mirrors, Telegram, Discord etc. become plain labels.
    assert tn.parse_markdown_link(WAY2MOVIES) == {
        "name": "Way2Movies",
        "url": "https://beta.way2movies.live/",
        "description": "2, 3, 4 - 4K | Dual Audio | External Subs | Ad-Toggle"
        " | Telegram | Discord",
    }
    assert tn.parse_markdown_link(PIHOLE_TOOLS)["description"] == (
        "DNS Resolver | Tray App | Android Server (root) | Windows, Android"
    )


def test_bold_plain_name_names_the_entry():
    assert tn.parse_markdown_link(ELECTRON_TOOLS) == {
        "name": "Electron Tools",
        "url": "https://www.electronjs.org/",
        "description": "Debugger | Builder",
    }
    assert tn.parse_markdown_link(PIHOLE_TOOLS)["name"] == "Pi-Hole Tools"


def test_message_has_one_url_per_entry():
    data = {
        "commits": [
            {
                "isHistorical": False,
                "added": [
                    {"link": line, "source": "video", "type": "new"}
                    for line in (WAY2MOVIES, ELECTRON_TOOLS, PIHOLE_TOOLS, WINDHAWK)
                ],
            }
        ]
    }
    message = tn.format_notification_message(tn.collect_starred_link_changes(data))
    urls = [word for word in message.split() if "://" in word]
    assert urls == [
        "https://beta.way2movies.live/",
        "https://www.electronjs.org/",
        "https://github.com/zachlagden/Pi-hole-Optimized-Blocklists",
        "https://windhawk.net/",
    ]


def test_test_message_requires_secrets_and_sends():
    with pytest.raises(tn.TelegramError, match="not set"):
        tn.send_test_message("", "42", FakeSession())
    session = FakeSession()
    tn.send_test_message(FAKE_TOKEN, "42", session)
    assert len(session.calls) == 1
    assert "test message" in session.calls[0][1]["text"]


def test_messages_omit_the_dashboard_url():
    # Owner's choice: Telegram posts carry only the changed links.
    dashboard = tn.config.rss_link
    message = tn.format_notification_message(
        tn.collect_starred_link_changes(_updates())
    )
    assert dashboard not in message
    session = FakeSession()
    tn.send_test_message(FAKE_TOKEN, "42", session)
    assert dashboard not in session.calls[0][1]["text"]


def test_test_flag_returns_failure_when_telegram_rejects(monkeypatch):
    def reject(*args, **kwargs):
        raise tn.TelegramError("Telegram API error (HTTP 401): Unauthorized")

    monkeypatch.setattr(tn, "send_test_message", reject)
    assert tn.main(["--test"]) == 1


def test_workflow_offers_test_message_checkbox_that_can_fail_the_run():
    workflow = (ROOT / ".github" / "workflows" / "monitor.yml").read_text(
        encoding="utf-8"
    )
    assert "      telegram_test:\n" in workflow
    start = workflow.index("- name: Send Telegram test message")
    step = workflow[start : workflow.index("- name:", start + 1)]
    assert "if: ${{ github.event.inputs.telegram_test == 'true' }}" in step
    assert "python -m fmhy_tracker.telegram_notifier --test" in step
    assert "continue-on-error" not in step
    # Runs before the tracker, so a failed publish can't skip the test.
    assert start < workflow.index("- name: Run script")
