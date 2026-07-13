"""War Room incident open pipeline: channel + RTS similarity + Block Kit actions."""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from agent.brain_store import brain_store
from agent.deps import AgentDeps
from agent.incident_store import Incident, incident_store
from agent.pipeline import (
    _evidence_bullets,
    _evidence_tier,
    _source_mode,
    filter_evidence,
    history_fallback,
    rts_search,
)

logger = logging.getLogger(__name__)

_INCIDENT_STRONG_RE = re.compile(
    r"\b(root cause|resolved|resolution|rollback|rolled back|hotfix|"
    r"mitigat\w*|outage|incident|sev[1-4]|500s?|timeout|degrad\w*|"
    r"failover|restart(ed)?|patch(ed)?|fix(ed)?)\b",
    re.I,
)

_INCIDENT_TOKENS = (
    "incident",
    "outage",
    "payment",
    "api",
    "500",
    "timeout",
    "error",
    "sev1",
    "sev2",
    "rollback",
    "hotfix",
    "root cause",
    "resolved",
    "degraded",
    "latency",
    "spike",
    "failure",
)


@dataclass
class OpenIncidentResult:
    incident: Incident
    channel_id: str
    channel_name: str
    message_ts: str | None
    evidence_count: int
    tier: str
    source_mode: str
    error: str | None = None


def _slugify(text: str, max_len: int = 28) -> str:
    raw = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return (raw or "incident")[:max_len].strip("-") or "incident"


def parse_incident_text(text: str) -> dict[str, Any]:
    """Normalize free text into summary / severity / service / deps."""
    raw = (text or "").strip()
    severity = "sev2"
    sev_m = re.search(r"\b(sev\s*[1-4]|p[1-4]|critical|major|minor)\b", raw, re.I)
    if sev_m:
        token = re.sub(r"\s+", "", sev_m.group(1).lower())
        if token.startswith("sev"):
            severity = f"sev{token[-1]}"
        elif token.startswith("p"):
            severity = f"sev{token[-1]}"
        elif token == "critical":
            severity = "sev1"
        elif token == "major":
            severity = "sev2"
        elif token == "minor":
            severity = "sev3"

    service = "unknown"
    # Prefer explicit service= or first token that looks like a service name.
    svc_m = re.search(
        r"(?:service[=:]\s*|svc[=:]\s*)([a-z0-9][a-z0-9\-_/]+)",
        raw,
        re.I,
    )
    if svc_m:
        service = svc_m.group(1).lower()
    else:
        tokens = re.findall(r"[A-Za-z][A-Za-z0-9\-_/]{2,}", raw)
        stop = {
            "incident",
            "sev",
            "critical",
            "major",
            "minor",
            "please",
            "help",
            "spiking",
            "spike",
            "errors",
            "error",
            "the",
            "and",
            "with",
            "from",
            "open",
            "new",
        }
        for t in tokens:
            low = t.lower()
            if low in stop or low.startswith("sev"):
                continue
            if "-" in low or low.endswith("api") or low.endswith("svc"):
                service = low
                break
        if service == "unknown" and tokens:
            service = tokens[0].lower()

    deps: list[str] = []
    dep_m = re.search(r"deps?[=:]\s*([^\n]+)", raw, re.I)
    if dep_m:
        deps = [
            d.strip()
            for d in re.split(r"[,;/]", dep_m.group(1))
            if d.strip()
        ]

    summary = raw or f"{service} incident"
    return {
        "summary": summary[:500],
        "severity": severity,
        "service": service[:64],
        "deps": deps,
    }


def channel_name_for(service: str, summary: str, when: datetime | None = None) -> str:
    """inc-YYYYMMDD-HHMM-slug (Slack channel max 80 chars)."""
    now = when or datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%d-%H%M")
    slug = _slugify(f"{service}-{summary}", max_len=40)
    name = f"inc-{stamp}-{slug}"
    return name[:80].rstrip("-")


def _draft_runbook_md(
    *,
    summary: str,
    service: str,
    severity: str,
    evidence: list[dict[str, Any]],
    tier: str,
    mode: str,
) -> str:
    steps: list[str] = []
    for m in evidence[:5]:
        content = (m.get("content") or m.get("text") or "").strip()
        if _INCIDENT_STRONG_RE.search(content):
            clean = re.sub(r"\s+", " ", content)
            clean = re.sub(r"<@[A-Z0-9]+>", "", clean).strip()
            clean = re.sub(r"\[demo seed\]\s*", "", clean, flags=re.I)
            steps.append(clean[:220])
    if not steps:
        steps = [
            "Confirm blast radius (error rate, latency, affected customers).",
            "Check recent deploys and dependency health for this service.",
            "Mitigate (rollback / scale / feature flag) before root-causing.",
        ]
    step_lines = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(steps))
    evidence_md = _evidence_bullets(evidence, limit=5)
    return f"""# Live Runbook — {service}

**Incident:** {summary}
**Severity:** `{severity}`
**Evidence confidence:** `{tier}` · source `{mode}`

## Proposed steps (from similar past incidents)
{step_lines}

## Timeline
_Append entries as the incident progresses. Pin messages with the runbook button._

## Cited evidence
{evidence_md}

---
_Drafted by War Room. Human confirms every irreversible action._
"""


def _draft_status_md(
    *,
    summary: str,
    service: str,
    severity: str,
    status: str,
) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return f"""# Customer Status — {service}

**Status:** `{status}`
**Severity:** `{severity}`
**Last update:** {now}

## Impact (draft — human must approve before external publish)
We are investigating an issue affecting **{service}**.
Summary: {summary}

## Update log
- {now} — Incident opened. Investigating. Customer-facing copy is draft only.

---
_War Room drafts. A human must confirm before any external publish._
"""


def _confirm_dialog(title: str, text: str) -> dict[str, Any]:
    return {
        "title": {"type": "plain_text", "text": title[:24]},
        "text": {"type": "plain_text", "text": text[:300]},
        "confirm": {"type": "plain_text", "text": "Confirm"},
        "deny": {"type": "plain_text", "text": "Cancel"},
    }


def build_incident_blocks(
    incident: Incident,
    *,
    evidence_mrkdwn: str,
    tier: str,
    mode: str,
) -> list[dict[str, Any]]:
    """Single Block Kit message: evidence + confirm-gated action buttons."""
    iid = incident.incident_id
    header = (
        f":rotating_light: *War Room · {incident.service}* "
        f"`{incident.severity}` · `{incident.status}`\n"
        f"{incident.summary}"
    )
    meta = (
        f"Confidence `{tier}` · source `{mode}` · id `{iid}`"
    )
    return [
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": header[:2900]},
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Similar past incidents*\n{evidence_mrkdwn}"[:2900],
            },
        },
        {
            "type": "context",
            "elements": [{"type": "mrkdwn", "text": meta}],
        },
        {
            "type": "actions",
            "block_id": f"warroom_actions_{iid}",
            "elements": [
                {
                    "type": "button",
                    "action_id": "page_oncall",
                    "text": {
                        "type": "plain_text",
                        "text": "Page on-call",
                    },
                    "style": "danger",
                    "value": iid,
                    "confirm": _confirm_dialog(
                        "Page on-call?",
                        "This will page the on-call rotation via PagerDuty "
                        "(or propose the page if no API key is configured).",
                    ),
                },
                {
                    "type": "button",
                    "action_id": "open_github_issue",
                    "text": {
                        "type": "plain_text",
                        "text": "Open GitHub issue",
                    },
                    "value": iid,
                    "confirm": _confirm_dialog(
                        "Open GitHub issue?",
                        "Create or propose a tracking issue for this incident.",
                    ),
                },
                {
                    "type": "button",
                    "action_id": "resolve_incident",
                    "text": {
                        "type": "plain_text",
                        "text": "Resolve incident",
                    },
                    "style": "primary",
                    "value": iid,
                    "confirm": _confirm_dialog(
                        "Resolve incident?",
                        "Mark this incident resolved and write a retro "
                        "record into the company brain.",
                    ),
                },
                {
                    "type": "button",
                    "action_id": "pin_to_runbook",
                    "text": {
                        "type": "plain_text",
                        "text": "Pin to runbook",
                    },
                    "value": iid,
                },
            ],
        },
    ]


def _search_similar(
    client: WebClient,
    *,
    summary: str,
    user_id: str,
    channel_id: str,
    team_id: str | None,
    user_token: str | None,
) -> list[dict[str, Any]]:
    deps = AgentDeps(
        client=client,
        user_id=user_id or "warroom",
        channel_id=channel_id,
        thread_ts="",
        message_ts="",
        user_token=user_token,
        team_id=team_id,
    )
    messages = rts_search(deps, summary)
    messages = filter_evidence(
        messages,
        query=summary,
        user_id=user_id,
        extra_tokens=_INCIDENT_TOKENS,
    )
    # Prefer hits that look like real past incidents.
    scored: list[dict[str, Any]] = []
    for m in messages:
        content = (m.get("content") or m.get("text") or "").lower()
        score = int(m.get("_score") or 0)
        if _INCIDENT_STRONG_RE.search(content):
            score += 3
        for tok in ("payment", "500", "outage", "incident", "rollback", "hotfix"):
            if tok in content:
                score += 1
        m2 = dict(m)
        m2["_score"] = score
        scored.append(m2)
    scored.sort(key=lambda x: x.get("_score", 0), reverse=True)
    return scored[:5]


def _invite_users(
    client: WebClient, channel_id: str, user_ids: list[str]
) -> list[str]:
    invited: list[str] = []
    uniq = [u for u in dict.fromkeys(user_ids) if u]
    if not uniq:
        return invited
    try:
        client.conversations_invite(channel=channel_id, users=",".join(uniq))
        invited.extend(uniq)
    except SlackApiError as e:
        err = e.response.get("error") if e.response else str(e)
        logger.info("conversations_invite batch failed (%s); trying one-by-one", err)
        for uid in uniq:
            try:
                client.conversations_invite(channel=channel_id, users=uid)
                invited.append(uid)
            except SlackApiError as e2:
                logger.info(
                    "invite %s failed: %s",
                    uid,
                    e2.response.get("error") if e2.response else e2,
                )
    return invited


def open_incident(
    client: WebClient,
    *,
    summary: str,
    severity: str = "sev2",
    service: str = "unknown",
    deps: list[str] | None = None,
    opened_by: str = "",
    team_id: str | None = None,
    user_token: str | None = None,
    invite_user_ids: list[str] | None = None,
    search_channel_id: str | None = None,
) -> OpenIncidentResult:
    """Create incident channel, pull similar past incidents, post action card.

    Stages runbook + status markdown into brain_store as proposed nodes.
    Posts ONE Block Kit message with evidence and confirm-gated buttons.
    """
    parsed_service = (service or "unknown").strip() or "unknown"
    ch_name = channel_name_for(parsed_service, summary)
    channel_id = ""
    create_err: str | None = None

    try:
        created = client.conversations_create(name=ch_name, is_private=False)
        channel = created.get("channel") or {}
        channel_id = channel.get("id") or ""
        ch_name = channel.get("name") or ch_name
    except SlackApiError as e:
        create_err = e.response.get("error") if e.response else str(e)
        logger.warning("conversations_create failed: %s", create_err)
        # Name taken: retry with epoch suffix.
        if create_err == "name_taken":
            ch_name = f"{ch_name[:70]}-{int(time.time()) % 10000}"
            try:
                created = client.conversations_create(
                    name=ch_name, is_private=False
                )
                channel = created.get("channel") or {}
                channel_id = channel.get("id") or ""
                ch_name = channel.get("name") or ch_name
                create_err = None
            except SlackApiError as e2:
                create_err = (
                    e2.response.get("error") if e2.response else str(e2)
                )

    if not channel_id:
        # Persist a local incident even if Slack channel create failed so
        # resolve / page handlers still have something durable to attach to.
        inc = incident_store.create(
            summary=summary,
            severity=severity,
            service=parsed_service,
            deps=deps,
            opened_by=opened_by,
            status="open",
        )
        return OpenIncidentResult(
            incident=inc,
            channel_id="",
            channel_name=ch_name,
            message_ts=None,
            evidence_count=0,
            tier="insufficient",
            source_mode="channel-history fallback",
            error=create_err or "channel_create_failed",
        )

    # Topic for at-a-glance status.
    try:
        client.conversations_setTopic(
            channel=channel_id,
            topic=f"[{severity}] {parsed_service}: {summary[:120]}",
        )
    except SlackApiError as e:
        logger.info(
            "setTopic failed: %s",
            e.response.get("error") if e.response else e,
        )

    to_invite = list(invite_user_ids or [])
    if opened_by and opened_by not in to_invite:
        to_invite.insert(0, opened_by)
    invited = _invite_users(client, channel_id, to_invite)

    # RTS / history similarity search (prefer a known history channel if given).
    search_ch = search_channel_id or channel_id
    evidence = _search_similar(
        client,
        summary=summary,
        user_id=opened_by,
        channel_id=search_ch,
        team_id=team_id,
        user_token=user_token,
    )
    # If we searched a brand-new empty channel and got nothing, try history
    # fallback against the search channel only when we already have a broader
    # client path (rts_search already falls back internally).
    if not evidence and search_channel_id:
        deps_obj = AgentDeps(
            client=client,
            user_id=opened_by or "warroom",
            channel_id=search_channel_id,
            thread_ts="",
            message_ts="",
            user_token=user_token,
            team_id=team_id,
        )
        evidence = filter_evidence(
            history_fallback(deps_obj, summary),
            query=summary,
            user_id=opened_by,
            extra_tokens=_INCIDENT_TOKENS,
        )

    tier = _evidence_tier(evidence, _INCIDENT_STRONG_RE)
    mode = _source_mode(evidence) if evidence else "channel-history fallback"
    evidence_mrkdwn = _evidence_bullets(evidence, limit=3)
    if tier == "insufficient":
        evidence_mrkdwn = (
            "• No matching past incident found. "
            "War Room will not invent a prior fix. "
            "Seed history or point RTS at the right channels."
        )

    runbook_md = _draft_runbook_md(
        summary=summary,
        service=parsed_service,
        severity=severity,
        evidence=evidence,
        tier=tier,
        mode=mode,
    )
    status_md = _draft_status_md(
        summary=summary,
        service=parsed_service,
        severity=severity,
        status="investigating",
    )

    # Stage drafts in company brain as proposed nodes (compounding memory path).
    runbook_node = brain_store.put(
        node_type="fact",  # core NodeType; title marks warroom runbook
        title=f"[warroom-runbook] {parsed_service}: {summary[:80]}",
        markdown=runbook_md,
        channel_id=channel_id,
        thread_ts="",
        user_id=opened_by or "warroom",
        evidence_summary=f"incident runbook draft · tier={tier} · {mode}",
        status="proposed",
    )
    status_node = brain_store.put(
        node_type="fact",
        title=f"[warroom-status] {parsed_service}: {summary[:80]}",
        markdown=status_md,
        channel_id=channel_id,
        thread_ts="",
        user_id=opened_by or "warroom",
        evidence_summary=f"incident status draft · {severity}",
        status="proposed",
    )

    inc = incident_store.create(
        summary=summary,
        severity=severity,
        service=parsed_service,
        deps=deps,
        opened_by=opened_by,
        channel_id=channel_id,
        channel_name=ch_name,
        status="investigating",
    )
    incident_store.update(
        inc.incident_id,
        runbook_markdown=runbook_md,
        status_markdown=status_md,
        runbook_node_id=runbook_node.node_id,
        status_node_id=status_node.node_id,
        evidence_tier=tier,
        source_mode=mode,
    )
    if invited:
        incident_store.append_timeline(
            inc.incident_id,
            kind="system",
            text=f"Invited {len(invited)} responder(s)",
            user_id=opened_by,
            meta={"invited": invited},
        )
    incident_store.append_timeline(
        inc.incident_id,
        kind="evidence",
        text=f"Similar incidents retrieved: {len(evidence)} (tier={tier}, {mode})",
        user_id=opened_by,
        meta={"count": len(evidence), "tier": tier, "mode": mode},
    )
    inc = incident_store.get(inc.incident_id) or inc

    # Post staged markdown as channel docs (Canvas when available, else message).
    try:
        from listeners.actions.decision_actions import _create_canvas

        for title, md in (
            (f"Runbook: {parsed_service}", runbook_md),
            (f"Status: {parsed_service}", status_md),
        ):
            try:
                resp = _create_canvas(client, channel_id, title, md)
                if not resp.get("ok"):
                    client.chat_postMessage(
                        channel=channel_id,
                        text=f"{title} (markdown fallback)",
                        blocks=[
                            {
                                "type": "section",
                                "text": {
                                    "type": "mrkdwn",
                                    "text": f"*{title}*\n```{md[:2800]}```",
                                },
                            }
                        ],
                    )
            except Exception as e:
                logger.warning("canvas/fallback for %s failed: %s", title, e)
                client.chat_postMessage(
                    channel=channel_id,
                    text=f"{title}\n{md[:3500]}",
                )
    except Exception as e:
        logger.warning("runbook/status post path failed: %s", e)

    blocks = build_incident_blocks(
        inc,
        evidence_mrkdwn=evidence_mrkdwn,
        tier=tier,
        mode=mode,
    )
    message_ts: str | None = None
    try:
        posted = client.chat_postMessage(
            channel=channel_id,
            text=f"War Room incident: {summary}",
            blocks=blocks,
        )
        message_ts = posted.get("ts")
        if message_ts:
            try:
                client.pins_add(channel=channel_id, timestamp=message_ts)
            except SlackApiError:
                pass
    except SlackApiError as e:
        logger.exception("incident action card post failed")
        return OpenIncidentResult(
            incident=inc,
            channel_id=channel_id,
            channel_name=ch_name,
            message_ts=None,
            evidence_count=len(evidence),
            tier=tier,
            source_mode=mode,
            error=e.response.get("error") if e.response else str(e),
        )

    return OpenIncidentResult(
        incident=inc,
        channel_id=channel_id,
        channel_name=ch_name,
        message_ts=message_ts,
        evidence_count=len(evidence),
        tier=tier,
        source_mode=mode,
        error=None,
    )


def resolve_incident_record(
    incident_id: str,
    *,
    user_id: str = "",
    note: str = "",
) -> Incident | None:
    """Transition to resolved and promote a retro node into the brain."""
    inc = incident_store.get(incident_id)
    if not inc:
        return None
    if inc.status == "resolved":
        return inc
    if not incident_store.can_transition(inc.status, "resolved"):
        return None

    updated = incident_store.transition(
        incident_id,
        "resolved",
        user_id=user_id,
        note=note or "Incident resolved via War Room",
    )
    if not updated:
        return None

    # Build retro markdown from timeline + runbook.
    timeline_lines = []
    for entry in updated.timeline[-40:]:
        ts = entry.get("ts")
        stamp = (
            datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%H:%M")
            if isinstance(ts, (int, float))
            else "?"
        )
        timeline_lines.append(
            f"- [{stamp}] ({entry.get('kind')}) {entry.get('text', '')[:300]}"
        )
    retro = f"""# Post-incident review — {updated.service}

**Summary:** {updated.summary}
**Severity:** `{updated.severity}`
**Status:** `resolved`
**Channel:** #{updated.channel_name or updated.channel_id}

## Timeline
{chr(10).join(timeline_lines) or "_No timeline entries._"}

## Runbook (final)
{updated.runbook_markdown or "_Empty runbook._"}

## Customer status (final)
{updated.status_markdown or "_No status draft._"}

---
_Generated by War Room on resolve. Approved into company brain as incident memory._
"""
    node = brain_store.put(
        node_type="fact",
        title=f"[incident] {updated.service}: {updated.summary[:80]}",
        markdown=retro,
        channel_id=updated.channel_id,
        thread_ts="",
        user_id=user_id or updated.opened_by or "warroom",
        evidence_summary=(
            f"resolved incident · {updated.severity} · "
            f"tier={updated.evidence_tier}"
        ),
        status="proposed",
    )
    # Auto-approve resolved retros so next RTS/brain match can use them.
    brain_store.force_approve(node.node_id)
    incident_store.append_timeline(
        incident_id,
        kind="system",
        text=f"Retro staged+approved in brain (`{node.node_id}`)",
        user_id=user_id,
        meta={"brain_node_id": node.node_id},
    )
    return incident_store.get(incident_id)
