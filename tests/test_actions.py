"""Regression tests: cosmetic UI-update failures must never mask a real
success in the Decision Canvas / brain-approval action handlers.

Isolated from the shared on-disk store via CORTEX_STORE_PATH (see
tests/test_brain_store.py for the same pattern) so these tests are hermetic
and don't collide with other test modules or a real running bot.
"""

import logging
import os
import uuid

os.environ["CORTEX_STORE_PATH"] = f"/tmp/cortex_actions_{uuid.uuid4().hex}.json"

from slack_bolt import BoltContext  # noqa: E402
from slack_sdk.errors import SlackApiError  # noqa: E402

from listeners.actions import brain_actions  # noqa: E402
from listeners.actions import decision_actions  # noqa: E402

# Both action modules import the same disk-backed singletons; using them
# directly (rather than fresh instances) matches how the real handlers see
# the world and keeps setup/assertions simple.
decision_store = decision_actions.decision_store
brain_store = decision_actions.brain_store
assert brain_actions.brain_store is brain_store

logger = logging.getLogger("test_actions")


class FakeWebClient:
    """Minimal double for slack_sdk.WebClient covering the calls the
    decision/brain action handlers make."""

    def __init__(
        self,
        canvas_ok: bool = True,
        canvas_id: str = "Cv123",
        canvas_error: str = "channel_not_found",
        raise_conversations_canvas: bool = True,
        chat_update_exc: Exception | None = None,
    ):
        self.canvas_ok = canvas_ok
        self.canvas_id = canvas_id
        self.canvas_error = canvas_error
        # If True, conversations.canvases.create raises SlackApiError so the
        # handler falls through to the generic canvases.create endpoint --
        # mirrors production behavior on workspaces missing that scope.
        self.raise_conversations_canvas = raise_conversations_canvas
        self.chat_update_exc = chat_update_exc
        self.calls: list[tuple[str, dict]] = []

    def api_call(self, method, params=None, json=None):
        self.calls.append((method, params or json or {}))
        if method == "conversations.canvases.create" and self.raise_conversations_canvas:
            raise SlackApiError(
                "missing_scope", response={"ok": False, "error": "missing_scope"}
            )
        if self.canvas_ok:
            return {"ok": True, "canvas_id": self.canvas_id}
        return {"ok": False, "error": self.canvas_error}

    def chat_postMessage(self, **kwargs):
        self.calls.append(("chat_postMessage", kwargs))
        return {"ok": True}

    def chat_postEphemeral(self, **kwargs):
        self.calls.append(("chat_postEphemeral", kwargs))
        return {"ok": True}

    def chat_update(self, **kwargs):
        self.calls.append(("chat_update", kwargs))
        if self.chat_update_exc:
            raise self.chat_update_exc
        return {"ok": True}

    def views_publish(self, **kwargs):
        self.calls.append(("views_publish", kwargs))
        return {"ok": True}

    # -- assertion helpers --
    def calls_named(self, name: str) -> list[dict]:
        return [payload for n, payload in self.calls if n == name]

    def ephemeral_texts(self) -> list[str]:
        return [p.get("text", "") for p in self.calls_named("chat_postEphemeral")]


def _noop_ack():
    return None


def _body(action_value: str, thread_ts: str = "100.1") -> dict:
    return {
        "actions": [{"value": action_value}],
        "channel": {"id": "C1"},
        "message": {"ts": "200.2", "thread_ts": thread_ts, "blocks": []},
        "user": {"id": "U1"},
    }


def _context() -> BoltContext:
    return BoltContext({"channel_id": "C1", "user_id": "U1"})


def _message_not_found_error() -> SlackApiError:
    return SlackApiError(
        "message_not_found", response={"ok": False, "error": "message_not_found"}
    )


# ---------------------------------------------------------------------------
# handle_write_decision_canvas
# ---------------------------------------------------------------------------


def test_write_decision_canvas_reports_success_despite_chat_update_failure():
    """The reported bug: canvas write + brain approve succeed, but the
    cosmetic chat.update (button replace) raises message_not_found. The user
    must still see success, not 'Failed to write canvas'."""
    decision_id = decision_store.put(
        title="Kill Gizmo",
        markdown="# Decision\nKill it",
        channel_id="C1",
        thread_ts="100.1",
        user_id="U1",
    )

    client = FakeWebClient(canvas_ok=True, chat_update_exc=_message_not_found_error())
    body = _body(decision_id)
    context = _context()

    decision_actions.handle_write_decision_canvas(
        ack=_noop_ack, body=body, client=client, context=context, logger=logger
    )

    # Canvas create was actually attempted.
    assert any(name == "conversations.canvases.create" for name, _ in client.calls)
    # No "failed" ephemeral was sent to the user.
    assert not any("failed" in t.lower() for t in client.ephemeral_texts())
    # chat.update was tried and raised, proving the fallback path engaged.
    assert client.calls_named("chat_update")
    # Brain ends up with an approved decision node.
    approved = brain_store.list_nodes(status="approved", node_type="decision")
    assert any("Kill Gizmo" in n.title for n in approved)
    # Decision draft consumed.
    assert decision_store.get(decision_id) is None


def test_write_decision_canvas_falls_back_when_canvas_api_unavailable():
    """Both canvas endpoints fail (ok=False, no exception): durable
    thread-post fallback must be posted and the brain node still approved."""
    decision_id = decision_store.put(
        title="Sunset Widget",
        markdown="# Decision\nSunset it",
        channel_id="C1",
        thread_ts="100.1",
        user_id="U1",
    )

    client = FakeWebClient(canvas_ok=False, canvas_error="canvas_not_available")
    body = _body(decision_id)
    context = _context()

    decision_actions.handle_write_decision_canvas(
        ack=_noop_ack, body=body, client=client, context=context, logger=logger
    )

    fallback_posts = [
        p
        for p in client.calls_named("chat_postMessage")
        if "Durable Decision Record" in p.get("text", "")
    ]
    assert fallback_posts, "expected a durable thread-post fallback"

    approved = brain_store.list_nodes(status="approved", node_type="decision")
    assert any("Sunset Widget" in n.title for n in approved)
    assert not any("failed to write canvas" in t.lower() for t in client.ephemeral_texts())


def test_write_decision_canvas_recovers_draft_from_brain_store_only():
    """decision_store missed the draft (e.g. reload), but brain_store still
    has the proposed node -> handler recovers it and writes the canvas."""
    node = brain_store.put(
        node_type="decision",
        title="Deprecate API v1",
        markdown="# Decision\nDeprecate it",
        channel_id="C1",
        thread_ts="100.1",
        user_id="U1",
        status="proposed",
    )
    assert decision_store.get(node.node_id) is None  # confirm not in decision_store

    client = FakeWebClient(canvas_ok=True)
    body = _body(node.node_id)
    context = _context()

    decision_actions.handle_write_decision_canvas(
        ack=_noop_ack, body=body, client=client, context=context, logger=logger
    )

    assert any(name == "conversations.canvases.create" for name, _ in client.calls)
    assert not any("not found" in t.lower() for t in client.ephemeral_texts())
    assert brain_store.get(node.node_id).status == "approved"


def test_write_decision_canvas_reports_genuine_failure():
    """If the canvas AND the durable fallback both genuinely fail (raise),
    the user must see a real failure message, and the draft is preserved."""
    decision_id = decision_store.put(
        title="Retire Feature X",
        markdown="# Decision\nRetire it",
        channel_id="C1",
        thread_ts="100.1",
        user_id="U1",
    )

    class ExplodingClient(FakeWebClient):
        def chat_postMessage(self, **kwargs):
            # Simulate the durable-fallback post itself failing.
            raise SlackApiError("channel_not_found", response={"ok": False})

    client = ExplodingClient(canvas_ok=False, canvas_error="canvas_not_available")
    body = _body(decision_id)
    context = _context()

    decision_actions.handle_write_decision_canvas(
        ack=_noop_ack, body=body, client=client, context=context, logger=logger
    )

    assert any("failed to write canvas" in t.lower() for t in client.ephemeral_texts())
    # Draft was never popped since the write genuinely failed.
    assert decision_store.get(decision_id) is not None


# ---------------------------------------------------------------------------
# handle_approve_brain_node
# ---------------------------------------------------------------------------


def test_approve_brain_node_reports_success_despite_chat_update_failure():
    """Same regression as above, for the brain-approve handler: canvas +
    approve succeed, chat.update (button replace) raises -> still success."""
    node = brain_store.put(
        node_type="sop",
        title="Incident Response SOP",
        markdown="# SOP\nSteps...",
        channel_id="C1",
        thread_ts="100.1",
        user_id="U1",
        status="proposed",
    )

    client = FakeWebClient(canvas_ok=True, chat_update_exc=_message_not_found_error())
    body = _body(node.node_id)
    context = _context()

    brain_actions.handle_approve_brain_node(
        ack=_noop_ack, body=body, client=client, context=context, logger=logger
    )

    assert any(name == "conversations.canvases.create" for name, _ in client.calls)
    assert not any("approve failed" in t.lower() for t in client.ephemeral_texts())
    assert client.calls_named("chat_update")
    assert brain_store.get(node.node_id).status == "approved"


def test_approve_brain_node_falls_back_when_canvas_api_unavailable():
    """Both canvas endpoints fail: durable thread-post fallback must be
    posted and the node still marked approved."""
    node = brain_store.put(
        node_type="fact",
        title="Q3 revenue baseline",
        markdown="# Fact\nBaseline established",
        channel_id="C1",
        thread_ts="100.1",
        user_id="U1",
        status="proposed",
    )

    client = FakeWebClient(canvas_ok=False, canvas_error="canvas_not_available")
    body = _body(node.node_id)
    context = _context()

    brain_actions.handle_approve_brain_node(
        ack=_noop_ack, body=body, client=client, context=context, logger=logger
    )

    fallback_posts = [
        p for p in client.calls_named("chat_postMessage") if "Canvas API" in p.get("text", "")
    ]
    assert fallback_posts, "expected a durable thread-post fallback"
    assert brain_store.get(node.node_id).status == "approved"
    assert not any("approve failed" in t.lower() for t in client.ephemeral_texts())


def test_approve_brain_node_reports_genuine_failure():
    """If both canvas endpoints AND the durable fallback raise, the approval
    genuinely failed and the node must stay proposed, not approved."""
    node = brain_store.put(
        node_type="risk",
        title="Vendor lock-in risk",
        markdown="# Risk\nDetails",
        channel_id="C1",
        thread_ts="100.1",
        user_id="U1",
        status="proposed",
    )

    class ExplodingClient(FakeWebClient):
        def chat_postMessage(self, **kwargs):
            raise SlackApiError("channel_not_found", response={"ok": False})

    client = ExplodingClient(canvas_ok=False, canvas_error="canvas_not_available")
    body = _body(node.node_id)
    context = _context()

    brain_actions.handle_approve_brain_node(
        ack=_noop_ack, body=body, client=client, context=context, logger=logger
    )

    assert any("approve failed" in t.lower() for t in client.ephemeral_texts())
    assert brain_store.get(node.node_id).status == "proposed"
