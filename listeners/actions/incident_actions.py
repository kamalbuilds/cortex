"""Confirm-gated War Room actions: page on-call, GitHub issue, resolve, pin runbook."""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from logging import Logger
from typing import Any

from slack_bolt import Ack, BoltContext
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from agent.incident_pipeline import resolve_incident_record
from agent.incident_store import incident_store
from listeners.actions.decision_actions import _ephemeral, _replace_actions

logger = logging.getLogger(__name__)


def _incident_from_body(body: dict) -> tuple[str | None, Any]:
    action = (body.get("actions") or [{}])[0]
    incident_id = action.get("value") or ""
    if not incident_id:
        return None, None
    return incident_id, incident_store.get(incident_id)


def _timeline(
    incident_id: str,
    *,
    kind: str,
    text: str,
    user_id: str,
    meta: dict | None = None,
) -> None:
    incident_store.append_timeline(
        incident_id,
        kind=kind,
        text=text,
        user_id=user_id,
        meta=meta or {},
    )


def _page_pagerduty(
    *,
    summary: str,
    severity: str,
    source: str,
    dedup_key: str,
) -> dict[str, Any]:
    """Real PagerDuty Events API v2 enqueue.

    Uses PAGERDUTY_API_KEY (or PAGERDUTY_ROUTING_KEY) as the Events API routing key.
    """
    routing_key = (
        os.environ.get("PAGERDUTY_API_KEY")
        or os.environ.get("PAGERDUTY_ROUTING_KEY")
        or ""
    ).strip()
    if not routing_key:
        return {
            "ok": False,
            "configured": False,
            "error": "PAGERDUTY_API_KEY not set",
        }

    sev_map = {
        "sev1": "critical",
        "sev2": "error",
        "sev3": "warning",
        "sev4": "info",
        "critical": "critical",
        "major": "error",
        "minor": "warning",
    }
    pd_severity = sev_map.get((severity or "sev2").lower(), "error")
    payload = {
        "routing_key": routing_key,
        "event_action": "trigger",
        "dedup_key": dedup_key[:255],
        "payload": {
            "summary": summary[:1024],
            "severity": pd_severity,
            "source": source[:255] or "warroom",
            "component": source[:255] or "warroom",
            "group": "warroom",
            "class": "incident",
            "custom_details": {
                "warroom": True,
                "severity_label": severity,
            },
        },
    }
    req = urllib.request.Request(
        "https://events.pagerduty.com/v2/enqueue",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/vnd.pagerduty+json;version=2",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            body = resp.read().decode("utf-8")
            data = json.loads(body) if body else {}
            return {
                "ok": True,
                "configured": True,
                "status": resp.status,
                "dedup_key": data.get("dedup_key") or dedup_key,
                "message": data.get("message") or "Event processed",
                "raw": data,
            }
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")[:500]
        return {
            "ok": False,
            "configured": True,
            "error": f"HTTP {e.code}: {err_body}",
        }
    except Exception as e:
        return {"ok": False, "configured": True, "error": str(e)}


def _open_github_issue(
    *,
    title: str,
    body: str,
    labels: list[str] | None = None,
) -> dict[str, Any]:
    """Create a real GitHub issue when GITHUB_TOKEN + repo are configured."""
    token = (os.environ.get("GITHUB_TOKEN") or "").strip()
    repo = (
        os.environ.get("GITHUB_REPO")
        or os.environ.get("WARROOM_GITHUB_REPO")
        or ""
    ).strip()
    if not token or not repo:
        return {
            "ok": False,
            "configured": False,
            "error": "Set GITHUB_TOKEN and GITHUB_REPO (owner/name)",
        }
    if "/" not in repo:
        return {
            "ok": False,
            "configured": False,
            "error": "GITHUB_REPO must be owner/name",
        }
    url = f"https://api.github.com/repos/{repo}/issues"
    payload: dict[str, Any] = {
        "title": title[:200],
        "body": body[:60000],
    }
    if labels:
        payload["labels"] = labels
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "warroom-slack-agent",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return {
                "ok": True,
                "configured": True,
                "html_url": data.get("html_url") or "",
                "number": data.get("number"),
                "raw": data,
            }
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")[:500]
        return {
            "ok": False,
            "configured": True,
            "error": f"HTTP {e.code}: {err_body}",
        }
    except Exception as e:
        return {"ok": False, "configured": True, "error": str(e)}


def handle_page_oncall(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    ack()
    incident_id, inc = _incident_from_body(body)
    user_id = context.user_id or body.get("user", {}).get("id") or ""
    if not incident_id or not inc:
        _ephemeral(
            client,
            context,
            body,
            "Incident not found. It may have expired from the local store.",
        )
        return

    result = _page_pagerduty(
        summary=f"[{inc.severity}] {inc.service}: {inc.summary}",
        severity=inc.severity,
        source=inc.service or "warroom",
        dedup_key=f"warroom-{inc.incident_id}",
    )

    channel = context.channel_id or body.get("channel", {}).get("id") or inc.channel_id

    if not result.get("configured"):
        msg = (
            ":pager: *Page proposed (not sent)*\n"
            "Configure `PAGERDUTY_API_KEY` (Events API v2 routing key) to send "
            "a real page. On-call page is recorded on the timeline as proposed."
        )
        _timeline(
            incident_id,
            kind="action",
            text="Page on-call proposed (PAGERDUTY_API_KEY not configured)",
            user_id=user_id,
            meta={"result": "proposed"},
        )
        try:
            if channel:
                client.chat_postEphemeral(
                    channel=channel,
                    user=user_id,
                    text=msg,
                )
                client.chat_postMessage(
                    channel=channel,
                    text=(
                        f":pager: <@{user_id}> proposed paging on-call for "
                        f"`{inc.service}`. Configure `PAGERDUTY_API_KEY` to send for real."
                    ),
                )
        except SlackApiError as e:
            logger.warning("page_oncall ephemeral failed: %s", e)
        _replace_actions(
            client,
            body,
            f":pager: Page proposed (no PAGERDUTY_API_KEY) · by <@{user_id}>",
            logger,
        )
        return

    if result.get("ok"):
        status = (
            f":pager: *Paged on-call via PagerDuty* by <@{user_id}>\n"
            f"dedup_key `{result.get('dedup_key')}` · {result.get('message')}"
        )
        _timeline(
            incident_id,
            kind="action",
            text=f"Paged on-call via PagerDuty (dedup={result.get('dedup_key')})",
            user_id=user_id,
            meta={"pagerduty": result},
        )
        if channel:
            try:
                client.chat_postMessage(channel=channel, text=status)
            except SlackApiError as e:
                logger.warning("page success post failed: %s", e)
        _replace_actions(
            client,
            body,
            f":pager: Paged via PagerDuty · by <@{user_id}>",
            logger,
        )
        return

    err = result.get("error") or "unknown error"
    _timeline(
        incident_id,
        kind="action",
        text=f"PagerDuty page failed: {err}",
        user_id=user_id,
        meta={"error": err},
    )
    _ephemeral(client, context, body, f"PagerDuty page failed: {err}")
    _replace_actions(
        client,
        body,
        f":x: PagerDuty failed · by <@{user_id}>",
        logger,
    )


def handle_open_github_issue(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    ack()
    incident_id, inc = _incident_from_body(body)
    user_id = context.user_id or body.get("user", {}).get("id") or ""
    if not incident_id or not inc:
        _ephemeral(client, context, body, "Incident not found.")
        return

    title = f"[War Room] [{inc.severity}] {inc.service}: {inc.summary[:120]}"
    issue_body = (
        f"## Incident\n\n"
        f"- **Service:** `{inc.service}`\n"
        f"- **Severity:** `{inc.severity}`\n"
        f"- **Status:** `{inc.status}`\n"
        f"- **War Room id:** `{inc.incident_id}`\n"
        f"- **Channel:** `{inc.channel_name or inc.channel_id}`\n\n"
        f"### Summary\n{inc.summary}\n\n"
        f"### Runbook (snapshot)\n{inc.runbook_markdown or '_empty_'}\n"
    )
    result = _open_github_issue(
        title=title,
        body=issue_body,
        labels=["incident", "warroom"],
    )
    channel = context.channel_id or body.get("channel", {}).get("id") or inc.channel_id

    if not result.get("configured"):
        proposal = (
            f":github: *GitHub issue proposed* by <@{user_id}>\n"
            f"Title: `{title}`\n"
            f"Configure `GITHUB_TOKEN` + `GITHUB_REPO=owner/name` to create for real.\n"
            f"Draft body staged on timeline."
        )
        _timeline(
            incident_id,
            kind="action",
            text=f"GitHub issue proposed: {title}",
            user_id=user_id,
            meta={"configured": False, "title": title},
        )
        if channel:
            try:
                client.chat_postMessage(channel=channel, text=proposal)
            except SlackApiError as e:
                logger.warning("github propose post failed: %s", e)
        _replace_actions(
            client,
            body,
            f":github: Issue proposed (configure GITHUB_TOKEN) · by <@{user_id}>",
            logger,
        )
        return

    if result.get("ok"):
        url = result.get("html_url") or ""
        num = result.get("number")
        msg = (
            f":github: *GitHub issue opened* by <@{user_id}>: "
            + (f"<{url}|#{num}>" if url else f"#{num}")
        )
        _timeline(
            incident_id,
            kind="action",
            text=f"GitHub issue opened: {url or num}",
            user_id=user_id,
            meta={"url": url, "number": num},
        )
        if channel:
            try:
                client.chat_postMessage(channel=channel, text=msg)
            except SlackApiError as e:
                logger.warning("github success post failed: %s", e)
        _replace_actions(
            client,
            body,
            f":github: Issue {url or num} · by <@{user_id}>",
            logger,
        )
        return

    err = result.get("error") or "unknown"
    _timeline(
        incident_id,
        kind="action",
        text=f"GitHub issue failed: {err}",
        user_id=user_id,
        meta={"error": err},
    )
    _ephemeral(client, context, body, f"GitHub issue failed: {err}")
    _replace_actions(
        client,
        body,
        f":x: GitHub issue failed · by <@{user_id}>",
        logger,
    )


def handle_resolve_incident(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    ack()
    incident_id, inc = _incident_from_body(body)
    user_id = context.user_id or body.get("user", {}).get("id") or ""
    if not incident_id or not inc:
        _ephemeral(client, context, body, "Incident not found.")
        return
    if inc.status == "resolved":
        _replace_actions(
            client,
            body,
            f":white_check_mark: Already resolved · by <@{user_id}>",
            logger,
        )
        return

    updated = resolve_incident_record(
        incident_id,
        user_id=user_id,
        note=f"Resolved via confirm button by <@{user_id}>",
    )
    if not updated:
        _ephemeral(
            client,
            context,
            body,
            f"Cannot resolve from status `{inc.status}`.",
        )
        return

    channel = (
        context.channel_id
        or body.get("channel", {}).get("id")
        or updated.channel_id
    )
    if channel:
        try:
            client.chat_postMessage(
                channel=channel,
                text=(
                    f":white_check_mark: *Incident resolved* by <@{user_id}>\n"
                    f"`{updated.service}` · `{updated.severity}` · "
                    f"id `{updated.incident_id}`\n"
                    "Post-incident retro approved into company brain."
                ),
            )
            try:
                client.conversations_setTopic(
                    channel=channel,
                    topic=(
                        f"[RESOLVED] {updated.service}: "
                        f"{updated.summary[:100]}"
                    ),
                )
            except SlackApiError:
                pass
        except SlackApiError as e:
            logger.warning("resolve post failed: %s", e)

    _replace_actions(
        client,
        body,
        f":white_check_mark: Resolved by <@{user_id}>",
        logger,
    )


def handle_pin_to_runbook(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    """Append a message (action value = incident_id|message_ts or free text) to runbook."""
    ack()
    action = (body.get("actions") or [{}])[0]
    value = action.get("value") or ""
    user_id = context.user_id or body.get("user", {}).get("id") or ""
    channel = context.channel_id or body.get("channel", {}).get("id") or ""

    incident_id = value
    message_ts = ""
    if "|" in value:
        incident_id, message_ts = value.split("|", 1)

    inc = incident_store.get(incident_id) if incident_id else None
    if not inc and channel:
        inc = incident_store.get_by_channel(channel)
        incident_id = inc.incident_id if inc else ""
    if not inc or not incident_id:
        _ephemeral(client, context, body, "No incident found to pin into.")
        return

    bullet = ""
    permalink = ""
    if message_ts and channel:
        try:
            hist = client.conversations_history(
                channel=channel, latest=message_ts, inclusive=True, limit=1
            )
            msgs = hist.get("messages") or []
            if msgs:
                bullet = (msgs[0].get("text") or "").strip()
            perma = client.chat_getPermalink(
                channel=channel, message_ts=message_ts
            )
            if perma.get("ok"):
                permalink = perma.get("permalink") or ""
        except SlackApiError as e:
            logger.warning("pin_to_runbook fetch failed: %s", e)
    if not bullet:
        # Fall back: use the original message text from the interactive payload.
        bullet = (body.get("message", {}) or {}).get("text") or "Pinned note"
        bullet = bullet.strip()[:500]

    updated = incident_store.append_runbook(
        incident_id,
        bullet,
        user_id=user_id,
        permalink=permalink,
    )
    if not updated:
        _ephemeral(client, context, body, "Failed to update runbook.")
        return

    target = channel or updated.channel_id
    if target:
        try:
            client.chat_postMessage(
                channel=target,
                text=(
                    f":pushpin: <@{user_id}> pinned to runbook: "
                    f"{bullet[:200]}"
                    + (f" (<{permalink}|source>)" if permalink else "")
                ),
            )
        except SlackApiError as e:
            logger.warning("pin_to_runbook post failed: %s", e)

    _ephemeral(
        client,
        context,
        body,
        f"Pinned to runbook for `{incident_id}`.",
    )
