"""Real-Time Search (RTS) tool via assistant.search.context.

Never stores raw Slack search results outside the current turn.
Privacy: zero-copy / no training use of retrieved content.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from agents import function_tool
from agents.run_context import RunContextWrapper
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from agent.deps import AgentDeps

logger = logging.getLogger(__name__)


def _client_for_search(deps: AgentDeps) -> tuple[WebClient, dict[str, Any]]:
    """Prefer user token (no action_token). Fall back to bot + action_token."""
    extra: dict[str, Any] = {}
    if deps.user_token:
        return WebClient(token=deps.user_token), extra
    if deps.action_token:
        extra["action_token"] = deps.action_token
    return deps.client, extra


def _format_results(payload: dict[str, Any]) -> str:
    results = payload.get("results") or {}
    messages = results.get("messages") or []
    files = results.get("files") or []
    channels = results.get("channels") or []
    users = results.get("users") or []

    if not any([messages, files, channels, users]):
        return (
            "No matching workspace context found. Try a more specific natural-language "
            "question (e.g. 'Why did we kill project Gizmo?') or broaden channel access."
        )

    lines: list[str] = []
    lines.append("## RTS search results (permission-scoped, live)")
    lines.append(
        "_Do not invent citations. Only use permalinks and quotes present below._\n"
    )

    if messages:
        lines.append(f"### Messages ({len(messages)})")
        for i, msg in enumerate(messages[:15], 1):
            author = msg.get("author_name") or msg.get("author_user_id") or "unknown"
            channel = msg.get("channel_name") or msg.get("channel_id") or "?"
            content = (msg.get("content") or msg.get("text") or "").strip()
            if len(content) > 500:
                content = content[:500] + "…"
            permalink = msg.get("permalink") or ""
            ts = msg.get("message_ts") or msg.get("ts") or ""
            channel_id = msg.get("channel_id") or ""
            thread_ts = msg.get("thread_ts") or ""
            lines.append(
                f"{i}. **{author}** in `#{channel}` "
                f"(channel_id={channel_id}, message_ts={ts}, thread_ts={thread_ts})\n"
                f"   {content}\n"
                f"   link: {permalink}"
            )
            ctx = msg.get("context_messages") or {}
            before = ctx.get("before") or []
            after = ctx.get("after") or []
            if before or after:
                lines.append("   context:")
                for c in before[-2:]:
                    lines.append(
                        f"     - before {c.get('author_name', c.get('user_id', ''))}: "
                        f"{(c.get('text') or '')[:200]}"
                    )
                for c in after[:2]:
                    lines.append(
                        f"     - after {c.get('author_name', c.get('user_id', ''))}: "
                        f"{(c.get('text') or '')[:200]}"
                    )

    if files:
        lines.append(f"\n### Files ({len(files)})")
        for i, f in enumerate(files[:8], 1):
            name = f.get("name") or f.get("title") or "file"
            permalink = f.get("permalink") or f.get("url") or ""
            lines.append(f"{i}. {name} — {permalink}")

    if channels:
        lines.append(f"\n### Channels ({len(channels)})")
        for i, ch in enumerate(channels[:8], 1):
            name = ch.get("name") or ch.get("channel_name") or ch.get("id")
            lines.append(f"{i}. #{name}")

    if users:
        lines.append(f"\n### Users ({len(users)})")
        for i, u in enumerate(users[:8], 1):
            name = u.get("full_name") or u.get("name") or u.get("user_id")
            title = u.get("title") or ""
            lines.append(f"{i}. {name} {f'({title})' if title else ''}".rstrip())

    # Cap total tool output size for the model context.
    text = "\n".join(lines)
    if len(text) > 12000:
        text = text[:12000] + "\n…[truncated for model context]"
    return text


@function_tool
async def search_workspace_context(
    wrapper: RunContextWrapper[AgentDeps],
    query: str,
    content_types: str = "messages,files",
    include_private: bool = True,
) -> str:
    """Search live Slack workspace context with the Real-Time Search (RTS) API.

    Use natural-language questions for semantic search when available
    (e.g. "Why did we kill project Gizmo?", "What did we decide about pricing?").
    Prefer this tool before answering any decision, status, or institutional-memory question.

    Args:
        query: Natural-language or keyword query. Prefer full questions ending with ?.
        content_types: Comma-separated subset of: messages, files, channels, users.
        include_private: When true, request private/mpim/im channel types (user-token scopes permitting).
    """
    deps = wrapper.context
    client, extra = _client_for_search(deps)

    types = [t.strip() for t in content_types.split(",") if t.strip()]
    if not types:
        types = ["messages", "files"]

    channel_types = ["public_channel"]
    if include_private:
        channel_types.extend(["private_channel", "mpim", "im"])

    params: dict[str, Any] = {
        "query": query,
        "content_types": types,
        "channel_types": channel_types,
        "include_context_messages": True,
        "limit": 15,
        **extra,
    }

    try:
        # Typed helper may not exist on all slack-sdk versions; api_call is reliable.
        resp = client.api_call("assistant.search.context", params=params)
        if not resp.get("ok"):
            err = resp.get("error", "unknown_error")
            logger.warning("RTS search failed: %s", err)
            return (
                f"RTS search failed: `{err}`. "
                "Ensure the app has search:read.* scopes and the user connected OAuth "
                "(or that action_token is present for bot-token searches)."
            )
        return _format_results(resp.data if hasattr(resp, "data") else dict(resp))
    except SlackApiError as e:
        logger.exception("RTS SlackApiError")
        return f"RTS search error: {e.response.get('error', str(e))}"
    except Exception as e:
        logger.exception("RTS unexpected error")
        return f"RTS search error: {e}"


@function_tool
async def expand_thread(
    wrapper: RunContextWrapper[AgentDeps],
    channel_id: str,
    thread_ts: str,
) -> str:
    """Expand a full Slack thread for decision reconstruction.

    Call after search_workspace_context when a message has a thread_ts and you need
    the complete discussion, not just the matched snippet.

    Args:
        channel_id: Slack channel ID (e.g. C01234567).
        thread_ts: Parent thread timestamp from search results.
    """
    deps = wrapper.context
    client = WebClient(token=deps.user_token) if deps.user_token else deps.client

    try:
        resp = client.conversations_replies(
            channel=channel_id,
            ts=thread_ts,
            limit=50,
            inclusive=True,
        )
        messages = resp.get("messages") or []
        if not messages:
            return "No messages found in that thread (or no access)."

        lines = [f"## Thread {channel_id}/{thread_ts} ({len(messages)} messages)\n"]
        for m in messages:
            user = m.get("user") or m.get("username") or "unknown"
            text = (m.get("text") or "").strip()
            if len(text) > 400:
                text = text[:400] + "…"
            ts = m.get("ts", "")
            lines.append(f"- [{ts}] <@{user}>: {text}")

        out = "\n".join(lines)
        if len(out) > 10000:
            out = out[:10000] + "\n…[truncated]"
        return out
    except SlackApiError as e:
        return f"Could not expand thread: {e.response.get('error', str(e))}"


@function_tool
async def check_search_capabilities(
    wrapper: RunContextWrapper[AgentDeps],
) -> str:
    """Report whether semantic (Slack AI) search is available for this workspace."""
    deps = wrapper.context
    client, extra = _client_for_search(deps)
    try:
        resp = client.api_call("assistant.search.info", params=extra or {})
        return json.dumps(dict(resp), indent=2, default=str)[:4000]
    except Exception as e:
        return f"assistant.search.info unavailable: {e}"
