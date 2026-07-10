from agent.tools.rts_search import _format_results


def test_format_empty():
    text = _format_results({"results": {}})
    assert "No matching" in text


def test_format_messages():
    text = _format_results(
        {
            "results": {
                "messages": [
                    {
                        "author_name": "Alex",
                        "channel_name": "product",
                        "channel_id": "C1",
                        "message_ts": "1.0",
                        "thread_ts": "1.0",
                        "content": "We are killing Project Gizmo",
                        "permalink": "https://example.slack.com/archives/C1/p1",
                    }
                ]
            }
        }
    )
    assert "Alex" in text
    assert "Project Gizmo" in text
    assert "https://example.slack.com" in text
