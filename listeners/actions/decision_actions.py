"""Human-in-the-loop actions for staged Decision Records."""

from __future__ import annotations

from logging import Logger

from slack_bolt import Ack, BoltContext
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from agent.decision_store import decision_store


def handle_write_decision_canvas(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    ack()
    decision_id = body["actions"][0]["value"]
    pending = decision_store.get(decision_id)
    if not pending:
        _ephemeral(client, context, body, "That decision draft expired. Ask Ledger to rebuild it.")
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
                            "text": f":ledger: *Decision Record (fallback)*\n```{pending.markdown[:2800]}```",
                        },
                    }
                ],
            )
            _replace_actions(client, body, f":warning: Canvas write failed (`{err}`); posted fallback record.")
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
                            f":white_check_mark: *Decision Canvas written*\n"
                            f"*{title}*"
                            + (f"\nCanvas id: `{canvas_id}`" if canvas_id else "")
                        ),
                    },
                }
            ],
        )
        decision_store.pop(decision_id)
        _replace_actions(client, body, ":white_check_mark: Canvas written.")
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
