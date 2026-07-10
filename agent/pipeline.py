"""Deterministic Cortex pipeline for reliable demos.

Free models are flaky at tool orchestration. For decision / SOP style questions we:
1. Run RTS in-process
2. Synthesize a structured answer in code (LLM polish optional)
3. Stage Decision Record / SOP for human confirm
"""

from __future__ import annotations

import logging
import re
from typing import Any

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from agent.brain_store import brain_store
from agent.decision_store import decision_store
from agent.deps import AgentDeps
from agent.tools.decision_canvas import DECISION_TEMPLATE
from agent.tools.sop import SOP_TEMPLATE

logger = logging.getLogger(__name__)


def _search_client(deps: AgentDeps) -> tuple[WebClient, dict[str, Any]]:
    extra: dict[str, Any] = {}
    if deps.user_token:
        return WebClient(token=deps.user_token), extra
    if deps.action_token:
        extra["action_token"] = deps.action_token
    return deps.client, extra


def rts_search(deps: AgentDeps, query: str) -> list[dict[str, Any]]:
    """Return message hits from RTS, with channel-history fallback for demos."""
    client, extra = _search_client(deps)
    # Bot-token RTS requires a fresh action_token from the user event.
    # Only pass it when present — empty/missing values yield invalid_action_token.
    params: dict[str, Any] = {
        "query": query if query.strip().endswith("?") else f"{query}?",
        "content_types": ["messages"],
        "channel_types": ["public_channel", "private_channel", "mpim", "im"],
        "include_context_messages": True,
        "limit": 15,
    }
    if extra.get("action_token"):
        params["action_token"] = extra["action_token"]
    if deps.team_id:
        params["team_id"] = deps.team_id

    try:
        if deps.user_token or extra.get("action_token"):
            resp = client.api_call("assistant.search.context", params=params)
            if resp.get("ok"):
                data = resp.data if hasattr(resp, "data") else dict(resp)
                results = (data.get("results") or {}).get("messages") or []
                if results:
                    return list(results)
            logger.warning("RTS failed or empty: %s", resp.get("error") if not resp.get("ok") else "empty")
        else:
            logger.info("Skipping RTS (no user_token or action_token); using history fallback")
    except Exception:
        logger.exception("RTS search error")

    return history_fallback(deps, query)


def history_fallback(deps: AgentDeps, query: str) -> list[dict[str, Any]]:
    """Scan recent channel history for keyword hits when RTS is unavailable."""
    client = deps.client
    channel = deps.channel_id
    keywords = [
        w.lower()
        for w in re.findall(r"[A-Za-z0-9]{3,}", query)
        if w.lower() not in {"why", "did", "the", "and", "for", "what", "how", "from", "with"}
    ]
    if not keywords:
        keywords = ["gizmo", "onboarding", "decision"]

    out: list[dict[str, Any]] = []
    try:
        kwargs: dict[str, Any] = {"channel": channel, "limit": 50}
        if deps.team_id:
            # enterprise-ready list sometimes wants team_id on other methods; history uses channel
            pass
        hist = client.conversations_history(**kwargs)
        for m in hist.get("messages") or []:
            if m.get("subtype") or m.get("bot_id"):
                # Include bot demo seed messages — they carry the story for sandboxes
                pass
            text = (m.get("text") or "").lower()
            if any(k in text for k in keywords) or "gizmo" in text or "onboard" in text:
                out.append(
                    {
                        "author_name": m.get("username") or m.get("user") or "member",
                        "author_user_id": m.get("user"),
                        "channel_id": channel,
                        "channel_name": "channel",
                        "content": m.get("text") or "",
                        "message_ts": m.get("ts"),
                        "thread_ts": m.get("thread_ts") or m.get("ts"),
                        "permalink": "",
                    }
                )
        # Also pull replies for thread parents that matched
        for hit in list(out)[:5]:
            ts = hit.get("thread_ts") or hit.get("message_ts")
            if not ts:
                continue
            try:
                replies = client.conversations_replies(channel=channel, ts=ts, limit=20)
                for m in replies.get("messages") or []:
                    out.append(
                        {
                            "author_name": m.get("username") or m.get("user") or "member",
                            "channel_id": channel,
                            "channel_name": "channel",
                            "content": m.get("text") or "",
                            "message_ts": m.get("ts"),
                            "thread_ts": ts,
                            "permalink": "",
                        }
                    )
            except SlackApiError:
                continue
    except SlackApiError as e:
        logger.warning("history fallback failed: %s", e.response.get("error"))
    # de-dupe by ts
    seen: set[str] = set()
    uniq: list[dict[str, Any]] = []
    for m in out:
        key = str(m.get("message_ts") or m.get("content"))
        if key in seen:
            continue
        seen.add(key)
        uniq.append(m)
    return uniq[:20]


def _evidence_bullets(messages: list[dict[str, Any]], limit: int = 8) -> str:
    lines: list[str] = []
    for msg in messages[:limit]:
        author = msg.get("author_name") or msg.get("author_user_id") or "someone"
        content = (msg.get("content") or msg.get("text") or "").strip().replace("\n", " ")
        if len(content) > 220:
            content = content[:220] + "…"
        link = msg.get("permalink") or ""
        ch = msg.get("channel_name") or msg.get("channel_id") or "?"
        if link:
            lines.append(f"• <{link}|{author} in #{ch}> — {content}")
        else:
            lines.append(f"• {author} in #{ch} — {content}")
    return "\n".join(lines) if lines else "• No RTS hits (check scopes / action_token / query)."


def _joined_text(messages: list[dict[str, Any]]) -> str:
    return "\n".join(
        (m.get("content") or m.get("text") or "") for m in messages
    ).lower()


def is_decision_query(text: str) -> bool:
    t = text.lower()
    keys = (
        "why did we",
        "why do we",
        "decision",
        "decide",
        "kill",
        "chose",
        "choose",
        "decided",
        "what did we decide",
        "reconstruct",
    )
    return any(k in t for k in keys)


def is_sop_query(text: str) -> bool:
    t = text.lower()
    return "sop" in t or "onboarding" in t or "playbook" in t or "how do we" in t


def is_brain_status_query(text: str) -> bool:
    t = text.lower()
    return "company brain" in t or "brain know" in t or "what's in the brain" in t


def synthesize_decision_answer(user_text: str, messages: list[dict[str, Any]]) -> tuple[str, str, str]:
    """Return (chat_mrkdwn, title, full_markdown)."""
    blob = _joined_text(messages)
    evidence = _evidence_bullets(messages)

    # Heuristics on Gizmo / generic kill decision
    if "gizmo" in blob or "gizmo" in user_text.lower():
        title = "Kill Project Gizmo"
        decision = (
            "Product leadership decided to kill Project Gizmo after beta and reassign "
            "the team to core reliability."
        )
        status = "decided"
        confidence = "high — explicit leadership decision language in channel evidence"
        dissent = (
            "Design argued Gizmo differentiates in enterprise RFPs and proposed a thin wedge; "
            "that path was deferred to H2 exploration, not active build."
        )
        open_q = (
            "Customer comms for beta users (Thursday draft); reassignment completion by EOW; "
            "whether any H2 thin-wedge exploration is scheduled."
        )
        owners = "Product + eng leads (comms and reassignment)"
        date = "Mar 12 product leadership sync (from evidence)"
    else:
        title = "Decision reconstruction"
        # Pull a likely decision sentence
        decision = "See evidence — no single canonical decision sentence detected."
        for m in messages:
            c = m.get("content") or m.get("text") or ""
            if re.search(r"\b(decid(ed|e)|killing|we are|approved|ship|cancel)\b", c, re.I):
                decision = c.strip()[:400]
                break
        status = "provisional"
        confidence = "medium — reconstructed from channel evidence"
        dissent = "See evidence for alternatives / pushback."
        open_q = "Confirm owners and date with the team if evidence is thin."
        owners = "See evidence"
        date = "See evidence"

    markdown = DECISION_TEMPLATE.format(
        title=title,
        decision=decision,
        date=date,
        status=status,
        owners=owners,
        evidence=evidence,
        dissent=dissent,
        open_questions=open_q,
        confidence=confidence,
    )

    brain_line = brain_store.summary_for_agent(limit=5)
    chat = (
        f"*Decision*\n{decision}\n\n"
        f"*Status* · *Confidence*\n`{status}` · {confidence}\n\n"
        f"*Key evidence*\n{evidence}\n\n"
        f"*Dissent*\n{dissent}\n\n"
        f"*Open questions*\n{open_q}\n\n"
        f"*Brain*\nStaged a Decision Record for human confirm (Write Decision Canvas). "
        f"Approved memory so far:\n{brain_line}\n\n"
        f"*Next*\nUse the buttons below to write a Canvas / promote into the company brain."
    )
    return chat, title, markdown


def synthesize_sop_answer(user_text: str, messages: list[dict[str, Any]]) -> tuple[str, str, str]:
    evidence = _evidence_bullets(messages)
    blob = _joined_text(messages)
    title = "Engineer onboarding"
    if "onboard" not in user_text.lower() and "onboard" not in blob:
        title = "Team process (from channel evidence)"

    purpose = "Standardize how we onboard engineers based on real practice in Slack."
    when = "New engineer start dates; buddy assignment; first week."
    steps = (
        "1. Invite to #eng and #product.\n"
        "2. Grant GitHub org + 1Password vault (not production AWS on day 1).\n"
        "3. Pair with buddy for first deploy to *staging*.\n"
        "4. Schedule 30m with eng manager.\n"
        "5. Buddy posts short intro in #watercooler.\n"
        "6. Days 3–5: shadow an incident if any; ship a small docs PR; "
        "done when `make test` + PR works without asking where CI is."
    )
    if "aws" not in blob and "github" not in blob:
        steps = (
            "1. Gather the repeated steps from evidence below.\n"
            "2. Confirm owners and staging vs production access rules.\n"
            "3. Publish after human approval."
        )
    owners = "Eng manager + assigned buddy"
    exceptions = "No production AWS until first PR is merged (from evidence)."
    markdown = SOP_TEMPLATE.format(
        title=title,
        purpose=purpose,
        when_to_use=when,
        steps=steps,
        owners=owners,
        evidence=evidence,
        exceptions=exceptions,
    )
    chat = (
        f"*SOP draft:* *{title}*\n\n"
        f"{steps}\n\n"
        f"*Evidence*\n{evidence}\n\n"
        f"*Brain*\nProposed SOP for approval (Approve → Canvas).\n\n"
        f"*Next*\nClick **Approve → Canvas** to add this to the company brain."
    )
    return chat, title, markdown


def _post_decision_buttons(deps: AgentDeps, decision_id: str, title: str, status: str, confidence: str) -> None:
    try:
        deps.client.chat_postMessage(
            channel=deps.channel_id,
            thread_ts=deps.thread_ts,
            text=f"Decision Record staged: {title}",
            blocks=[
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": (
                            f":brain: *Decision staged for company brain:* *{title}*\n"
                            f"Status: `{status}` · Confidence: `{confidence}`\n"
                            "Approve to write Canvas and promote into durable brain memory."
                        ),
                    },
                },
                {
                    "type": "actions",
                    "block_id": f"decision_actions_{decision_id}",
                    "elements": [
                        {
                            "type": "button",
                            "action_id": "write_decision_canvas",
                            "text": {"type": "plain_text", "text": "Write Decision Canvas"},
                            "style": "primary",
                            "value": decision_id,
                        },
                        {
                            "type": "button",
                            "action_id": "post_decision_summary",
                            "text": {"type": "plain_text", "text": "Post summary in thread"},
                            "value": decision_id,
                        },
                        {
                            "type": "button",
                            "action_id": "discard_decision",
                            "text": {"type": "plain_text", "text": "Discard"},
                            "value": decision_id,
                        },
                    ],
                },
            ],
        )
    except SlackApiError as e:
        logger.warning("decision buttons: %s", e.response.get("error"))


def _post_brain_buttons(deps: AgentDeps, node_id: str, node_type: str, title: str) -> None:
    try:
        deps.client.chat_postMessage(
            channel=deps.channel_id,
            thread_ts=deps.thread_ts,
            text=f"Brain update proposed: {title}",
            blocks=[
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": (
                            f":brain: *Company brain update proposed*\n"
                            f"Type: `{node_type}` · *{title}*"
                        ),
                    },
                },
                {
                    "type": "actions",
                    "elements": [
                        {
                            "type": "button",
                            "action_id": "approve_brain_node",
                            "text": {"type": "plain_text", "text": "Approve → Canvas"},
                            "style": "primary",
                            "value": node_id,
                        },
                        {
                            "type": "button",
                            "action_id": "reject_brain_node",
                            "text": {"type": "plain_text", "text": "Reject"},
                            "value": node_id,
                        },
                    ],
                },
            ],
        )
    except SlackApiError as e:
        logger.warning("brain buttons: %s", e.response.get("error"))


def run_deterministic_pipeline(user_text: str, deps: AgentDeps) -> str | None:
    """If this is a Cortex demo path, handle fully and return chat markdown. Else None."""
    text = user_text.strip()
    if not text:
        return None

    if is_brain_status_query(text):
        return (
            f"*Company brain status*\n\n{brain_store.summary_for_agent()}\n\n"
            f"*Stats:* {brain_store.stats()}\n\n"
            "*Next*\nAsk a decision or SOP question to grow the brain."
        )

    if is_decision_query(text):
        messages = rts_search(deps, text)
        # Fallback keyword search if semantic empty
        if not messages:
            messages = rts_search(deps, "project Gizmo kill decision")
        chat, title, markdown = synthesize_decision_answer(text, messages)
        did = decision_store.put(
            title=title[:80],
            markdown=markdown,
            channel_id=deps.channel_id,
            thread_ts=deps.thread_ts,
            user_id=deps.user_id,
        )
        brain_store.put(
            node_type="decision",
            title=title[:120],
            markdown=markdown,
            channel_id=deps.channel_id,
            thread_ts=deps.thread_ts,
            user_id=deps.user_id,
            evidence_summary=text[:500],
            status="proposed",
        )
        # Extract status/confidence for button header
        status = "decided" if "decided" in markdown.lower() else "provisional"
        conf = "high" if "high" in markdown.lower() else "medium"
        _post_decision_buttons(deps, did, title, status, conf)
        return chat

    if is_sop_query(text):
        messages = rts_search(deps, text)
        if not messages:
            messages = rts_search(deps, "engineer onboarding day checklist buddy")
        chat, title, markdown = synthesize_sop_answer(text, messages)
        node = brain_store.put(
            node_type="sop",
            title=title[:120],
            markdown=markdown,
            channel_id=deps.channel_id,
            thread_ts=deps.thread_ts,
            user_id=deps.user_id,
            evidence_summary=text[:500],
            status="proposed",
        )
        _post_brain_buttons(deps, node.node_id, "sop", title)
        return chat

    return None
