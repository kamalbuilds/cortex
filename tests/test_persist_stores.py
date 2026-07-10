import os
from pathlib import Path

# Isolate store path for tests
os.environ["CORTEX_STORE_PATH"] = str(
    Path("/tmp/cortex_test_store.json").resolve()
)

# Re-import after env set
from importlib import reload
import agent.persist as persist
import agent.decision_store as ds
import agent.brain_store as bs

reload(persist)
reload(ds)
reload(bs)


def test_decision_survives_reload():
    store_a = ds.DecisionStore()
    did = store_a.put(
        title="Kill Gizmo",
        markdown="# Decision\nKill it",
        channel_id="C1",
        thread_ts="1.0",
        user_id="U1",
    )
    # new instance reads disk
    store_b = ds.DecisionStore()
    got = store_b.get(did)
    assert got is not None
    assert got.title == "Kill Gizmo"
    assert "Kill it" in got.markdown


def test_brain_approve_persists():
    brain = bs.BrainStore()
    node = brain.put(
        node_type="decision",
        title="T",
        markdown="body",
        channel_id="C",
        thread_ts="1",
        user_id="U",
        node_id="shared123",
    )
    assert node.node_id == "shared123"
    brain2 = bs.BrainStore()
    assert brain2.get("shared123") is not None
    brain2.force_approve("shared123", canvas_id="Cv9")
    brain3 = bs.BrainStore()
    n = brain3.get("shared123")
    assert n is not None
    assert n.status == "approved"
    assert n.canvas_id == "Cv9"
