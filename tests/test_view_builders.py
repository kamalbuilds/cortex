from listeners.views.app_home_builder import build_app_home_view
from listeners.views.feedback_builder import build_feedback_blocks
from agent.brain_store import brain_store


def test_build_feedback_blocks():
    blocks = build_feedback_blocks()

    assert len(blocks) > 0
    block_dict = blocks[0].to_dict()
    action_ids = [e["action_id"] for e in block_dict["elements"]]
    assert "feedback" in action_ids


def test_build_app_home_view_default():
    view = build_app_home_view()

    assert view["type"] == "home"
    header = next(b for b in view["blocks"] if b["type"] == "header")
    assert "Cortex" in header["text"]["text"] or "Brain" in header["text"]["text"]

    section_texts = [
        b["text"]["text"] for b in view["blocks"] if b["type"] == "section" and "text" in b
    ]
    joined = "\n".join(section_texts)
    assert "Real-Time Search" in joined or "brain" in joined.lower()


def test_build_app_home_with_nodes():
    brain_store.put(
        node_type="decision",
        title="Kill Gizmo",
        markdown="x",
        channel_id="C",
        thread_ts="1",
        user_id="U",
        status="approved",
    )
    view = build_app_home_view(is_connected=True)
    section_texts = [
        b["text"]["text"] for b in view["blocks"] if b["type"] == "section" and "text" in b
    ]
    joined = "\n".join(section_texts)
    assert "Kill Gizmo" in joined
    assert "MCP connected" in joined
