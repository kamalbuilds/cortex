from agent.pipeline import (
    is_brain_status_query,
    is_decision_query,
    is_sop_query,
    synthesize_decision_answer,
)


def test_query_classifiers():
    assert is_decision_query("Why did we kill project Gizmo?")
    assert is_sop_query("Write an SOP for engineer onboarding")
    assert is_brain_status_query("What is already in the company brain?")


def test_synthesize_gizmo():
    messages = [
        {
            "author_name": "PM",
            "channel_name": "general",
            "content": "we are killing Project Gizmo. low engagement",
            "permalink": "https://example.slack.com/archives/C1/p1",
        },
        {
            "author_name": "Design",
            "channel_name": "general",
            "content": "thin wedge for enterprise RFPs",
            "permalink": "https://example.slack.com/archives/C1/p2",
        },
    ]
    chat, title, md = synthesize_decision_answer("Why did we kill Gizmo?", messages)
    assert "Kill Project Gizmo" in title
    assert "killing" in chat.lower() or "kill" in chat.lower()
    assert "Decision Record" in md
    assert "https://example.slack.com" in md
