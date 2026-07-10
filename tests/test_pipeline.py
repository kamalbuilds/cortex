from agent.pipeline import (
    filter_evidence,
    is_brain_status_query,
    is_decision_query,
    is_sop_query,
    synthesize_decision_answer,
)


from agent.pipeline import is_people_status_query


def test_query_classifiers():
    assert is_decision_query("Why did we kill project Gizmo?")
    assert is_sop_query("Write an SOP for engineer onboarding")
    assert is_brain_status_query("What is already in the company brain?")
    assert is_people_status_query("what is <@U123ABC> doing?")
    assert is_people_status_query("what is Eliza doing?")
    assert not is_people_status_query("Why did we kill project Gizmo?")
    from agent.pipeline import is_multiplayer_build_query

    assert is_multiplayer_build_query("build a multiplayer dashboard for Gizmo")


def test_filter_drops_question_and_dupes():
    query = "Why did we kill project Gizmo?"
    messages = [
        {
            "author_name": "user",
            "content": "<@U0BOT> Why did we kill project Gizmo?",
            "message_ts": "1",
        },
        {
            "author_name": "PM",
            "content": "Proposal: kill Project Gizmo after the beta",
            "message_ts": "2",
            "channel_name": "general",
        },
        {
            "author_name": "PM",
            "content": "Proposal: kill Project Gizmo after the beta",
            "message_ts": "3",
            "channel_name": "general",
        },
        {
            "author_name": "noise",
            "content": "hi",
            "message_ts": "4",
        },
        {
            "author_name": "Leadership",
            "content": "Decision: we are killing Project Gizmo. low engagement high support cost",
            "message_ts": "5",
            "channel_name": "general",
            "permalink": "https://example.slack.com/p5",
        },
    ]
    filtered = filter_evidence(messages, query=query, user_id="U1")
    texts = [m["content"] for m in filtered]
    assert not any("Why did we kill" in t for t in texts)
    assert len([t for t in texts if "Proposal: kill" in t]) == 1
    assert any("killing Project Gizmo" in t for t in texts)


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
    chat, title, md, status, conf = synthesize_decision_answer(
        "Why did we kill Gizmo?", messages
    )
    assert "Kill Project Gizmo" in title
    assert "kill" in chat.lower()
    assert "Decision Record" in md
    assert status == "decided"
