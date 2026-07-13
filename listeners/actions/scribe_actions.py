"""Confirm / discard Scribe action items into the company brain."""

from __future__ import annotations

import json
import urllib.request
from logging import Logger

from slack_bolt import Ack, BoltContext
from slack_sdk import WebClient

from agent.brain_store import brain_store


def handle_confirm_action_item(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    ack()
    node_id = body["actions"][0]["value"]
    node = brain_store.get(node_id)
    if not node:
        _ephemeral(
            client,
            context,
            body,
            "That action item draft was not found (expired or already handled).",
        )
        return
    if node.status != "proposed":
        _ephemeral(client, context, body, f"Action item already `{node.status}`.")
        return

    approved = brain_store.approve(node_id)
    if not approved:
        _ephemeral(client, context, body, "Could not approve that action item.")
        return

    channel_id = context.channel_id or node.channel_id
    thread_ts = body.get("message", {}).get("thread_ts") or node.thread_ts
    try:
        client.chat_postMessage(
            channel=channel_id,
            thread_ts=thread_ts or None,
            text=f"Action item confirmed: {node.title}",
            blocks=[
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": (
                            f":white_check_mark: *Action item approved into company brain*\n"
                            f"*{node.title}*\n"
                            f"id `{node_id}`"
                        ),
                    },
                }
            ],
        )
    except Exception as e:
        logger.warning("confirm_action_item confirmation post failed: %s", e)

    _replace_actions(
        client,
        body,
        f":white_check_mark: Action item confirmed · id `{node_id}`",
        logger,
    )


def handle_discard_action_item(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    ack()
    node_id = body["actions"][0]["value"]
    node = brain_store.get(node_id)
    if node and node.status == "proposed":
        brain_store.reject(node_id)
    _replace_actions(
        client,
        body,
        f":wastebasket: Action item discarded · id `{node_id}`",
        logger,
    )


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
    """Replace the message's actions with a status line (cosmetic; never raises)."""
    channel = body.get("channel", {}).get("id")
    ts = body.get("message", {}).get("ts")
    original_blocks = body.get("message", {}).get("blocks") or []
    # Keep non-actions blocks; drop only the actions block that was clicked.
    action_block_id = (body.get("actions") or [{}])[0].get("block_id")
    kept = []
    for b in original_blocks:
        if b.get("type") == "actions" and (
            not action_block_id or b.get("block_id") == action_block_id
        ):
            continue
        if b.get("type") == "actions":
            # different actions block (e.g. decision vs another AI) — keep
            kept.append(b)
            continue
        kept.append(b)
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
                logger.warning("scribe _replace_actions chat_update failed: %s", e)

    response_url = body.get("response_url")
    if response_url:
        try:
            _post_to_response_url(response_url, status_text, kept)
            return
        except Exception as e:
            if logger:
                logger.warning("scribe _replace_actions response_url failed: %s", e)

    user = body.get("user", {}).get("id")
    if channel and user:
        try:
            client.chat_postEphemeral(channel=channel, user=user, text=status_text)
        except Exception as e:
            if logger:
                logger.warning("scribe _replace_actions ephemeral failed: %s", e)
