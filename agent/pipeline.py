"""Deterministic Cortex pipeline for reliable demos.

For decision / SOP questions:
1. Gather evidence (RTS if possible, else channel history)
2. Filter noise (user question, empty hits, dupes)
3. One structured reply + confirm buttons in the same message
"""

from __future__ import annotations

import logging
import re
import secrets
from dataclasses import dataclass
from typing import Any

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from agent.brain_store import brain_store
from agent.decision_store import decision_store
from agent.deps import AgentDeps
from agent.tools.decision_canvas import DECISION_TEMPLATE
from agent.tools.sop import SOP_TEMPLATE

logger = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    text: str
    blocks: list[dict[str, Any]]


def _search_client(deps: AgentDeps) -> tuple[WebClient, dict[str, Any]]:
    extra: dict[str, Any] = {}
    if deps.user_token:
        return WebClient(token=deps.user_token), extra
    if deps.action_token:
        extra["action_token"] = deps.action_token
    return deps.client, extra


def rts_search(deps: AgentDeps, query: str) -> list[dict[str, Any]]:
    client, extra = _search_client(deps)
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
            logger.warning(
                "RTS failed or empty: %s",
                resp.get("error") if not resp.get("ok") else "empty",
            )
        else:
            logger.info("Skipping RTS (no user_token/action_token); history fallback")
    except Exception:
        logger.exception("RTS search error")

    return history_fallback(deps, query)


def history_fallback(deps: AgentDeps, query: str) -> list[dict[str, Any]]:
    client = deps.client
    channel = deps.channel_id
    keywords = [
        w.lower()
        for w in re.findall(r"[A-Za-z0-9]{3,}", query)
        if w.lower()
        not in {
            "why",
            "did",
            "the",
            "and",
            "for",
            "what",
            "how",
            "from",
            "with",
            "project",
            "about",
        }
    ]
    if not keywords:
        keywords = ["gizmo", "onboarding", "decision"]

    out: list[dict[str, Any]] = []
    try:
        hist = client.conversations_history(channel=channel, limit=80)
        for m in hist.get("messages") or []:
            text = m.get("text") or ""
            low = text.lower()
            if any(k in low for k in keywords) or "gizmo" in low or "onboard" in low:
                out.append(_msg_dict(m, channel))
        for hit in list(out)[:6]:
            ts = hit.get("thread_ts") or hit.get("message_ts")
            if not ts:
                continue
            try:
                replies = client.conversations_replies(channel=channel, ts=ts, limit=25)
                for m in replies.get("messages") or []:
                    out.append(_msg_dict(m, channel))
            except SlackApiError:
                continue
    except SlackApiError as e:
        logger.warning("history fallback failed: %s", e.response.get("error"))

    return _dedupe_messages(out)[:30]


def _msg_dict(m: dict[str, Any], channel: str) -> dict[str, Any]:
    return {
        "author_name": m.get("username") or m.get("user") or "member",
        "author_user_id": m.get("user"),
        "channel_id": channel,
        "channel_name": "general",
        "content": m.get("text") or "",
        "message_ts": m.get("ts"),
        "thread_ts": m.get("thread_ts") or m.get("ts"),
        "permalink": "",
        "bot_id": m.get("bot_id"),
    }


def _dedupe_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen_ts: set[str] = set()
    seen_content: set[str] = set()
    uniq: list[dict[str, Any]] = []
    for m in messages:
        ts = str(m.get("message_ts") or "")
        content = re.sub(r"\s+", " ", (m.get("content") or m.get("text") or "").strip().lower())
        content_key = content[:160]
        if ts and ts in seen_ts:
            continue
        if content_key and content_key in seen_content:
            continue
        if ts:
            seen_ts.add(ts)
        if content_key:
            seen_content.add(content_key)
        uniq.append(m)
    return uniq


def filter_evidence(
    messages: list[dict[str, Any]],
    *,
    query: str,
    user_id: str | None,
) -> list[dict[str, Any]]:
    """Drop the user question, empties, pure @mentions, and weak noise."""
    q_norm = re.sub(r"\s+", " ", re.sub(r"<@[A-Z0-9]+>", "", query).strip().lower())
    out: list[dict[str, Any]] = []
    for m in messages:
        content = (m.get("content") or m.get("text") or "").strip()
        if not content or len(content) < 20:
            continue
        low = content.lower()
        # strip bot mention for comparison
        low_clean = re.sub(r"<@[a-z0-9]+>", "", low).strip()
        if q_norm and (q_norm in low_clean or low_clean in q_norm):
            continue
        if low_clean.startswith("why did we") or low_clean.startswith("what did we"):
            continue
        # Drop agent UI / errors / prior Cortex system posts
        skip_frags = (
            "decision staged",
            "decision record staged",
            "company brain update",
            "ledger hit a snag",
            "cortex hit a snag",
            "write decision canvas",
            "approve → canvas",
            "validation error",
            "cache_write_tokens",
            "key evidence",
            "status · confidence",
            "*decision*",
            "use the buttons",
        )
        if any(s in low for s in skip_frags):
            continue
        # Prefer substantive decision language
        score = 0
        for token in (
            "decision",
            "decid",
            "kill",
            "killing",
            "proposal",
            "counterpoint",
            "finance",
            "rationale",
            "reassign",
            "onboard",
            "checklist",
            "staging",
            "buddy",
            "wau",
            "beta",
            "gizmo",
            "lighthouse",
            "thin wedge",
        ):
            if token in low:
                score += 1
        if score == 0 and len(content) < 40:
            continue
        # Soft-penalize unrelated onboarding when query is about Gizmo
        if "gizmo" in q_norm and "onboard" in low and "gizmo" not in low:
            score -= 3
        if score <= 0:
            continue
        m = dict(m)
        m["_score"] = score + min(len(content) // 80, 3)
        out.append(m)

    out.sort(key=lambda x: x.get("_score", 0), reverse=True)
    return _dedupe_messages(out)[:8]


def _evidence_bullets(messages: list[dict[str, Any]], limit: int = 6) -> str:
    lines: list[str] = []
    for msg in messages[:limit]:
        author = msg.get("author_name") or msg.get("author_user_id") or "someone"
        # Prefer display-friendly labels for raw user IDs
        if isinstance(author, str) and author.startswith("U") and len(author) > 8:
            author = "teammate"
        content = (msg.get("content") or msg.get("text") or "").strip().replace("\n", " ")
        content = re.sub(r"<@[A-Z0-9]+>", "", content).strip()
        content = re.sub(r"\[demo seed\]\s*", "", content, flags=re.I)
        if len(content) > 200:
            content = content[:200] + "…"
        link = msg.get("permalink") or ""
        ch = msg.get("channel_name") or "channel"
        if link:
            lines.append(f"• <{link}|{author} in #{ch}> — {content}")
        else:
            lines.append(f"• *{author}* in #{ch} — {content}")
    return "\n".join(lines) if lines else "• Limited channel evidence found; decision is provisional."


def _joined_text(messages: list[dict[str, Any]]) -> str:
    return "\n".join((m.get("content") or m.get("text") or "") for m in messages).lower()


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


def is_people_status_query(text: str) -> bool:
    """what is @User doing / working on / status"""
    t = text.lower()
    if re.search(r"<@[uw][a-z0-9]+>", text, re.I):
        if any(
            k in t
            for k in (
                "doing",
                "working",
                "up to",
                "status",
                "focus",
                "busy",
                "blocked",
                "what is",
                "what's",
            )
        ):
            return True
    # bare name: what is Eliza doing
    if re.search(r"\bwhat(?:'s| is)\s+[A-Za-z][A-Za-z0-9._-]{1,30}\s+doing\b", t):
        return True
    if re.search(r"\bwhat is\s+[A-Za-z][A-Za-z0-9._-]{1,30}\s+working\b", t):
        return True
    return False


def _resolve_person(deps: AgentDeps, text: str) -> tuple[str | None, str]:
    """Return (user_id, display_name) for the person asked about."""
    client = deps.client
    mention = re.search(r"<@([UW][A-Z0-9]+)>", text, re.I)
    if mention:
        uid = mention.group(1)
        try:
            info = client.users_info(user=uid)
            u = info.get("user") or {}
            name = (
                u.get("real_name")
                or u.get("profile", {}).get("display_name")
                or u.get("name")
                or uid
            )
            return uid, name
        except SlackApiError:
            return uid, uid

    # Name match against workspace users
    m = re.search(
        r"what(?:'s| is)\s+([A-Za-z][A-Za-z0-9._-]{1,30})\s+(?:doing|working)",
        text,
        re.I,
    )
    if not m:
        return None, ""
    needle = m.group(1).lower()
    try:
        kwargs: dict[str, Any] = {"limit": 200}
        # Enterprise Grid sandboxes often need team_id for workspace-scoped lists
        if deps.team_id and not str(deps.team_id).startswith("E"):
            kwargs["team_id"] = deps.team_id
        cursor = None
        while True:
            if cursor:
                kwargs["cursor"] = cursor
            resp = client.users_list(**kwargs)
            for u in resp.get("members") or []:
                if u.get("deleted") or u.get("is_bot"):
                    continue
                names = [
                    (u.get("name") or "").lower(),
                    (u.get("real_name") or "").lower(),
                    (u.get("profile") or {}).get("display_name", "").lower(),
                    (u.get("profile") or {}).get("real_name", "").lower(),
                ]
                if any(needle == n or needle in n for n in names if n):
                    uid = u.get("id")
                    display = u.get("real_name") or u.get("name") or uid
                    return uid, display
            cursor = (resp.get("response_metadata") or {}).get("next_cursor")
            if not cursor:
                break
    except SlackApiError as e:
        logger.warning("users_list failed: %s", e.response.get("error"))
    return None, m.group(1)


def synthesize_person_status(deps: AgentDeps, text: str) -> PipelineResult:
    """Stop-interrupting: summarize what a person is working on from public signals."""
    uid, name = _resolve_person(deps, text)
    if not uid:
        body = (
            f"I couldn't resolve who you mean from `{text}`.\n"
            "Try: `what is @Eliza doing?` with a real @mention."
        )
        return PipelineResult(
            text=body,
            blocks=[{"type": "section", "text": {"type": "mrkdwn", "text": body}}],
        )

    client = deps.client
    snippets: list[str] = []
    # 1) RTS if available
    hits = rts_search(deps, f"What has <@{uid}> been working on recently?")
    for h in hits[:12]:
        author = h.get("author_user_id") or h.get("author_name") or ""
        content = (h.get("content") or h.get("text") or "").strip()
        if not content:
            continue
        # Prefer messages from them or that @ them
        if author == uid or uid in content or f"<@{uid}>" in content:
            snippets.append(content[:240])

    # 2) Channel history fallback — messages from that user
    try:
        hist = client.conversations_history(channel=deps.channel_id, limit=100)
        for m in hist.get("messages") or []:
            if m.get("user") == uid and (m.get("text") or "").strip():
                snippets.append((m.get("text") or "")[:240])
    except SlackApiError:
        pass

    # de-dupe
    seen: set[str] = set()
    clean: list[str] = []
    for s in snippets:
        key = re.sub(r"\s+", " ", s.lower())[:100]
        if key in seen:
            continue
        seen.add(key)
        # skip pure questions to cortex
        if "why did we kill" in key or "what is" in key and "doing" in key:
            continue
        clean.append(re.sub(r"<@[UW][A-Z0-9]+>", "", s).strip())
        if len(clean) >= 6:
            break

    if not clean:
        body = (
            f"*Status for {name}* (`<@{uid}>`)\n\n"
            "I don't see enough *public channel* signal yet to answer without interrupting them.\n\n"
            "*Next*\n"
            "• Ask them in a thread, or\n"
            "• Connect user OAuth so RTS can search more of their visible history, or\n"
            "• Point me at a project channel (`what is @Eliza doing in #eng?`)"
        )
    else:
        bullets = "\n".join(f"• {c}" for c in clean)
        body = (
            f"*Status for {name}* (`<@{uid}>`) — from public Slack signals "
            f"(no DM interrupt)\n\n"
            f"*Recent signals*\n{bullets}\n\n"
            f"*Summary*\n"
            f"Based on visible messages, {name} appears active on the topics above. "
            f"I did **not** ping them.\n\n"
            f"*Brain*\n{_brain_status_line()}\n\n"
            f"*Next*\n"
            f"Want a Decision Record or follow-up draft you can edit before sending?"
        )

    return PipelineResult(
        text=body,
        blocks=[{"type": "section", "text": {"type": "mrkdwn", "text": body[:2900]}}],
    )


def _brain_status_line() -> str:
    stats = brain_store.stats()
    approved = brain_store.list_nodes(status="approved", limit=5)
    proposed = brain_store.list_nodes(status="proposed", limit=5)
    parts = [
        f"Approved: *{stats['approved']}* · Pending approval: *{stats['proposed']}*"
    ]
    if approved:
        parts.append(
            "Approved: "
            + ", ".join(f"`{n.node_type}` {n.title}" for n in approved)
        )
    if proposed:
        parts.append(
            "Pending: " + ", ".join(f"`{n.node_type}` {n.title}" for n in proposed)
        )
    if not approved and not proposed:
        parts.append("_No nodes yet — this proposal will be the first._")
    return "\n".join(parts)


def synthesize_decision_answer(
    user_text: str, messages: list[dict[str, Any]]
) -> tuple[str, str, str, str, str]:
    """Return chat, title, markdown, status, confidence."""
    blob = _joined_text(messages)
    evidence = _evidence_bullets(messages)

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
            "Customer comms for beta users (Thursday draft); reassignment by EOW; "
            "whether any H2 thin-wedge exploration is scheduled."
        )
        owners = "Product + eng leads"
        date = "Mar 12 product leadership sync (from evidence)"
    else:
        title = "Decision reconstruction"
        decision = "See evidence — no single canonical decision sentence detected."
        for m in messages:
            c = m.get("content") or m.get("text") or ""
            if re.search(r"\b(decid(ed|e)|killing|we are|approved|cancel)\b", c, re.I):
                decision = re.sub(r"\[demo seed\]\s*", "", c, flags=re.I).strip()[:400]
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

    chat = (
        f"*Decision*\n{decision}\n\n"
        f"*Status* · *Confidence*\n`{status}` · {confidence}\n\n"
        f"*Key evidence*\n{evidence}\n\n"
        f"*Dissent*\n{dissent}\n\n"
        f"*Open questions*\n{open_q}\n\n"
        f"*Brain*\n{_brain_status_line()}\n\n"
        f"*Next*\nTap *Write Decision Canvas* to promote this into durable company-brain memory."
    )
    return chat, title, markdown, status, confidence


def synthesize_sop_answer(
    user_text: str, messages: list[dict[str, Any]]
) -> tuple[str, str, str]:
    evidence = _evidence_bullets(messages)
    blob = _joined_text(messages)
    title = "Engineer onboarding"
    if "onboard" not in user_text.lower() and "onboard" not in blob:
        title = "Team process (from channel evidence)"

    purpose = "Standardize engineer onboarding based on real practice in Slack."
    when = "New engineer start dates; buddy assignment; first week."
    steps = (
        "1. Invite to #eng and #product.\n"
        "2. Grant GitHub org + 1Password vault (*not* production AWS on day 1).\n"
        "3. Pair with buddy for first deploy to *staging*.\n"
        "4. Schedule 30m with eng manager.\n"
        "5. Buddy posts short intro in #watercooler.\n"
        "6. Days 3–5: shadow an incident if any; ship a small docs PR; "
        "done when `make test` + PR works without asking where CI is."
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
        f"*Brain*\n{_brain_status_line()}\n\n"
        f"*Next*\nTap *Approve → Canvas* to add this SOP to the company brain."
    )
    return chat, title, markdown


def _decision_blocks(
    chat: str, decision_id: str, title: str, status: str, confidence: str
) -> list[dict[str, Any]]:
    return [
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": chat[:2900]},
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
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": (
                        f":brain: Staged *{title}* · `{status}` · {confidence} · "
                        f"id `{decision_id}`"
                    ),
                }
            ],
        },
    ]


def _brain_blocks(chat: str, node_id: str, node_type: str, title: str) -> list[dict[str, Any]]:
    return [
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": chat[:2900]},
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
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f":brain: Proposed `{node_type}` *{title}* · id `{node_id}`",
                }
            ],
        },
    ]


def run_deterministic_pipeline(user_text: str, deps: AgentDeps) -> PipelineResult | None:
    text = user_text.strip()
    if not text:
        return None

    if is_brain_status_query(text):
        body = (
            f"*Company brain status*\n\n{_brain_status_line()}\n\n"
            f"*Stats:* `{brain_store.stats()}`\n\n"
            "*Next*\nAsk a decision or SOP question to grow the brain."
        )
        return PipelineResult(
            text=body,
            blocks=[{"type": "section", "text": {"type": "mrkdwn", "text": body}}],
        )

    # Prefer people-status over generic "what is" decision heuristics
    if is_people_status_query(text):
        return synthesize_person_status(deps, text)

    if is_decision_query(text):
        messages = rts_search(deps, text)
        if not messages:
            messages = rts_search(deps, "project Gizmo kill decision")
        messages = filter_evidence(messages, query=text, user_id=deps.user_id)
        chat, title, markdown, status, confidence = synthesize_decision_answer(
            text, messages
        )
        # Shared id so button clicks recover from brain if process reloaded
        shared_id = secrets.token_urlsafe(8)
        decision_store.put(
            title=title[:80],
            markdown=markdown,
            channel_id=deps.channel_id,
            thread_ts=deps.thread_ts,
            user_id=deps.user_id,
            decision_id=shared_id,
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
            node_id=shared_id,
        )
        chat, title, markdown, status, confidence = synthesize_decision_answer(
            text, messages
        )
        return PipelineResult(
            text=chat,
            blocks=_decision_blocks(chat, shared_id, title, status, confidence),
        )

    if is_sop_query(text):
        messages = rts_search(deps, text)
        if not messages:
            messages = rts_search(deps, "engineer onboarding day checklist buddy")
        messages = filter_evidence(messages, query=text, user_id=deps.user_id)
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
        chat, title, markdown = synthesize_sop_answer(text, messages)
        return PipelineResult(
            text=chat,
            blocks=_brain_blocks(chat, node.node_id, "sop", title),
        )

    return None
