from agent.brain_store import BrainStore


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
    assert store.stats()["proposed"] == 1

    approved = store.approve(node.node_id, canvas_id="Cv1")
    assert approved is not None
    assert approved.status == "approved"
    assert approved.canvas_id == "Cv1"
    assert store.stats()["approved"] == 1
    assert "Kill Gizmo" in store.summary_for_agent()


def test_sop_node():
    store = BrainStore()
    store.put(
        node_type="sop",
        title="Onboarding",
        markdown="# SOP",
        channel_id="C1",
        thread_ts="1.0",
        user_id="U1",
        status="approved",
    )
    assert store.stats()["sops"] == 1
