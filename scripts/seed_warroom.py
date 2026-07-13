#!/usr/bin/env python3
"""Seed realistic past-incident threads for War Room RTS demos.

Usage:
  export SLACK_BOT_TOKEN=xoxb-...
  export SEED_CHANNEL_ID=C...   # optional; defaults to #general or creates #incidents-history
  python scripts/seed_warroom.py

Messages are prefixed with [demo seed] so they are identifiable and purgeable.
"""

from __future__ import annotations

import os
import sys
import time

from dotenv import load_dotenv
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

load_dotenv()

SEED_TAG = "[demo seed]"

# 5-6 realistic past incident threads about payment-api 500s with resolutions.
INCIDENTS: list[tuple[str, list[tuple[str | None, str]]]] = [
    (
        "payment-api 500s Mar incident",
        [
            (
                None,
                f"{SEED_TAG} :rotating_light: *INC-041 payment-api* sev2 — "
                "5xx rate jumped to 12% on checkout. Customers seeing failed charges.",
            ),
            (
                "thread",
                f"{SEED_TAG} Symptoms: payment-api 500s spiking after 14:02 deploy. "
                "Error body: `NullPointerException` in FeeCalculator for EU VAT path.",
            ),
            (
                "reply",
                f"{SEED_TAG} Root cause: deploy introduced a null tax-id assumption "
                "for EU guests. Hotfix: feature-flagged the new FeeCalculator path off.",
            ),
            (
                "reply",
                f"{SEED_TAG} Resolution: rolled back payment-api to previous SHA, "
                "error rate returned to baseline in 6 minutes. Owner: Priya. "
                "Follow-up: add null-safe VAT fixtures before re-enable.",
            ),
        ],
    ),
    (
        "payment-api timeout cascade",
        [
            (
                None,
                f"{SEED_TAG} :warning: *INC-038 payment-api* sev1 — "
                "upstream card-processor timeouts cascading into 500s.",
            ),
            (
                "thread",
                f"{SEED_TAG} payment-api p99 latency 8s, 500s on /charge. "
                "Card processor status page shows partial outage in us-east-1.",
            ),
            (
                "reply",
                f"{SEED_TAG} Mitigation: enabled circuit breaker + queued retries "
                "for non-idempotent-safe reads only. Reduced 500 rate by 70%.",
            ),
            (
                "reply",
                f"{SEED_TAG} Resolved after processor recovered. We kept the "
                "circuit breaker defaults tighter. Runbook step: check processor "
                "status before scaling pods. Owner: Jules.",
            ),
        ],
    ),
    (
        "payment-api redis connection pool",
        [
            (
                None,
                f"{SEED_TAG} *INC-033 payment-api* — intermittent 500s under peak, "
                "only on redis-backed session path.",
            ),
            (
                "thread",
                f"{SEED_TAG} Diagnosis: connection pool exhaustion on payment-api "
                "redis client after traffic spike. Logs show `Could not get a resource "
                "from the pool`.",
            ),
            (
                "reply",
                f"{SEED_TAG} Fix: raised pool size 32→96, added idle timeout, "
                "restarted payment-api pods. 500s stopped. Root cause was pool, not redis.",
            ),
        ],
    ),
    (
        "payment-api bad deploy canary",
        [
            (
                None,
                f"{SEED_TAG} *INC-029* payment-api canary pushed 500s to 3% of traffic. "
                "sev2. Canary auto-promote was left on.",
            ),
            (
                "thread",
                f"{SEED_TAG} Immediate action: halted canary, rolled traffic back to "
                "stable. Confirmed bad SHA introduced N+1 DB query on receipt render.",
            ),
            (
                "reply",
                f"{SEED_TAG} Resolution: hotfix disabled receipt render on the hot path; "
                "full fix tracked. Lesson: never leave canary auto-promote on for "
                "payment-api. Owner: Mira.",
            ),
        ],
    ),
    (
        "payment-api DB migration lock",
        [
            (
                None,
                f"{SEED_TAG} *INC-022 payment-api* 500s during migration window. "
                "Writes failing with lock wait timeout.",
            ),
            (
                "thread",
                f"{SEED_TAG} Root cause: long ALTER TABLE held metadata lock; "
                "payment-api write path blocked. Read replicas healthy.",
            ),
            (
                "reply",
                f"{SEED_TAG} Resolution: cancelled migration, switched to online "
                "schema change tool, re-ran off-peak. payment-api recovered. "
                "Runbook: never run blocking DDL against payment DB in peak hours.",
            ),
        ],
    ),
    (
        "payment-api auth dependency",
        [
            (
                None,
                f"{SEED_TAG} *INC-019* Elevated payment-api 401/500 mix after auth-service "
                "deploy. Looked like payment outage, was auth token verify latency.",
            ),
            (
                "thread",
                f"{SEED_TAG} Evidence: payment-api logs show auth SDK timeouts; "
                "auth-service p99 4s. payment-api then returned 500 on missing principal.",
            ),
            (
                "reply",
                f"{SEED_TAG} Fixed by rolling back auth-service and adding a short-circuit "
                "fail-soft on token verify for idempotent GETs. payment-api 500s cleared. "
                "Owner: Theo.",
            ),
        ],
    ),
]


def _resolve_channel(client: WebClient) -> str:
    channel = os.environ.get("SEED_CHANNEL_ID") or os.environ.get(
        "WARROOM_HISTORY_CHANNEL_ID"
    )
    if channel:
        return channel

    # Prefer #incidents-history; create if missing. Else fall back to #general.
    try:
        cursor = None
        while True:
            kwargs = {"types": "public_channel", "limit": 200}
            if cursor:
                kwargs["cursor"] = cursor
            resp = client.conversations_list(**kwargs)
            for ch in resp.get("channels") or []:
                if ch.get("name") == "incidents-history":
                    return ch["id"]
                if ch.get("name") == "general" and not channel:
                    channel = ch["id"]
            cursor = (resp.get("response_metadata") or {}).get("next_cursor")
            if not cursor:
                break
    except SlackApiError as e:
        print(f"conversations_list failed: {e.response.get('error')}", file=sys.stderr)

    try:
        created = client.conversations_create(name="incidents-history")
        ch_id = (created.get("channel") or {}).get("id")
        if ch_id:
            print(f"Created #incidents-history ({ch_id})")
            return ch_id
    except SlackApiError as e:
        err = e.response.get("error") if e.response else str(e)
        print(f"create #incidents-history failed: {err}", file=sys.stderr)
        if err == "name_taken":
            # Re-list once more
            try:
                resp = client.conversations_list(types="public_channel", limit=200)
                for ch in resp.get("channels") or []:
                    if ch.get("name") == "incidents-history":
                        return ch["id"]
            except SlackApiError:
                pass

    if channel:
        print(f"Using #general ({channel})")
        return channel

    raise SystemExit(
        "Could not resolve a seed channel. Set SEED_CHANNEL_ID explicitly."
    )


def _join(client: WebClient, channel: str) -> None:
    try:
        client.conversations_join(channel=channel)
    except SlackApiError:
        pass


def _post_script(
    client: WebClient, channel: str, script: list[tuple[str | None, str]]
) -> int:
    parent_ts = None
    count = 0
    for kind, text in script:
        kwargs: dict = {"channel": channel, "text": text}
        if kind == "reply" and parent_ts:
            kwargs["thread_ts"] = parent_ts
        try:
            resp = client.chat_postMessage(**kwargs)
        except SlackApiError as e:
            print(f"  post failed: {e.response.get('error')}", file=sys.stderr)
            continue
        if kind == "thread":
            parent_ts = resp["ts"]
        print(f"  posted {resp['ts']}: {text[:70]}...")
        count += 1
        time.sleep(0.35)
    return count


def main() -> int:
    token = os.environ.get("SLACK_BOT_TOKEN")
    if not token:
        print("Set SLACK_BOT_TOKEN", file=sys.stderr)
        return 1

    client = WebClient(token=token)
    channel = _resolve_channel(client)
    _join(client, channel)

    total = 0
    for label, script in INCIDENTS:
        print(f"Seeding: {label}")
        total += _post_script(client, channel, script)

    print(
        f"Done. Posted {total} messages across {len(INCIDENTS)} incident threads "
        f"to channel {channel}."
    )
    print(
        "Demo: /incident payment-api 500s spiking sev2  "
        "(set WARROOM_HISTORY_CHANNEL_ID to this channel for history fallback)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
