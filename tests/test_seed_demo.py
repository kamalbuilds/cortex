import scripts.seed_demo as seed_demo


def test_seed_trails_cover_all_workflows():
    for name in [
        "GIZMO",
        "ONBOARDING",
        "RISK_REGISTER",
        "COMMITMENTS",
        "ACTION_ITEMS",
        "CHANGE_DIGEST",
    ]:
        trail = getattr(seed_demo, name)
        assert isinstance(trail, list)
        assert len(trail) >= 4
        assert all(isinstance(kind_text, tuple) and len(kind_text) == 2 for kind_text in trail)


def test_seed_trails_contain_workflow_trigger_language():
    risk = "\n".join(text for _, text in seed_demo.RISK_REGISTER).lower()
    commitment = "\n".join(text for _, text in seed_demo.COMMITMENTS).lower()
    action = "\n".join(text for _, text in seed_demo.ACTION_ITEMS).lower()
    change = "\n".join(text for _, text in seed_demo.CHANGE_DIGEST).lower()

    assert "risk" in risk and "outage" in risk
    assert "committed" in commitment and "eow" in commitment
    assert "action item" in action and "owner" in action
    assert "decision" in change and "blocker" in change and "launch" in change
