import os
import uuid
from pathlib import Path

os.environ["CORTEX_STORE_PATH"] = f"/tmp/cortex_brain_{uuid.uuid4().hex}.json"

from agent.brain_store import BrainStore  # noqa: E402


def test_propose_approve_list():
    store = BrainStore()
    node = store.put(
        node_type="decision",
        title="Kill Gizmo",
        markdown="# Decision\nKill it",
        channel_id="C1",
        thread_ts="1.0",
        user_id="U1",
        evidence_summary="thread link",
    )
    assert node.status == "proposed"
    stats = store.stats()
    assert stats["proposed"] >= 1
    approved = store.approve(node.node_id, canvas_id="Cv1")
    assert approved is not None
    assert approved.status == "approved"
    assert approved.canvas_id == "Cv1"
    assert store.get(node.node_id).status == "approved"
    assert "Kill Gizmo" in store.summary_for_agent()


def test_sop_node():
    store = BrainStore()
    node = store.put(
        node_type="sop",
        title="Onboarding",
        markdown="# SOP",
        channel_id="C1",
        thread_ts="1.0",
        user_id="U1",
        status="approved",
    )
    assert node.node_type == "sop"
    assert store.get(node.node_id).status == "approved"
