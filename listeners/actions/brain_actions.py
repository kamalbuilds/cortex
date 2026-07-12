"""Human approval for company-brain nodes → Canvas."""

from __future__ import annotations

from logging import Logger

from slack_bolt import Ack, BoltContext
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from agent.brain_store import brain_store
from listeners.views.app_home_builder import build_app_home_view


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
    canvas_id = None

    try:
        try:
            resp = client.api_call(
                "conversations.canvases.create",
                params={
                    "channel_id": channel_id,
                    "title": title[:100],
                    "document_content": {
                        "type": "markdown",
                        "markdown": node.markdown,
                    },
                },
            )
        except SlackApiError:
            resp = client.api_call(
                "canvases.create",
                json={
                    "title": title[:100],
                    "document_content": {
                        "type": "markdown",
                        "markdown": node.markdown,
                    },
                },
            )

        if resp.get("ok"):
            canvas_id = (
                resp.get("canvas_id")
                or (resp.get("canvas") or {}).get("id")
                or resp.get("id")
            )
            brain_store.approve(node_id, canvas_id=str(canvas_id) if canvas_id else None)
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
            _replace_actions(client, body, ":white_check_mark: Approved → brain + Canvas.")
            return

        # Fallback: durable thread post, still mark approved
        err = resp.get("error", "unknown_error")
        client.chat_postMessage(
            channel=channel_id,
            thread_ts=thread_ts,
            text=f"Brain node approved (Canvas API `{err}`). Record below.",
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
        _replace_actions(
            client, body, f":warning: Canvas failed (`{err}`); approved brain with thread fallback."
        )
    except Exception as e:
        logger.exception("approve_brain_node failed")
        _ephemeral(client, context, body, f"Approve failed: {e}")


def handle_reject_brain_node(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    ack()
    node_id = body["actions"][0]["value"]
    node = brain_store.reject(node_id)
    if not node:
        _ephemeral(client, context, body, "That draft was already gone.")
        return
    try:
        _replace_actions(client, body, f":wastebasket: Rejected brain node: {node.title}")
    except Exception as e:
        logger.exception("reject_brain_node UI update failed")
        _ephemeral(client, context, body, f"Rejected; UI update failed: {e}")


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


def _replace_actions(client: WebClient, body: dict, status_text: str) -> None:
    channel = body.get("channel", {}).get("id")
    ts = body.get("message", {}).get("ts")
    if not channel or not ts:
        return
    original_blocks = body.get("message", {}).get("blocks") or []
    kept = [b for b in original_blocks if b.get("type") != "actions"]
    kept.append(
        {
            "type": "context",
            "elements": [{"type": "mrkdwn", "text": status_text}],
        }
    )
    client.chat_update(channel=channel, ts=ts, text=status_text, blocks=kept)
