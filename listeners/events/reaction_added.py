"""Capture any Slack message into the company brain with an emoji reaction.

React with :brain: (or another configured capture emoji) on any message and
Cortex proposes a durable brain node from that message, posting Approve / Reject
buttons in-thread. Nothing becomes durable memory until a human approves, so this
stays inside the same permission-native, human-in-the-loop contract as the rest
of Cortex.
"""

from __future__ import annotations

import re
from logging import Logger

from slack_bolt import BoltContext
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from agent.brain_store import brain_store
from agent.pipeline import _brain_blocks

# Reactions that trigger a capture. Kept small and intentional so normal
# reactions never spam the brain.
CAPTURE_EMOJIS = {"brain", "bookmark", "bookmark_tabs", "memo", "pushpin"}


def _fetch_message_text(client: WebClient, channel: str, ts: str) -> str | None:
    try:
        resp = client.conversations_history(
            channel=channel, latest=ts, oldest=ts, inclusive=True, limit=1
        )
        messages = resp.get("messages") or []
        if messages:
            return messages[0].get("text")
    except SlackApiError:
        pass
    # Fallback: the message may live inside a thread.
    try:
        resp = client.conversations_replies(channel=channel, ts=ts, limit=1)
        messages = resp.get("messages") or []
        if messages:
            return messages[0].get("text")
    except SlackApiError:
        return None
    return None


def handle_reaction_added(
    client: WebClient,
    context: BoltContext,
    event: dict,
    logger: Logger,
):
    """On a capture-emoji reaction, propose a brain node from the message."""
    try:
        reaction = event.get("reaction", "")
        if reaction not in CAPTURE_EMOJIS:
            return

        item = event.get("item") or {}
        if item.get("type") != "message":
            return
        channel = item.get("channel")
        ts = item.get("ts")
        if not channel or not ts:
            return

        reactor = event.get("user")
        # Ignore the bot reacting to itself.
        if reactor and context.bot_user_id and reactor == context.bot_user_id:
            return

        text = _fetch_message_text(client, channel, ts)
        if not text or not text.strip():
            return

        clean = re.sub(r"<@[A-Z0-9]+>", "", text).strip()
        clean = re.sub(r"\[demo seed\]\s*", "", clean, flags=re.I).strip()
        if not clean:
            return

        title = clean.split("\n", 1)[0][:80] or "Captured note"
        try:
            link = client.chat_getPermalink(channel=channel, message_ts=ts).get(
                "permalink", ""
            )
        except SlackApiError:
            link = ""

        evidence = f"<{link}|source message>" if link else "captured via reaction"
        markdown = (
            f"# {title}\n\n"
            f"## Captured note\n{clean}\n\n"
            f"## Source\n{evidence}\n\n"
            "---\n"
            f"_Captured with :{reaction}: by <@{reactor}>. Approve to keep it in the "
            "company brain._\n"
        )
        node = brain_store.put(
            node_type="fact",
            title=title,
            markdown=markdown,
            channel_id=channel,
            thread_ts=ts,
            user_id=reactor or "",
            evidence_summary=f"reaction capture (:{reaction}:)",
            status="proposed",
        )
        chat = (
            f":brain: *Capture proposed from a reaction* (:{reaction}:)\n\n"
            f"*{title}*\n{clean[:600]}\n\n"
            f"*Source*\n{evidence}\n\n"
            "*Next*\nApprove to keep this in the company brain, or reject to drop it."
        )
        client.chat_postMessage(
            channel=channel,
            thread_ts=ts,
            text=f"Capture proposed: {title}",
            blocks=_brain_blocks(chat, node.node_id, "fact", title, mode="reaction"),
        )
    except Exception as e:  # never crash the event loop on a reaction
        logger.exception("reaction_added capture failed: %s", e)
