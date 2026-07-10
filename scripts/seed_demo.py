#!/usr/bin/env python3
"""Seed a demo decision trail about Project Gizmo for Ledger demos.

Usage:
  export SLACK_BOT_TOKEN=xoxb-...
  export SEED_CHANNEL_ID=C...
  python scripts/seed_demo.py

The bot must be in the channel (invite @Ledger first).
Messages create searchable history for: "Why did we kill project Gizmo?"
"""

from __future__ import annotations

import os
import sys
import time

from dotenv import load_dotenv
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

load_dotenv()

SCRIPT = [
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


def main() -> int:
    token = os.environ.get("SLACK_BOT_TOKEN")
    channel = os.environ.get("SEED_CHANNEL_ID")
    # Enterprise sandboxes require team_id on some Web API methods.
    team_id = os.environ.get("SEED_TEAM_ID") or os.environ.get("SLACK_TEAM_ID")
    if not token or not channel:
        print("Set SLACK_BOT_TOKEN and SEED_CHANNEL_ID", file=sys.stderr)
        return 1

    client = WebClient(token=token)
    try:
        join_kwargs = {"channel": channel}
        if team_id:
            # join ignores team_id; list/create may need it in org installs
            pass
        client.conversations_join(channel=channel)
    except SlackApiError as e:
        if e.response.get("error") not in {"already_in_channel", "method_not_supported_for_channel_type"}:
            print(f"join warning: {e.response.get('error')}", file=sys.stderr)

    parent_ts = None
    print(f"Seeding decision trail into {channel}…")

    for kind, text in SCRIPT:
        try:
            if kind == "reply" and parent_ts:
                resp = client.chat_postMessage(
                    channel=channel, text=text, thread_ts=parent_ts
                )
            else:
                resp = client.chat_postMessage(channel=channel, text=text)
                if kind == "thread":
                    parent_ts = resp["ts"]
            print(f"  posted {resp['ts']}: {text[:60]}…")
            time.sleep(0.4)
        except SlackApiError as e:
            print(f"Failed: {e.response.get('error')}", file=sys.stderr)
            return 1

    print("\nDone. Demo prompt:")
    print('  @Ledger Why did we kill project Gizmo?')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
