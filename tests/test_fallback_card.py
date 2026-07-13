"""Guarantees the reasoning-model fallback never leaves the user with a raw crash.

Both listeners call run_deterministic_pipeline first; when it returns None they fall
back to run_agent (the LLM lane). That lane has hit live pydantic errors from
OpenRouter's usage payload (missing cache_write_tokens). These tests assert that any
exception from run_agent is caught, logged, and replaced with a Block Kit capabilities
card instead of a raw ":warning: ... snag" error.
"""

from listeners.events import app_mentioned as app_mentioned_module
from listeners.events import message as message_module
from listeners.events.app_mentioned import build_capabilities_card, handle_app_mentioned
from listeners.events.message import handle_message


def test_build_capabilities_card_is_pure_and_has_real_sections():
    text, blocks = build_capabilities_card()

    assert text
    assert "—" not in text  # no em dash in user-facing copy

    types = [b["type"] for b in blocks]
    assert types[0] == "header"
    assert "divider" in types
    assert types.count("section") == len(app_mentioned_module.CAPABILITY_EXAMPLES) + 1

    joined = " ".join(b["text"]["text"] for b in blocks if b.get("type") == "section")
    assert "—" not in joined
    for label, example in app_mentioned_module.CAPABILITY_EXAMPLES:
        assert label in joined
        assert example in joined


class _FakeLogger:
    def __init__(self):
        self.exceptions: list[str] = []

    def exception(self, msg):
        self.exceptions.append(str(msg))

    def info(self, *a, **k):
        pass

    def warning(self, *a, **k):
        pass


class _FakeSay:
    def __init__(self):
        self.calls: list[dict] = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)


class _StreamerThatMustNotBeUsed:
    """If the fallback path accidentally still tries to stream, fail loudly."""

    def append(self, **kwargs):
        raise AssertionError("streamer.append should not run on the fallback path")

    def stop(self, **kwargs):
        raise AssertionError("streamer.stop should not run on the fallback path")


class _FakeContext:
    def __init__(self):
        self.channel_id = "C1"
        self.user_id = "U1"
        self.team_id = "T1"
        self.user_token = None


def _crashing_run_agent(input_items, deps):
    """Reproduces the live pydantic crash from OpenRouter's usage payload."""
    raise ValueError(
        "1 validation error for InputTokensDetails\ncache_write_tokens\n  Field required"
    )


def test_app_mentioned_falls_back_to_capabilities_card_on_agent_crash(monkeypatch):
    monkeypatch.setattr(app_mentioned_module, "run_agent", _crashing_run_agent)
    monkeypatch.setattr(
        app_mentioned_module, "run_deterministic_pipeline", lambda *a, **k: None
    )
    monkeypatch.setattr(
        app_mentioned_module.conversation_store, "get_history", lambda *a, **k: None
    )
    monkeypatch.setattr(
        app_mentioned_module.conversation_store, "set_history", lambda *a, **k: None
    )

    say = _FakeSay()
    logger = _FakeLogger()
    event = {
        "text": "<@UBOT> what does the roadmap look like across every team this quarter?",
        "ts": "100.1",
    }

    handle_app_mentioned(
        client=object(),
        context=_FakeContext(),
        event=event,
        logger=logger,
        say=say,
        say_stream=lambda: _StreamerThatMustNotBeUsed(),
        set_status=lambda **kwargs: None,
    )

    assert len(say.calls) == 1
    call = say.calls[0]
    expected_text, expected_blocks = build_capabilities_card()
    assert call["text"] == expected_text
    assert call["blocks"] == expected_blocks
    assert call["thread_ts"] == "100.1"
    assert logger.exceptions, "the crash must be logged, not swallowed silently"


def test_message_falls_back_to_capabilities_card_on_agent_crash(monkeypatch):
    monkeypatch.setattr(message_module, "run_agent", _crashing_run_agent)
    monkeypatch.setattr(
        message_module, "run_deterministic_pipeline", lambda *a, **k: None
    )
    monkeypatch.setattr(
        message_module.conversation_store, "get_history", lambda *a, **k: None
    )
    monkeypatch.setattr(
        message_module.conversation_store, "set_history", lambda *a, **k: None
    )

    say = _FakeSay()
    logger = _FakeLogger()
    event = {
        "text": "what does the roadmap look like across every team this quarter?",
        "ts": "100.1",
        "channel_type": "im",
    }

    handle_message(
        client=object(),
        context=_FakeContext(),
        event=event,
        logger=logger,
        say=say,
        say_stream=lambda: _StreamerThatMustNotBeUsed(),
        set_status=lambda **kwargs: None,
    )

    assert len(say.calls) == 1
    call = say.calls[0]
    expected_text, expected_blocks = build_capabilities_card()
    assert call["text"] == expected_text
    assert call["blocks"] == expected_blocks
    assert call["thread_ts"] == "100.1"
    assert logger.exceptions, "the crash must be logged, not swallowed silently"
