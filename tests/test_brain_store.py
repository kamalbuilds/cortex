import os
from pathlib import Path
from importlib import reload

os.environ["CORTEX_STORE_PATH"] = str(Path("/tmp/cortex_brain_unit.json"))
Path(os.environ["CORTEX_STORE_PATH"]).unlink(missing_ok=True)

import agent.persist as persist
import agent.brain_store as brain_mod

reload(persist)
reload(brain_mod)
BrainStore = brain_mod.BrainStore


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
    Path(os.environ["CORTEX_STORE_PATH"]).unlink(missing_ok=True)
    reload(persist)
    reload(brain_mod)
    store = brain_mod.BrainStore()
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
