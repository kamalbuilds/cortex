import logging
from types import SimpleNamespace

import pytest

from agent.brain_store import brain_store
from listeners.events.reaction_added import handle_reaction_added


@pytest.fixture(autouse=True)
def _isolated_store(monkeypatch, tmp_path):
    monkeypatch.setenv("CORTEX_STORE_PATH", str(tmp_path / "cortex_store.json"))


class _FakeClient:
    def __init__(self):
        self.posts = []

    def conversations_history(self, channel, latest, oldest, inclusive, limit):
        return {
            "messages": [
                {
                    "ts": latest,
                    "text": "Decision: keep the beta invite list capped until support is staffed.",
                    "user": "U2",
                }
            ]
        }

    def chat_getPermalink(self, channel, message_ts):
        return {"ok": True, "permalink": "https://example.slack.com/archives/C1/p1"}

    def chat_postMessage(self, **kwargs):
        self.posts.append(kwargs)
        return {"ok": True, "ts": "200.1"}


def test_brain_reaction_proposes_fact_node_with_approval_buttons():
    client = _FakeClient()
    context = SimpleNamespace(bot_user_id="UBOT")
    event = {
        "reaction": "brain",
        "user": "U1",
        "item": {"type": "message", "channel": "C1", "ts": "100.1"},
    }

    handle_reaction_added(client, context, event, logging.getLogger(__name__))

    assert len(client.posts) == 1
    post = client.posts[0]
    assert post["channel"] == "C1"
    assert post["thread_ts"] == "100.1"
    action_ids = [
        element["action_id"]
        for block in post["blocks"]
        if block.get("type") == "actions"
        for element in block["elements"]
    ]
    assert action_ids == ["approve_brain_node", "reject_brain_node"]

    nodes = brain_store.list_nodes(status="proposed", node_type="fact", limit=10)
    assert len(nodes) == 1
    assert "beta invite" in nodes[0].markdown
    assert "source message" in nodes[0].markdown


def test_non_capture_reaction_is_ignored():
    client = _FakeClient()
    context = SimpleNamespace(bot_user_id="UBOT")
    event = {
        "reaction": "eyes",
        "user": "U1",
        "item": {"type": "message", "channel": "C1", "ts": "100.1"},
    }

    handle_reaction_added(client, context, event, logging.getLogger(__name__))

    assert client.posts == []
    assert brain_store.list_nodes(status="proposed", limit=10) == []
