"""Unit tests for War Room incident store + pipeline helpers (no live Slack)."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

os.environ["CORTEX_STORE_PATH"] = f"/tmp/warroom_test_{uuid.uuid4().hex}.json"

from agent.incident_pipeline import (  # noqa: E402
    _INCIDENT_STRONG_RE,
    _draft_runbook_md,
    _draft_status_md,
    build_incident_blocks,
    channel_name_for,
    parse_incident_text,
    resolve_incident_record,
)
from agent.incident_store import IncidentStore  # noqa: E402


def test_state_machine_transitions():
    store = IncidentStore()
    inc = store.create(
        summary="payment-api 500s",
        severity="sev2",
        service="payment-api",
        opened_by="U1",
        status="open",
    )
    assert inc.status == "open"
    assert store.can_transition("open", "investigating")
    assert store.can_transition("investigating", "resolved")
    assert not store.can_transition("resolved", "open")

    mid = store.transition(inc.incident_id, "investigating", user_id="U1")
    assert mid is not None
    assert mid.status == "investigating"
    assert any(e["kind"] == "status" for e in mid.timeline)

    done = store.transition(inc.incident_id, "resolved", user_id="U1")
    assert done is not None
    assert done.status == "resolved"
    assert done.resolved_at is not None

    # Illegal reverse transition returns None and leaves status.
    assert store.transition(inc.incident_id, "open", user_id="U1") is None
    assert store.get(inc.incident_id).status == "resolved"


def test_timeline_and_runbook_append():
    store = IncidentStore()
    inc = store.create(
        summary="redis pool",
        severity="sev3",
        service="payment-api",
    )
    store.append_timeline(
        inc.incident_id,
        kind="note",
        text="Checking redis metrics",
        user_id="U2",
    )
    store.append_runbook(
        inc.incident_id,
        "Raised redis pool to 96",
        user_id="U2",
        permalink="https://example.slack.com/p1",
    )
    got = store.get(inc.incident_id)
    assert got is not None
    assert "Raised redis pool" in got.runbook_markdown
    assert "https://example.slack.com/p1" in got.runbook_markdown
    kinds = [e["kind"] for e in got.timeline]
    assert "note" in kinds
    assert "runbook" in kinds


def test_get_by_channel_and_list_open():
    store = IncidentStore()
    a = store.create(
        summary="a",
        service="svc-a",
        channel_id="C-A",
        status="investigating",
    )
    b = store.create(
        summary="b",
        service="svc-b",
        channel_id="C-B",
        status="open",
    )
    store.transition(b.incident_id, "resolved", user_id="U1")
    assert store.get_by_channel("C-A").incident_id == a.incident_id
    open_ids = {i.incident_id for i in store.list_open()}
    assert a.incident_id in open_ids
    assert b.incident_id not in open_ids


def test_parse_incident_text():
    p = parse_incident_text("payment-api 500s spiking sev1")
    assert p["severity"] == "sev1"
    assert p["service"] == "payment-api"
    assert "500s" in p["summary"]

    p2 = parse_incident_text("service=billing-api critical checkout failures")
    assert p2["service"] == "billing-api"
    assert p2["severity"] == "sev1"

    p3 = parse_incident_text("auth latency deps=redis,postgres sev3")
    assert p3["severity"] == "sev3"
    assert "redis" in p3["deps"]


def test_channel_name_for():
    when = datetime(2026, 7, 14, 3, 14, tzinfo=timezone.utc)
    name = channel_name_for("payment-api", "500s spiking", when=when)
    assert name.startswith("inc-20260714-0314-")
    assert "payment" in name
    assert len(name) <= 80
    assert " " not in name


def test_incident_strong_re_and_drafts():
    assert _INCIDENT_STRONG_RE.search("Root cause: null VAT path. Resolved via rollback.")
    assert _INCIDENT_STRONG_RE.search("hotfix deployed; 500s mitigated")
    evidence = [
        {
            "author_name": "Priya",
            "channel_name": "incidents-history",
            "content": "Resolution: rolled back payment-api; root cause was null VAT.",
            "permalink": "https://example.slack.com/p41",
            "source": "history",
        }
    ]
    runbook = _draft_runbook_md(
        summary="payment-api 500s",
        service="payment-api",
        severity="sev2",
        evidence=evidence,
        tier="medium",
        mode="channel-history fallback",
    )
    assert "Live Runbook" in runbook
    assert "payment-api" in runbook
    assert "rolled back" in runbook.lower() or "Proposed steps" in runbook

    status = _draft_status_md(
        summary="payment-api 500s",
        service="payment-api",
        severity="sev2",
        status="investigating",
    )
    assert "Customer Status" in status
    assert "investigating" in status


def test_build_incident_blocks_has_confirm_buttons():
    store = IncidentStore()
    inc = store.create(
        summary="payment-api 500s",
        severity="sev2",
        service="payment-api",
        status="investigating",
    )
    blocks = build_incident_blocks(
        inc,
        evidence_mrkdwn="• prior fix",
        tier="high",
        mode="RTS live",
    )
    types = [b["type"] for b in blocks]
    assert "section" in types
    assert "actions" in types
    actions = next(b for b in blocks if b["type"] == "actions")
    ids = {el["action_id"] for el in actions["elements"]}
    assert {"page_oncall", "open_github_issue", "resolve_incident"}.issubset(ids)
    for el in actions["elements"]:
        assert el["value"] == inc.incident_id
        # Irreversible / external actions must be confirm-gated.
        if el["action_id"] in {
            "page_oncall",
            "open_github_issue",
            "resolve_incident",
        }:
            assert "confirm" in el


def test_resolve_incident_record_writes_brain():
    store = IncidentStore()
    inc = store.create(
        summary="payment-api 500s",
        severity="sev2",
        service="payment-api",
        status="investigating",
    )
    store.append_runbook(inc.incident_id, "Rolled back deploy")

    with patch("agent.incident_pipeline.brain_store") as brain:
        brain.put.return_value = MagicMock(node_id="n1")
        brain.force_approve.return_value = MagicMock(node_id="n1")
        # resolve_incident_record uses module-level incident_store singleton;
        # our store writes to same disk path so singleton sees it.
        from agent import incident_store as is_mod

        # Ensure singleton reads same path
        assert is_mod.incident_store.get(inc.incident_id) is not None
        updated = resolve_incident_record(inc.incident_id, user_id="U9")
        assert updated is not None
        assert updated.status == "resolved"
        brain.put.assert_called_once()
        brain.force_approve.assert_called_once_with("n1")


def test_page_oncall_without_key_is_propose_only():
    from listeners.actions import incident_actions as ia

    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("PAGERDUTY_API_KEY", None)
        os.environ.pop("PAGERDUTY_ROUTING_KEY", None)
        result = ia._page_pagerduty(
            summary="test",
            severity="sev1",
            source="payment-api",
            dedup_key="warroom-x",
        )
    assert result["ok"] is False
    assert result["configured"] is False
