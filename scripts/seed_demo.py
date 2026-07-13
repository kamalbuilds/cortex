#!/usr/bin/env python3
"""Seed demo trails for Cortex company-brain workflows.

Usage:
  export SLACK_BOT_TOKEN=xoxb-...
  export SEED_CHANNEL_ID=C...   # recommended; defaults to #general via team_id list
  export SEED_TEAM_ID=T0BGHG31V7U
  python scripts/seed_demo.py

Every message is prefixed "[demo seed]" and tagged with a run id so repeated
runs are distinguishable in the channel instead of blending into one blob.
Before a demo, run scripts/clear_brain.py to reset local brain/decision
state; this script only posts to Slack, it never touches the local store.
"""

from __future__ import annotations

import os
import sys
import time
from datetime import datetime, timezone

from dotenv import load_dotenv
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

load_dotenv()

SEED_TAG = "[demo seed]"

GIZMO = [
    (
        None,
        ":rocket: *Project Gizmo* kickoff. Goal: ship multiplayer whiteboards for enterprise by Q3.",
    ),
    (
        None,
        "Usage data from beta: 12% WAU. Sales pipeline is soft. Should we double down or cut?",
    ),
    (
        None,
        "I'm hearing support load is 3x similar products. Engineering velocity is dropping on core.",
    ),
    (
        "thread",
        "Proposal: *kill Project Gizmo* after the beta, reassign the team to core reliability.",
    ),
    (
        "reply",
        "Counterpoint: design thinks Gizmo differentiates us in enterprise RFPs. Can we keep a thin wedge?",
    ),
    (
        "reply",
        "Finance: burn is too high for 12% WAU. Recommend full stop unless we have a signed lighthouse logo by Friday.",
    ),
    (
        "reply",
        "Decision from product leadership sync (Mar 12): *we are killing Project Gizmo*. "
        "Rationale: low engagement, high support cost, opportunity cost on reliability. "
        "Design's thin-wedge idea deferred to H2 exploration, not active build. "
        "Owners: product + eng leads to communicate and reassign by EOW.",
    ),
    (
        None,
        "Follow-up: customer comms draft for Gizmo beta users will go out Thursday. Tracking in this channel.",
    ),
]

ONBOARDING = [
    (
        None,
        ":wave: *Engineer onboarding* - writing down how we actually do day 1-5 (not the wiki fantasy version).",
    ),
    (
        "thread",
        "Day 1 checklist we always run: (1) invite to #eng + #product, (2) grant GitHub org + 1Password vault, "
        "(3) pair with buddy for first deploy to staging, (4) schedule 30m with eng manager.",
    ),
    (
        "reply",
        "Important: *never* give production AWS on day 1. Staging only until first PR is merged.",
    ),
    (
        "reply",
        "Buddy is responsible for posting a short 'new hire intro' in #watercooler. Skip and people feel invisible.",
    ),
    (
        None,
        "Day 3-5: new hire shadows one incident channel if any, then owns a small docs PR. "
        "Done when they can run `make test` and open a PR without asking where CI is.",
    ),
]


RISK_REGISTER = [
    (
        None,
        ":rotating_light: *Launch risk review* for Edge accounts. We are carrying risk on vendor lock-in, support coverage, and migration rollback.",
    ),
    (
        "thread",
        "Risk: vendor lock-in on the new search provider. Exposure is high if export tooling slips before enterprise rollout. Owner: Theo, severity high.",
    ),
    (
        "reply",
        "Risk: support coverage is thin next week. If Edge rollout has an outage, response time will miss our customer SLA. Owner: Jules, severity medium.",
    ),
    (
        "reply",
        "Risk: migration rollback runbook is incomplete. Owner: Mira, severity high until staging replay passes.",
    ),
    (
        None,
        "Risk follow-up: technical debt in billing webhooks could trigger duplicate invoices during launch. Owner: finance eng (Priya), severity medium.",
    ),
]

COMMITMENTS = [
    (
        None,
        ":handshake: *Weekly commitments* for Edge launch. Capturing who promised what so Cortex can track it.",
    ),
    (
        "thread",
        "I will ship the rollback runbook by Friday and post it in #eng. Owner: Mira.",
    ),
    (
        "reply",
        "Support committed to publish the escalation matrix by EOW. Owner: Jules, due EOW.",
    ),
    (
        "reply",
        "Data team will deliver the migration diff report by Tuesday. This is a launch blocker until done.",
    ),
    (
        None,
        "We committed this week to send Edge customer comms before rollout. Owner: Priya, due Thursday.",
    ),
]

ACTION_ITEMS = [
    (
        None,
        ":white_check_mark: *Edge launch standup* - this thread has action items Cortex should extract.",
    ),
    (
        "thread",
        "Action item: Mira owns rollback runbook updates by Friday. Please include staging replay screenshots.",
    ),
    (
        "reply",
        "Follow-up: Jules owns support escalation matrix by EOW and should tag #support-leads for review.",
    ),
    (
        "reply",
        "Todo: Priya drafts customer comms by Thursday. Owner: Priya. Need legal review before send.",
    ),
    (
        "reply",
        "Assign data diff report to Theo, due Tuesday. This blocks launch readiness review.",
    ),
]

CHANGE_DIGEST = [
    (
        None,
        ":newspaper: *Daily change digest input* - decisions, blockers, launches, and risks since yesterday.",
    ),
    (
        None,
        "Decision: Edge rollout moves from Wednesday to Friday after support raised coverage concerns.",
    ),
    (
        None,
        "Blocker: migration diff report is still waiting on data export permissions from Theo.",
    ),
    (
        None,
        "Launch update: billing webhook fix shipped to staging and rollout validation starts today.",
    ),
    (
        None,
        "Risk: rollback runbook remains incomplete, so launch severity stays medium until replay passes.",
    ),
]


NAMED_SCRIPTS = [
    ("Gizmo decision thread", GIZMO),
    ("Engineer onboarding SOP thread", ONBOARDING),
    ("Risk register thread", RISK_REGISTER),
    ("Commitments thread", COMMITMENTS),
    ("Action items thread", ACTION_ITEMS),
    ("Change digest thread", CHANGE_DIGEST),
]


def _post_script(
    client: WebClient, channel: str, script: list, run_id: str
) -> list[dict]:
    """Post one seed thread. Returns per-message records (ts, permalink, text)."""
    parent_ts = None
    posted: list[dict] = []
    for kind, text in script:
        body = f"{SEED_TAG} {text}"
        kwargs = {"channel": channel, "text": body}
        # Appear as a distinct demo persona when scope allows (chat:write.customize)
        kwargs["username"] = f"Demo Teammate ({run_id})"
        kwargs["icon_emoji"] = ":bust_in_silhouette:"
        if kind == "reply" and parent_ts:
            kwargs["thread_ts"] = parent_ts
        try:
            resp = client.chat_postMessage(**kwargs)
        except SlackApiError:
            # Fallback without customize (chat:write.customize scope missing)
            kwargs.pop("username", None)
            kwargs.pop("icon_emoji", None)
            resp = client.chat_postMessage(**kwargs)
        if kind == "thread":
            parent_ts = resp["ts"]
        ts = resp["ts"]
        permalink = None
        try:
            perma_resp = client.chat_getPermalink(channel=channel, message_ts=ts)
            permalink = perma_resp.get("permalink")
        except SlackApiError as e:
            print(
                f"  (permalink lookup failed for {ts}: {e.response.get('error')})",
                file=sys.stderr,
            )
        posted.append({"ts": ts, "permalink": permalink, "text": text})
        print(f"  posted {ts}: {text[:55]}...")
        time.sleep(0.35)
    return posted


def _existing_seed_count(client: WebClient, channel: str) -> int:
    """Best-effort count of prior [demo seed] messages already in the channel.

    Used only to warn about re-runs; never blocks or dedupes automatically
    since Slack has no unique-message constraint to key off.
    """
    try:
        history = client.conversations_history(channel=channel, limit=200)
    except SlackApiError:
        return 0
    messages = history.get("messages") or []
    return sum(1 for m in messages if SEED_TAG in (m.get("text") or ""))


def main() -> int:
    token = os.environ.get("SLACK_BOT_TOKEN")
    if not token:
        print("Set SLACK_BOT_TOKEN", file=sys.stderr)
        return 1

    team_id = os.environ.get("SEED_TEAM_ID") or os.environ.get("SLACK_TEAM_ID")
    client = WebClient(token=token)
    channel = os.environ.get("SEED_CHANNEL_ID")

    if not channel:
        print(
            "SEED_CHANNEL_ID not set; falling back to auto-detected #general. "
            "Set SEED_CHANNEL_ID for a deterministic demo channel.",
            file=sys.stderr,
        )
        kwargs = {"types": "public_channel", "limit": 50}
        if team_id:
            kwargs["team_id"] = team_id
        chans = client.conversations_list(**kwargs).get("channels") or []
        for c in chans:
            if c.get("name") == "general":
                channel = c["id"]
                break
        if not channel and chans:
            channel = chans[0]["id"]

    if not channel:
        print("No channel; set SEED_CHANNEL_ID", file=sys.stderr)
        return 1

    try:
        client.conversations_join(channel=channel)
    except SlackApiError as e:
        if e.response.get("error") not in {
            "already_in_channel",
            "method_not_supported_for_channel_type",
        }:
            print(f"join warning: {e.response.get('error')}", file=sys.stderr)

    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")

    existing = _existing_seed_count(client, channel)
    if existing:
        print(
            f"Found {existing} existing {SEED_TAG} message(s) already in {channel} "
            f"from a previous run. This run posts a fresh labeled set (run {run_id}); "
            "run scripts/clear_brain.py first to reset local brain state, and "
            "manually delete old seed messages in Slack if you want a pristine channel."
        )

    print(f"Seeding Cortex workflow evidence into {channel} (run {run_id})...")
    results: dict[str, list[dict]] = {}
    try:
        for label, script in NAMED_SCRIPTS:
            print(f"-- {label} --")
            results[label] = _post_script(client, channel, script, run_id)
    except SlackApiError as e:
        print(f"Failed: {e.response.get('error')}", file=sys.stderr)
        return 1

    total = sum(len(v) for v in results.values())
    print(f"\nPosted {total} message(s) in run {run_id}:")
    for label, records in results.items():
        print(f"\n{label}:")
        for r in records:
            link = r["permalink"] or "(no permalink; check chat:write.customize/permalink scopes)"
            print(f"  {link}\n    {r['text'][:80]}")

    print("\nDemo prompts:")
    print("  @Cortex Why did we kill project Gizmo?")
    print("  @Cortex Write an SOP for engineer onboarding from how we actually do it")
    print("  @Cortex What risks are we carrying?")
    print("  @Cortex What did we commit to this week?")
    print("  @Cortex Extract action items from this thread")
    print("  @Cortex What changed since yesterday?")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
