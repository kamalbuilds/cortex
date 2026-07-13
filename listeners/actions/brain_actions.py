"""Human approval for company-brain nodes → Canvas."""

from __future__ import annotations

import json
import urllib.request
from logging import Logger

from slack_bolt import Ack, BoltContext
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from agent.brain_store import brain_store
from agent.canvas_md import to_canvas_markdown
from listeners.views.app_home_builder import build_app_home_view


def _create_canvas(client: WebClient, channel_id: str, title: str, markdown: str) -> dict:
    """Create a Canvas, preferring the channel-scoped endpoint.

    Returns the raw Slack API response (which may have ``ok: False``). Raises
    only if both the channel-scoped and generic endpoints raise, which callers
    treat as a genuine, critical failure. Slack mrkdwn in ``markdown`` is
    normalized to standard Markdown so the Canvas renders links and bold.
    """
    markdown = to_canvas_markdown(markdown)
    try:
        return client.api_call(
            "conversations.canvases.create",
            params={
                "channel_id": channel_id,
                "title": title[:100],
                "document_content": {"type": "markdown", "markdown": markdown},
            },
        )
    except SlackApiError:
        return client.api_call(
            "canvases.create",
            json={
                "title": title[:100],
                "document_content": {"type": "markdown", "markdown": markdown},
            },
        )


def handle_approve_brain_node(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    ack()
    node_id = body["actions"][0]["value"]
    node = brain_store.get(node_id)
    if not node:
        _ephemeral(client, context, body, "That brain draft expired. Ask Cortex to rebuild it.")
        return
    if node.status != "proposed":
        _ephemeral(client, context, body, f"Node already `{node.status}`.")
        return

    channel_id = context.channel_id or node.channel_id
    thread_ts = body.get("message", {}).get("thread_ts") or node.thread_ts
    title = f"[{node.node_type}] {node.title}"

    # --- Critical path: Canvas write (or durable fallback) + brain approve. ---
    # A failure here means the approval genuinely did not go through.
    canvas_id: str | None = None
    fallback_err: str | None = None
    try:
        resp = _create_canvas(client, channel_id, title, node.markdown)
        if resp.get("ok"):
            raw_canvas_id = (
                resp.get("canvas_id")
                or (resp.get("canvas") or {}).get("id")
                or resp.get("id")
            )
            canvas_id = str(raw_canvas_id) if raw_canvas_id else None
            brain_store.approve(node_id, canvas_id=canvas_id)
        else:
            # Canvas API unavailable: fall back to a durable thread post so the
            # record is never lost. Still part of the critical path -- if this
            # also fails, the approval genuinely failed.
            fallback_err = resp.get("error", "unknown_error")
            client.chat_postMessage(
                channel=channel_id,
                thread_ts=thread_ts,
                text=f"Brain node approved (Canvas API `{fallback_err}`). Record below.",
                blocks=[
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f":brain: *{title}*\n```{node.markdown[:2800]}```",
                        },
                    }
                ],
            )
            brain_store.approve(node_id, canvas_id=None)
    except Exception as e:
        logger.exception("approve_brain_node critical path failed")
        _ephemeral(client, context, body, f"Approve failed: {e}")
        return

    # --- Cosmetic follow-ups: never let these undo the success above. ---
    if fallback_err is None:
        try:
            client.chat_postMessage(
                channel=channel_id,
                thread_ts=thread_ts,
                text=f"Brain node approved: {node.title}",
                blocks=[
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": (
                                f":white_check_mark: *Approved into company brain*\n"
                                f"*[{node.node_type}]* {node.title}\n"
                                + (f"Canvas: `{canvas_id}`" if canvas_id else "Canvas written.")
                            ),
                        },
                    }
                ],
            )
        except Exception as e:
            logger.warning("approve_brain_node confirmation post failed: %s", e)
        status_text = ":white_check_mark: Approved → brain + Canvas."
    else:
        status_text = (
            f":warning: Canvas failed (`{fallback_err}`); approved brain with thread fallback."
        )

    _replace_actions(client, body, status_text, logger)


def handle_reject_brain_node(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    ack()
    node_id = body["actions"][0]["value"]
    node = brain_store.reject(node_id)
    if not node:
        _ephemeral(client, context, body, "That draft was already gone.")
        return
    _replace_actions(client, body, f":wastebasket: Rejected brain node: {node.title}", logger)


def handle_export_brain(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    """App Home control: DM the requester a text export of the company brain."""
    ack()
    user = context.user_id or body.get("user", {}).get("id")
    approved = brain_store.list_nodes(status="approved", limit=500)
    proposed = brain_store.list_nodes(status="proposed", limit=500)

    lines = ["*Company brain export*", ""]
    if approved:
        lines.append(f"*Approved ({len(approved)})*")
        for n in approved:
            lines.append(f"- [{n.node_type}] {n.title} (`{n.node_id}`)")
    else:
        lines.append("_No approved nodes yet._")
    lines.append("")
    if proposed:
        lines.append(f"*Pending approval ({len(proposed)})*")
        for n in proposed:
            lines.append(f"- [{n.node_type}] {n.title} (`{n.node_id}`)")
    else:
        lines.append("_Nothing pending approval._")

    text = "\n".join(lines)[:3900]
    try:
        if user:
            client.chat_postMessage(channel=user, text=text)
        else:
            logger.warning("export_brain: no user id in context or body")
    except Exception as e:
        logger.exception("export_brain failed")
        _ephemeral(client, context, body, f"Export failed: {e}")


def handle_clear_brain(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    """App Home control: reject every approved/proposed node (soft clear, auditable)."""
    ack()
    user = context.user_id or body.get("user", {}).get("id")
    nodes = brain_store.list_nodes(
        status="approved", limit=500
    ) + brain_store.list_nodes(status="proposed", limit=500)

    cleared = 0
    for n in nodes:
        if brain_store.reject(n.node_id):
            cleared += 1

    try:
        if user:
            client.chat_postMessage(
                channel=user,
                text=(
                    f"Cleared {cleared} brain node(s). They are marked rejected, "
                    "not deleted, and can be recovered by node id if needed."
                ),
            )
            view = build_app_home_view()
            client.views_publish(user_id=user, view=view)
    except Exception as e:
        logger.exception("clear_brain failed")
        _ephemeral(client, context, body, f"Clear failed: {e}")


def _ephemeral(client: WebClient, context: BoltContext, body: dict, text: str) -> None:
    channel = context.channel_id or body.get("channel", {}).get("id")
    user = context.user_id or body.get("user", {}).get("id")
    if channel and user:
        client.chat_postEphemeral(channel=channel, user=user, text=text)


def _post_to_response_url(response_url: str, status_text: str, blocks: list[dict]) -> None:
    payload = json.dumps(
        {"replace_original": True, "text": status_text, "blocks": blocks}
    ).encode("utf-8")
    req = urllib.request.Request(
        response_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        resp.read()


def _replace_actions(
    client: WebClient, body: dict, status_text: str, logger: Logger | None = None
) -> None:
    """Disable buttons by replacing the message actions with a status line.

    This is purely cosmetic UI cleanup and must NEVER raise: a failure here
    (e.g. `chat.update` returning `message_not_found`) must not be mistaken
    for the underlying action (canvas write, brain approve, etc.) failing.
    Falls back to the interaction's `response_url`, then a plain ephemeral
    note, then just logs.
    """
    channel = body.get("channel", {}).get("id")
    ts = body.get("message", {}).get("ts")
    original_blocks = body.get("message", {}).get("blocks") or []
    kept = [b for b in original_blocks if b.get("type") != "actions"]
    kept.append(
        {
            "type": "context",
            "elements": [{"type": "mrkdwn", "text": status_text}],
        }
    )

    if channel and ts:
        try:
            client.chat_update(channel=channel, ts=ts, text=status_text, blocks=kept)
            return
        except Exception as e:
            if logger:
                logger.warning("_replace_actions: chat_update failed, falling back: %s", e)

    response_url = body.get("response_url")
    if response_url:
        try:
            _post_to_response_url(response_url, status_text, kept)
            return
        except Exception as e:
            if logger:
                logger.warning("_replace_actions: response_url fallback failed: %s", e)

    user = body.get("user", {}).get("id")
    if channel and user:
        try:
            client.chat_postEphemeral(channel=channel, user=user, text=status_text)
            return
        except Exception as e:
            if logger:
                logger.warning("_replace_actions: ephemeral fallback failed: %s", e)

    if logger:
        logger.warning("_replace_actions: no way to surface status update: %s", status_text)
