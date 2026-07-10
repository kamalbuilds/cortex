"""Human-in-the-loop actions for staged Decision Records."""

from __future__ import annotations

from logging import Logger

from slack_bolt import Ack, BoltContext
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from agent.brain_store import brain_store
from agent.decision_store import decision_store


def _promote_decision_to_brain(title: str, markdown: str, canvas_id: str | None) -> None:
    """Mark matching proposed decision brain node approved, or insert approved node."""
    for node in brain_store.list_nodes(status="proposed", node_type="decision", limit=30):
        if node.title == title or node.title.startswith(title[:40]):
            brain_store.force_approve(node.node_id, canvas_id=canvas_id)
            return
    node = brain_store.put(
        node_type="decision",
        title=title,
        markdown=markdown,
        channel_id="",
        thread_ts="",
        user_id="",
        evidence_summary="Approved via Decision Canvas write",
        status="approved",
    )
    if canvas_id:
        brain_store.force_approve(node.node_id, canvas_id=canvas_id)


def handle_write_decision_canvas(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    ack()
    decision_id = body["actions"][0]["value"]
    pending = decision_store.get(decision_id)
    # Recover from disk-backed brain if decision store missed a reload edge case
    if not pending:
        node = brain_store.get(decision_id)
        if node and node.markdown:
            from agent.decision_store import PendingDecision

            pending = PendingDecision(
                decision_id=decision_id,
                title=node.title,
                markdown=node.markdown,
                channel_id=node.channel_id or (context.channel_id or ""),
                thread_ts=node.thread_ts
                or body.get("message", {}).get("thread_ts")
                or "",
                user_id=node.user_id or (context.user_id or ""),
            )
            decision_store.put(
                title=pending.title,
                markdown=pending.markdown,
                channel_id=pending.channel_id,
                thread_ts=pending.thread_ts,
                user_id=pending.user_id,
                decision_id=decision_id,
            )
    if not pending:
        _ephemeral(
            client,
            context,
            body,
            "That decision draft was not found. Ask Cortex again: "
            "`Why did we kill project Gizmo?` then click Write Decision Canvas.",
        )
        return

    title = f"Decision: {pending.title}"
    channel_id = context.channel_id or pending.channel_id
    thread_ts = body.get("message", {}).get("thread_ts") or pending.thread_ts

    try:
        # Prefer conversations.canvases.create so the canvas lives on the channel.
        try:
            resp = client.api_call(
                "conversations.canvases.create",
                params={
                    "channel_id": channel_id,
                    "title": title,
                    "document_content": {
                        "type": "markdown",
                        "markdown": pending.markdown,
                    },
                },
            )
        except SlackApiError:
            resp = client.api_call(
                "canvases.create",
                json={
                    "title": title,
                    "document_content": {
                        "type": "markdown",
                        "markdown": pending.markdown,
                    },
                },
            )

        if not resp.get("ok"):
            err = resp.get("error", "unknown_error")
            # Fallback: post markdown as a durable thread message.
            client.chat_postMessage(
                channel=channel_id,
                thread_ts=thread_ts,
                text=f"Canvas API unavailable (`{err}`). Durable Decision Record below.",
                blocks=[
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f":brain: *Decision Record (fallback)*\n```{pending.markdown[:2800]}```",
                        },
                    }
                ],
            )
            _promote_decision_to_brain(pending.title, pending.markdown, None)
            decision_store.pop(decision_id)
            _replace_actions(
                client,
                body,
                f":warning: Canvas write failed (`{err}`); brain updated with fallback record.",
            )
            return

        canvas_id = (
            resp.get("canvas_id")
            or (resp.get("canvas") or {}).get("id")
            or resp.get("id")
        )
        client.chat_postMessage(
            channel=channel_id,
            thread_ts=thread_ts,
            text=f"Decision Canvas created: {title}",
            blocks=[
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": (
                            f":white_check_mark: *Decision Canvas written + company brain updated*\n"
                            f"*{title}*"
                            + (f"\nCanvas id: `{canvas_id}`" if canvas_id else "")
                        ),
                    },
                }
            ],
        )
        _promote_decision_to_brain(
            pending.title, pending.markdown, str(canvas_id) if canvas_id else None
        )
        decision_store.pop(decision_id)
        _replace_actions(client, body, ":white_check_mark: Canvas written · brain approved.")
    except Exception as e:
        logger.exception("write_decision_canvas failed")
        _ephemeral(client, context, body, f"Failed to write canvas: {e}")


def handle_post_decision_summary(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    ack()
    decision_id = body["actions"][0]["value"]
    pending = decision_store.get(decision_id)
    if not pending:
        _ephemeral(client, context, body, "That decision draft expired. Ask Ledger to rebuild it.")
        return

    channel_id = context.channel_id or pending.channel_id
    thread_ts = body.get("message", {}).get("thread_ts") or pending.thread_ts
    # Post a trimmed summary (first ~3500 chars of markdown as mrkdwn-ish text)
    text = pending.markdown
    if len(text) > 3500:
        text = text[:3500] + "\n…(truncated)"

    try:
        client.chat_postMessage(
            channel=channel_id,
            thread_ts=thread_ts,
            text=f"Decision Record: {pending.title}",
            blocks=[
                {
                    "type": "section",
                    "text": {"type": "mrkdwn", "text": f":ledger: *{pending.title}*\n{text}"},
                }
            ],
        )
        _replace_actions(client, body, ":white_check_mark: Summary posted in thread.")
    except Exception as e:
        logger.exception("post_decision_summary failed")
        _ephemeral(client, context, body, f"Failed to post summary: {e}")


def handle_discard_decision(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    ack()
    decision_id = body["actions"][0]["value"]
    decision_store.pop(decision_id)
    try:
        _replace_actions(client, body, ":wastebasket: Decision draft discarded.")
    except Exception as e:
        logger.exception("discard_decision failed")
        _ephemeral(client, context, body, f"Discarded locally; UI update failed: {e}")


def _ephemeral(client: WebClient, context: BoltContext, body: dict, text: str) -> None:
    channel = context.channel_id or body.get("channel", {}).get("id")
    user = context.user_id or body.get("user", {}).get("id")
    if channel and user:
        client.chat_postEphemeral(channel=channel, user=user, text=text)


def _replace_actions(client: WebClient, body: dict, status_text: str) -> None:
    """Disable buttons by replacing the message actions with a status line."""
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
    client.chat_update(
        channel=channel,
        ts=ts,
        text=status_text,
        blocks=kept,
    )
