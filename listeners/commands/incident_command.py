"""Slash command /incident — open or resolve a War Room incident."""

from __future__ import annotations

import logging
import os
import re

from slack_bolt import Ack, BoltContext, Respond
from slack_sdk import WebClient

from agent.incident_pipeline import (
    open_incident,
    parse_incident_text,
    resolve_incident_record,
)
from agent.incident_store import incident_store

logger = logging.getLogger(__name__)


def handle_incident_command(
    ack: Ack,
    command: dict,
    client: WebClient,
    context: BoltContext,
    respond: Respond,
):
    ack()
    text = (command.get("text") or "").strip()
    user_id = command.get("user_id") or context.user_id or ""
    channel_id = command.get("channel_id") or context.channel_id or ""
    team_id = command.get("team_id") or context.team_id
    user_token = getattr(context, "user_token", None)

    # /incident resolve  OR  /incident resolve <id>
    resolve_m = re.match(r"^resolve(?:\s+(\S+))?$", text, re.I)
    if resolve_m:
        _handle_resolve(
            client=client,
            respond=respond,
            incident_id_arg=resolve_m.group(1),
            channel_id=channel_id,
            user_id=user_id,
        )
        return

    if not text or text.lower() in {"help", "?", "-h", "--help"}:
        respond(
            response_type="ephemeral",
            text=(
                "*War Room `/incident`*\n"
                "• `/incident <summary>` — open a new incident channel "
                "(e.g. `/incident payment-api 500s spiking sev1`)\n"
                "• `/incident resolve` — resolve the incident for this channel\n"
                "• `/incident resolve <id>` — resolve by incident id"
            ),
        )
        return

    parsed = parse_incident_text(text)
    search_channel = os.environ.get("WARROOM_HISTORY_CHANNEL_ID") or channel_id

    try:
        result = open_incident(
            client,
            summary=parsed["summary"],
            severity=parsed["severity"],
            service=parsed["service"],
            deps=parsed.get("deps") or [],
            opened_by=user_id,
            team_id=team_id,
            user_token=user_token,
            invite_user_ids=[user_id] if user_id else None,
            search_channel_id=search_channel,
        )
    except Exception as e:
        logger.exception("/incident open failed")
        respond(
            response_type="ephemeral",
            text=f":x: War Room failed to open the incident: `{e}`",
        )
        return

    if result.error and not result.channel_id:
        respond(
            response_type="ephemeral",
            text=(
                f":x: Could not create incident channel "
                f"(`{result.error}`). Need `channels:manage` bot scope. "
                f"Incident id `{result.incident.incident_id}` was still stored locally."
            ),
        )
        return

    link = f"<#{result.channel_id}>" if result.channel_id else f"#{result.channel_name}"
    respond(
        response_type="in_channel",
        text=(
            f":rotating_light: *War Room opened* {link}\n"
            f"Service `{result.incident.service}` · `{result.incident.severity}` · "
            f"status `{result.incident.status}`\n"
            f"Similar past incidents: *{result.evidence_count}* "
            f"(confidence `{result.tier}`, {result.source_mode})\n"
            f"Id `{result.incident.incident_id}`"
            + (f"\nNote: `{result.error}`" if result.error else "")
        ),
    )


def _handle_resolve(
    *,
    client: WebClient,
    respond: Respond,
    incident_id_arg: str | None,
    channel_id: str,
    user_id: str,
) -> None:
    inc = None
    if incident_id_arg:
        inc = incident_store.get(incident_id_arg)
    if not inc and channel_id:
        inc = incident_store.get_by_channel(channel_id)
    if not inc:
        # Also try open list if only one active.
        open_list = incident_store.list_open(limit=5)
        if len(open_list) == 1:
            inc = open_list[0]
    if not inc:
        respond(
            response_type="ephemeral",
            text=(
                "No open incident found for this channel. "
                "Run `/incident resolve <id>` or open one with `/incident <summary>`."
            ),
        )
        return

    if inc.status == "resolved":
        respond(
            response_type="ephemeral",
            text=f"Incident `{inc.incident_id}` is already resolved.",
        )
        return

    updated = resolve_incident_record(
        inc.incident_id,
        user_id=user_id,
        note=f"Resolved via /incident resolve by <@{user_id}>",
    )
    if not updated:
        respond(
            response_type="ephemeral",
            text=(
                f"Cannot resolve `{inc.incident_id}` from status "
                f"`{inc.status}`."
            ),
        )
        return

    target = updated.channel_id or channel_id
    try:
        if target:
            client.chat_postMessage(
                channel=target,
                text=(
                    f":white_check_mark: *Incident resolved* by <@{user_id}>\n"
                    f"`{updated.service}` · `{updated.severity}` · "
                    f"id `{updated.incident_id}`\n"
                    "Retro written to company brain as approved incident memory."
                ),
            )
            try:
                client.conversations_setTopic(
                    channel=target,
                    topic=(
                        f"[RESOLVED] {updated.service}: {updated.summary[:100]}"
                    ),
                )
            except Exception:
                pass
    except Exception as e:
        logger.warning("resolve channel post failed: %s", e)

    respond(
        response_type="ephemeral",
        text=(
            f":white_check_mark: Resolved `{updated.incident_id}` "
            f"({updated.service})."
        ),
    )
