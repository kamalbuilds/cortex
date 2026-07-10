from listeners.views.app_home_builder import build_app_home_view
from listeners.views.feedback_builder import build_feedback_blocks


def test_build_feedback_blocks():
    blocks = build_feedback_blocks()

    assert len(blocks) > 0
    block_dict = blocks[0].to_dict()
    action_ids = [e["action_id"] for e in block_dict["elements"]]
    assert "feedback" in action_ids


def test_build_app_home_view_default():
    view = build_app_home_view()

    assert view["type"] == "home"
    block_types = [b["type"] for b in view["blocks"]]
    assert "header" in block_types
    assert "section" in block_types

    header = next(b for b in view["blocks"] if b["type"] == "header")
    assert "Ledger" in header["text"]["text"]

    section_texts = [
        b["text"]["text"] for b in view["blocks"] if b["type"] == "section"
    ]
    joined = "\n".join(section_texts)
    assert "Real-Time Search" in joined or "RTS" in joined
    assert "User OAuth not configured" in joined or "Connect" in joined


def test_build_app_home_view_connect():
    view = build_app_home_view(install_url="https://example.com/slack/install")

    section_texts = [
        b["text"]["text"] for b in view["blocks"] if b["type"] == "section"
    ]
    joined = "\n".join(section_texts)
    assert "https://example.com/slack/install" in joined


def test_build_app_home_view_connected():
    view = build_app_home_view(is_connected=True)

    section_texts = [
        b["text"]["text"] for b in view["blocks"] if b["type"] == "section"
    ]
    joined = "\n".join(section_texts)
    assert "MCP connected" in joined
