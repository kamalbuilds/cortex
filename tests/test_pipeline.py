import os
import uuid

os.environ["CORTEX_STORE_PATH"] = f"/tmp/cortex_pipeline_{uuid.uuid4().hex}.json"

from agent.pipeline import (  # noqa: E402
    filter_evidence,
    is_brain_status_query,
    is_decision_query,
    is_sop_query,
    synthesize_decision_answer,
)
from agent.deps import AgentDeps  # noqa: E402
from slack_sdk.errors import SlackApiError  # noqa: E402


from agent.pipeline import is_people_status_query  # noqa: E402


def test_query_classifiers():
    assert is_decision_query("Why did we kill project Gizmo?")
    assert is_sop_query("Write an SOP for engineer onboarding")
    assert is_brain_status_query("What is already in the company brain?")
    assert is_people_status_query("what is <@U123ABC> doing?")
    assert is_people_status_query("what is Eliza doing?")
    assert not is_people_status_query("Why did we kill project Gizmo?")
    from agent.pipeline import is_multiplayer_build_query

    assert is_multiplayer_build_query("build a multiplayer dashboard for Gizmo")


def test_support_reply_classifier():
    from agent.pipeline import is_support_reply_query

    assert is_support_reply_query(
        "Draft a reply for a customer whose export is timing out"
    )
    assert is_support_reply_query("How did we resolve the export timeout issue?")
    assert is_support_reply_query("reply to this customer about their export issue")
    assert is_support_reply_query("reply to the ticket about slow exports")
    assert is_support_reply_query("What did we tell the customer about exports?")
    assert is_support_reply_query("resolution for export timeouts")
    # Must not steal decision / SOP / risk queries.
    assert not is_support_reply_query("Why did we kill project Gizmo?")
    assert not is_support_reply_query("Write an SOP for engineer onboarding")
    assert not is_support_reply_query("what risks are we carrying?")
    assert not is_decision_query("How did we resolve the export timeout issue?")
    assert not is_sop_query("Draft a reply for a customer whose export is timing out")


def test_filter_drops_question_and_dupes():
    query = "Why did we kill project Gizmo?"
    messages = [
        {
            "author_name": "user",
            "content": "<@U0BOT> Why did we kill project Gizmo?",
            "message_ts": "1",
        },
        {
            "author_name": "PM",
            "content": "Proposal: kill Project Gizmo after the beta",
            "message_ts": "2",
            "channel_name": "general",
        },
        {
            "author_name": "PM",
            "content": "Proposal: kill Project Gizmo after the beta",
            "message_ts": "3",
            "channel_name": "general",
        },
        {
            "author_name": "noise",
            "content": "hi",
            "message_ts": "4",
        },
        {
            "author_name": "Leadership",
            "content": "Decision: we are killing Project Gizmo. low engagement high support cost",
            "message_ts": "5",
            "channel_name": "general",
            "permalink": "https://example.slack.com/p5",
        },
    ]
    filtered = filter_evidence(messages, query=query, user_id="U1")
    texts = [m["content"] for m in filtered]
    assert not any("Why did we kill" in t for t in texts)
    assert len([t for t in texts if "Proposal: kill" in t]) == 1
    assert any("killing Project Gizmo" in t for t in texts)


def test_synthesize_gizmo():
    messages = [
        {
            "author_name": "PM",
            "channel_name": "general",
            "content": "we are killing Project Gizmo. low engagement",
            "permalink": "https://example.slack.com/archives/C1/p1",
        },
        {
            "author_name": "Design",
            "channel_name": "general",
            "content": "thin wedge for enterprise RFPs",
            "permalink": "https://example.slack.com/archives/C1/p2",
        },
    ]
    chat, title, md, status, conf = synthesize_decision_answer(
        "Why did we kill Gizmo?", messages
    )
    assert "Kill Project Gizmo" in title
    assert "kill" in chat.lower()
    assert "Decision Record" in md
    assert status == "decided"


# --- P0: evidence gate ---------------------------------------------------


def test_decision_insufficient_evidence_no_fabrication(monkeypatch, tmp_path):
    """Empty retrieval + a Gizmo question must NOT produce the canned decision."""
    # Isolate the brain store so a "gizmo"-matching approved node written by
    # another test module can't accidentally satisfy the compounding-memory
    # path here and mask a real evidence-gate regression.
    monkeypatch.setenv("CORTEX_STORE_PATH", str(tmp_path / "brain.json"))
    chat, title, md, status, confidence = synthesize_decision_answer(
        "Why did we kill project Gizmo?", []
    )
    assert status != "decided"
    assert "insufficient" in status.lower()
    assert "high" not in confidence.lower()
    assert "Kill Project Gizmo" not in title
    assert "Product + eng leads" not in md
    assert "no matching" in chat.lower() or "couldn't find" in chat.lower()


def test_decision_gizmo_with_strong_evidence_stays_confident():
    """Gizmo question WITH real kill evidence still produces the confident decision."""
    messages = [
        {
            "author_name": "PM",
            "channel_name": "general",
            "content": "Decision: we are killing Project Gizmo after the beta review",
            "permalink": "https://example.slack.com/archives/C1/p1",
        },
        {
            "author_name": "Leadership",
            "channel_name": "general",
            "content": "Confirmed, Gizmo is cancelled and the team reassigns to reliability",
            "permalink": "https://example.slack.com/archives/C1/p2",
        },
    ]
    chat, title, md, status, confidence = synthesize_decision_answer(
        "Why did we kill Gizmo?", messages
    )
    assert title == "Kill Project Gizmo"
    assert status == "decided"
    assert "high" in confidence.lower()


class _FakeHistoryClient:
    """Minimal WebClient double for history_fallback + permalink tests."""

    def __init__(self):
        self.permalink_calls: list[str] = []

    def conversations_history(self, channel, limit):
        return {
            "messages": [
                {
                    "ts": "100.1",
                    "user": "U1",
                    "text": "Decision: we are killing Project Gizmo after review",
                },
                {
                    "ts": "100.2",
                    "user": "U2",
                    "text": "Gizmo kill confirmed, reassigning the team now",
                },
            ]
        }

    def conversations_replies(self, channel, ts, limit):
        return {"messages": []}

    def chat_getPermalink(self, channel, message_ts):
        self.permalink_calls.append(message_ts)
        if message_ts == "100.1":
            return {
                "ok": True,
                "permalink": "https://example.slack.com/archives/C1/p100_1",
            }
        raise SlackApiError("no permalink", {"ok": False, "error": "message_not_found"})


def test_history_fallback_fills_permalink_and_labels_missing():
    from agent.pipeline import _evidence_bullets, history_fallback

    client = _FakeHistoryClient()
    deps = AgentDeps(
        client=client,
        user_id="U1",
        channel_id="C1",
        thread_ts="",
        message_ts="1",
    )
    messages = history_fallback(deps, "gizmo decision kill")
    by_ts = {m["message_ts"]: m for m in messages}

    assert by_ts["100.1"]["permalink"] == "https://example.slack.com/archives/C1/p100_1"
    assert by_ts["100.2"]["permalink"] == ""
    assert all(m["source"] == "history" for m in messages)

    bullets = _evidence_bullets(list(by_ts.values()))
    assert "(no permalink)" in bullets


# --- P1: four deterministic workflows -------------------------------------


class _EmptyClient:
    """WebClient double that always returns zero evidence."""

    def conversations_history(self, channel, limit):
        return {"messages": []}

    def conversations_replies(self, channel, ts, limit):
        return {"messages": []}


def _empty_deps(thread_ts: str = "") -> AgentDeps:
    return AgentDeps(
        client=_EmptyClient(),
        user_id="U1",
        channel_id="C1",
        thread_ts=thread_ts,
        message_ts="1",
    )


def test_new_workflow_classifiers():
    from agent.pipeline import (
        is_action_item_query,
        is_change_digest_query,
        is_commitment_tracker_query,
        is_risk_register_query,
    )

    assert is_risk_register_query("what risks are we carrying?")
    assert is_commitment_tracker_query("what did we commit to this week?")
    assert is_action_item_query("extract action items from this thread")
    assert is_change_digest_query("what changed since yesterday?")
    assert not is_risk_register_query("Why did we kill project Gizmo?")
    assert not is_commitment_tracker_query("Why did we kill project Gizmo?")


def test_specific_workflows_route_before_broad_multiplayer(monkeypatch):
    import agent.pipeline as pipeline

    deps = _empty_deps()

    monkeypatch.setattr(
        pipeline,
        "synthesize_risk_register",
        lambda deps, text: pipeline.PipelineResult("risk route", []),
    )
    monkeypatch.setattr(
        pipeline,
        "synthesize_commitment_tracker",
        lambda deps, text: pipeline.PipelineResult("commitment route", []),
    )
    monkeypatch.setattr(
        pipeline,
        "synthesize_action_items",
        lambda deps, text: pipeline.PipelineResult("action route", []),
    )
    monkeypatch.setattr(
        pipeline,
        "synthesize_multiplayer_build",
        lambda deps, text: pipeline.PipelineResult("multiplayer route", []),
    )

    assert (
        pipeline.run_deterministic_pipeline(
            "build a risk register dashboard for Gizmo", deps
        ).text
        == "risk route"
    )
    assert (
        pipeline.run_deterministic_pipeline(
            "build a commitment tracker dashboard for Acme", deps
        ).text
        == "commitment route"
    )
    assert (
        pipeline.run_deterministic_pipeline(
            "create a canvas for action items from this thread", deps
        ).text
        == "action route"
    )
    assert (
        pipeline.run_deterministic_pipeline("build a multiplayer dashboard", deps).text
        == "multiplayer route"
    )


def test_company_brain_phrase_does_not_shadow_specific_workflow(monkeypatch):
    import agent.pipeline as pipeline

    deps = _empty_deps()
    monkeypatch.setattr(
        pipeline,
        "synthesize_risk_register",
        lambda deps, text: pipeline.PipelineResult("risk route", []),
    )

    assert pipeline.is_brain_status_query("what is already in the company brain?")
    assert not pipeline.is_brain_status_query("add this to the company brain risk register")
    assert (
        pipeline.run_deterministic_pipeline(
            "add this to the company brain risk register", deps
        ).text
        == "risk route"
    )


def test_risk_register_no_fabrication_when_evidence_empty():
    from agent.pipeline import synthesize_risk_register

    result = synthesize_risk_register(_empty_deps(), "what risks are we carrying?")
    assert result.blocks
    assert "invent" in result.text.lower()
    assert "| risk |" not in result.text.lower()


def test_commitment_tracker_no_fabrication_when_evidence_empty():
    from agent.pipeline import synthesize_commitment_tracker

    result = synthesize_commitment_tracker(
        _empty_deps(), "what did we commit to this week?"
    )
    assert result.blocks
    assert "invent" in result.text.lower()
    assert "| who |" not in result.text.lower()


def test_action_items_no_fabrication_when_evidence_empty():
    from agent.pipeline import synthesize_action_items

    # thread_ts present -> scopes to conversations_replies, which is empty
    result = synthesize_action_items(
        _empty_deps(thread_ts="100.1"), "extract action items from this thread"
    )
    assert result.blocks
    assert "invent" in result.text.lower()
    assert "| task |" not in result.text.lower()


def test_change_digest_no_fabrication_when_evidence_empty():
    from agent.pipeline import synthesize_change_digest

    result = synthesize_change_digest(_empty_deps(), "what changed since yesterday?")
    assert result.blocks
    assert "invent" in result.text.lower()


# --- Cortex for Support: draft a reply from a prior resolution -------------


class _FakeSupportClient:
    """WebClient double: a resolved support ticket thread as evidence."""

    def conversations_history(self, channel, limit):
        return {
            "messages": [
                {
                    "ts": "200.1",
                    "user": "U9",
                    "text": (
                        "Customer report: exports from the Edge dashboard time out "
                        "on datasets over 50k rows."
                    ),
                },
                {
                    "ts": "200.2",
                    "user": "U9",
                    "text": (
                        "Resolution: switched large exports to the async export "
                        "queue and emailed the signed download link. Root cause "
                        "was the synchronous export path, not the customer's data."
                    ),
                },
            ]
        }

    def conversations_replies(self, channel, ts, limit):
        return {"messages": []}

    def chat_getPermalink(self, channel, message_ts):
        return {
            "ok": True,
            "permalink": f"https://example.slack.com/archives/C1/p{message_ts}",
        }


def test_support_reply_cites_prior_resolution_and_drafts_reply():
    from agent.pipeline import synthesize_support_reply

    deps = AgentDeps(
        client=_FakeSupportClient(),
        user_id="U1",
        channel_id="C1",
        thread_ts="",
        message_ts="1",
    )
    result = synthesize_support_reply(
        deps, "Draft a reply for a customer whose export is timing out"
    )
    assert "Based on how we resolved this before" in result.text
    assert "async export queue" in result.text
    assert "Draft reply" in result.text
    assert "archives/C1/p200.2" in result.text
    assert result.blocks

    action_ids = [
        el.get("action_id")
        for b in result.blocks
        if b.get("type") == "actions"
        for el in b.get("elements", [])
    ]
    assert "approve_brain_node" in action_ids


def test_support_reply_no_fabrication_when_evidence_empty():
    from agent.pipeline import synthesize_support_reply

    result = synthesize_support_reply(
        _empty_deps(), "Draft a reply for a customer whose export is timing out"
    )
    assert result.blocks
    assert "invent" in result.text.lower()
    assert "Draft reply" not in result.text
    # Evidence gate: nothing durable found, so no brain node / Approve button staged.
    assert all(b.get("type") != "actions" for b in result.blocks)


# --- Compounding memory: approved company-brain nodes get surfaced + cited ---
#
# Each test below re-isolates CORTEX_STORE_PATH to a fresh unique tmp file via
# monkeypatch (set at test-run time, not just import time) so it can never
# inherit leftover approved nodes written by other test modules that also set
# CORTEX_STORE_PATH at import time (whichever module import wins that race
# would otherwise leak nodes across files during pytest collection).


def test_decision_cites_approved_brain_node_with_zero_live_evidence(monkeypatch, tmp_path):
    """The compounding-memory proof: even with empty live search, a matching
    already-approved decision node in the company brain answers the question
    instead of falling back to the insufficient-evidence path."""
    monkeypatch.setenv("CORTEX_STORE_PATH", str(tmp_path / "brain.json"))
    from agent.brain_store import brain_store

    node = brain_store.put(
        node_type="decision",
        title="Kill Project Gizmo",
        markdown="# Decision Record\nWe are killing Project Gizmo after the beta review.",
        channel_id="C1",
        thread_ts="1.0",
        user_id="U1",
        evidence_summary="Gizmo was killed after beta due to low engagement.",
        status="proposed",
    )
    approved = brain_store.approve(node.node_id, canvas_id="Cv123")
    assert approved is not None and approved.status == "approved"

    chat, title, md, status, confidence = synthesize_decision_answer(
        "why did we kill gizmo?", []
    )

    assert status != "insufficient"
    assert "insufficient" not in confidence.lower()
    assert "backed by approved company-brain memory" in confidence.lower()
    assert "From company brain (approved)" in chat
    assert "Kill Project Gizmo" in chat
    assert "Cv123" in chat


def test_decision_insufficient_when_no_approved_node_matches(monkeypatch, tmp_path):
    """Regression: with no matching approved node and empty live evidence, the
    honest insufficient-evidence path still fires (no fabrication)."""
    monkeypatch.setenv("CORTEX_STORE_PATH", str(tmp_path / "brain.json"))

    chat, title, md, status, confidence = synthesize_decision_answer(
        "why did we kill totally-unrelated-widget?", []
    )
    assert status == "insufficient"
    assert "From company brain (approved)" not in chat
    assert "no matching" in chat.lower() or "couldn't find" in chat.lower()


def test_sop_cites_approved_brain_node_with_zero_live_evidence(monkeypatch, tmp_path):
    monkeypatch.setenv("CORTEX_STORE_PATH", str(tmp_path / "brain.json"))
    from agent.brain_store import brain_store
    from agent.pipeline import synthesize_sop_answer

    node = brain_store.put(
        node_type="sop",
        title="Engineer onboarding checklist",
        markdown="# SOP\nBuddy assignment and staging-only access for new engineers.",
        channel_id="C1",
        thread_ts="1.0",
        user_id="U1",
        evidence_summary="New engineers get a buddy and staging-only access for week one.",
        status="approved",
    )

    chat, title, md = synthesize_sop_answer("how do we onboard engineers?", [])

    assert "From company brain (approved)" in chat
    assert "Engineer onboarding checklist" in chat
    assert title == node.title
