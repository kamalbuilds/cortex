from agent.decision_store import DecisionStore


def test_put_get_pop():
    store = DecisionStore()
    did = store.put(
        title="Kill Gizmo",
        markdown="# Decision\nKill it",
        channel_id="C1",
        thread_ts="1.0",
        user_id="U1",
    )
    pending = store.get(did)
    assert pending is not None
    assert pending.title == "Kill Gizmo"
    assert store.pop(did) is not None
    assert store.get(did) is None


def test_stage_template_fields_in_canvas_module():
    from agent.tools.decision_canvas import DECISION_TEMPLATE

    filled = DECISION_TEMPLATE.format(
        title="T",
        decision="D",
        date="2026-03-12",
        status="decided",
        owners="PMs",
        evidence="- link",
        dissent="None",
        open_questions="None",
        confidence="high",
    )
    assert "Decision Record" in filled
    assert "Evidence" in filled
