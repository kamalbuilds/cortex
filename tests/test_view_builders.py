import os
import uuid

# Isolate store path so brain node fixtures created here never touch the
# real project data file or bleed into other test modules.
os.environ["CORTEX_STORE_PATH"] = f"/tmp/cortex_view_builders_{uuid.uuid4().hex}.json"

from listeners.views.app_home_builder import build_app_home_view  # noqa: E402
from listeners.views.feedback_builder import build_feedback_blocks  # noqa: E402
from agent.brain_store import brain_store  # noqa: E402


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
    assert "Decisions" in joined


def test_build_app_home_groups_approved_by_node_type():
    brain_store.put(
        node_type="risk",
        title="Vendor lock-in on Edge",
        markdown="x",
        channel_id="C",
        thread_ts="1",
        user_id="U",
        status="approved",
    )
    brain_store.put(
        node_type="commitment",
        title="Ship v2 by Q3",
        markdown="x",
        channel_id="C",
        thread_ts="1",
        user_id="U",
        status="approved",
    )
    view = build_app_home_view()
    section_texts = [
        b["text"]["text"] for b in view["blocks"] if b["type"] == "section" and "text" in b
    ]
    joined = "\n".join(section_texts)
    assert "Risks" in joined
    assert "Vendor lock-in on Edge" in joined
    assert "Commitments" in joined
    assert "Ship v2 by Q3" in joined
    assert "Open risks" in joined
    assert "Open commitments" in joined


def test_build_app_home_pending_count():
    brain_store.put(
        node_type="fact",
        title="Awaiting review fact",
        markdown="x",
        channel_id="C",
        thread_ts="1",
        user_id="U",
        status="proposed",
    )
    view = build_app_home_view()
    section_texts = [
        b["text"]["text"] for b in view["blocks"] if b["type"] == "section" and "text" in b
    ]
    joined = "\n".join(section_texts)
    assert "Pending approval (" in joined
    assert "Awaiting review fact" in joined


def test_build_app_home_open_risk_and_commitment_empty_state_no_crash():
    view = build_app_home_view()
    section_texts = [
        b["text"]["text"] for b in view["blocks"] if b["type"] == "section" and "text" in b
    ]
    joined = "\n".join(section_texts)
    assert "Open risks (0)" in joined or "Open risks" in joined
    assert "Open commitments (0)" in joined or "Open commitments" in joined


def test_build_app_home_suggested_prompts_present():
    view = build_app_home_view()
    section_texts = [
        b["text"]["text"] for b in view["blocks"] if b["type"] == "section" and "text" in b
    ]
    joined = "\n".join(section_texts)
    assert "Suggested prompts by workflow" in joined
    for label in [
        "Decision reconstruction",
        "SOP from reality",
        "Risk register",
        "Commitment tracker",
        "Action items",
        "Change digest",
        "Multiplayer board",
    ]:
        assert label in joined
    assert "@Cortex" in joined


def test_build_app_home_status_line_present():
    view = build_app_home_view()
    section_texts = [
        b["text"]["text"] for b in view["blocks"] if b["type"] == "section" and "text" in b
    ]
    joined = "\n".join(section_texts)
    assert "Model key connected" in joined or "Model key not connected" in joined


def test_build_app_home_export_and_clear_buttons_present():
    view = build_app_home_view()
    actions_blocks = [b for b in view["blocks"] if b["type"] == "actions"]
    admin_block = next(
        b for b in actions_blocks if b.get("block_id") == "brain_admin_controls"
    )
    action_ids = [e["action_id"] for e in admin_block["elements"]]
    assert "export_brain" in action_ids
    assert "clear_brain" in action_ids


def test_build_app_home_no_em_dash_in_text():
    view = build_app_home_view(is_connected=True, install_url="https://example.com/install")
    for b in view["blocks"]:
        if b["type"] == "header":
            assert "—" not in b["text"]["text"]
        if b["type"] == "section" and "text" in b:
            assert "—" not in b["text"]["text"]
