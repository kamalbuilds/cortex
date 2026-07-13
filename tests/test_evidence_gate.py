import pytest

from agent.deps import AgentDeps
from agent.pipeline import (
    _evidence_tier,
    synthesize_action_items,
    synthesize_change_digest,
    synthesize_commitment_tracker,
    synthesize_decision_answer,
    synthesize_risk_register,
)


@pytest.fixture(autouse=True)
def _isolated_cortex_store(monkeypatch, tmp_path):
    monkeypatch.setenv("CORTEX_STORE_PATH", str(tmp_path / "cortex_store.json"))


def _message(content: str, *, ts: str = "1", source: str = "history") -> dict:
    return {
        "author_name": "PM",
        "channel_name": "general",
        "content": content,
        "message_ts": ts,
        "permalink": f"https://example.slack.com/archives/C1/p{ts}",
        "source": source,
    }


def test_empty_decision_evidence_is_insufficient_without_gizmo_canned_branch():
    chat, title, markdown, status, confidence = synthesize_decision_answer(
        "Why did we kill project Gizmo?", []
    )

    assert status == "insufficient"
    assert "insufficient" in confidence.lower()
    assert "Kill Project Gizmo" not in title
    assert "Kill Project Gizmo" not in chat
    assert "Kill Project Gizmo" not in markdown


def test_gizmo_mentions_without_decision_language_do_not_trigger_canned_branch():
    messages = [
        _message(
            "Project Gizmo beta feedback is still coming in from lighthouse accounts.",
            ts="1",
        ),
        _message(
            "Gizmo customer interviews point to enterprise reporting as a possible wedge.",
            ts="2",
        ),
    ]

    chat, title, markdown, status, confidence = synthesize_decision_answer(
        "What happened with Gizmo?", messages
    )

    assert title != "Kill Project Gizmo"
    assert status != "decided"
    assert "high" not in confidence.lower()
    assert "Product + eng leads" not in markdown
    assert "kill Project Gizmo" not in chat


def test_strong_gizmo_decision_evidence_triggers_canned_decided_branch():
    messages = [
        _message(
            "Decision: we are killing Project Gizmo after the beta review.",
            ts="1",
        ),
        _message(
            "Leadership confirmed Gizmo is cancelled and the team is reassigned.",
            ts="2",
        ),
    ]

    chat, title, markdown, status, confidence = synthesize_decision_answer(
        "Why did we kill Gizmo?", messages
    )

    assert title == "Kill Project Gizmo"
    assert status == "decided"
    assert "high" in confidence.lower()
    assert "Kill Project Gizmo" in markdown
    assert "reassign" in chat.lower()


def test_evidence_tier_returns_insufficient_low_medium_high():
    assert _evidence_tier([]) == "insufficient"
    assert (
        _evidence_tier(
            [_message("Project Gizmo beta feedback has several customer notes.")]
        )
        == "low"
    )
    assert (
        _evidence_tier(
            [_message("Decision: we should pause Project Gizmo until the review.")]
        )
        == "medium"
    )
    assert (
        _evidence_tier(
            [
                _message("Decision: we should pause Project Gizmo until review.", ts="1"),
                _message("Leadership approved cancelling Gizmo after beta.", ts="2"),
            ]
        )
        == "high"
    )


class _EmptySlackClient:
    def conversations_history(self, channel, limit):
        return {"messages": []}

    def conversations_replies(self, channel, ts, limit):
        return {"messages": []}


def _empty_deps(*, thread_ts: str = "") -> AgentDeps:
    return AgentDeps(
        client=_EmptySlackClient(),
        user_id="U1",
        channel_id="C1",
        thread_ts=thread_ts,
        message_ts="1",
    )


def _assert_insufficient_no_fabrication(text: str) -> None:
    lower = text.lower()
    assert "no matching slack evidence found" in lower
    assert "not going to invent" in lower
    assert "fabricate" in lower or "no fabricated" in lower


def test_risk_register_empty_evidence_returns_insufficient_no_fabrication():
    result = synthesize_risk_register(_empty_deps(), "what risks are we carrying?")

    _assert_insufficient_no_fabrication(result.text)
    assert "| risk |" not in result.text.lower()


def test_commitment_tracker_empty_evidence_returns_insufficient_no_fabrication():
    result = synthesize_commitment_tracker(
        _empty_deps(), "what did we commit to this week?"
    )

    _assert_insufficient_no_fabrication(result.text)
    assert "| who |" not in result.text.lower()


def test_action_items_empty_evidence_returns_insufficient_no_fabrication():
    result = synthesize_action_items(
        _empty_deps(thread_ts="100.1"), "extract action items from this thread"
    )

    _assert_insufficient_no_fabrication(result.text)
    assert "| task |" not in result.text.lower()


def test_change_digest_empty_evidence_returns_insufficient_no_fabrication():
    result = synthesize_change_digest(_empty_deps(), "what changed since yesterday?")

    _assert_insufficient_no_fabrication(result.text)
    assert "*decisions*" not in result.text.lower()
