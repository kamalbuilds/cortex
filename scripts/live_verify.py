#!/usr/bin/env python3
"""Live end-to-end verification against the real Slack sandbox.

Exercises the deterministic Cortex pipeline, Canvas write, and reaction capture
using the bot token in .env, then writes E2E_VERIFICATION.md with real evidence
(permalinks, canvas ids, timings). Safe to re-run: seeding is skipped if the
demo trails are already present.

Usage:
  .venv/bin/python scripts/live_verify.py
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone

from dotenv import load_dotenv
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

load_dotenv()

from agent.deps import AgentDeps  # noqa: E402
from agent.brain_store import brain_store  # noqa: E402
from agent.pipeline import run_deterministic_pipeline  # noqa: E402
from listeners.events.reaction_added import handle_reaction_added  # noqa: E402
import scripts.seed_demo as seed_demo  # noqa: E402

PROMPTS = [
    "Why did we kill project Gizmo?",
    "Write an SOP for engineer onboarding from how we actually do it",
    "What risks are we carrying?",
    "What did we commit to this week?",
    "What changed since yesterday?",
    "What is already in the company brain?",
]


def _has_action_buttons(blocks) -> list[str]:
    ids = []
    for b in blocks or []:
        if b.get("type") == "actions":
            for e in b.get("elements", []):
                ids.append(e.get("action_id"))
    return ids


def _first_lines(text: str, n: int = 6) -> str:
    return "\n".join(text.splitlines()[:n])


def main() -> int:
    token = os.environ.get("SLACK_BOT_TOKEN")
    if not token:
        print("SLACK_BOT_TOKEN missing")
        return 1
    client = WebClient(token=token)

    report: dict = {"generated_at": datetime.now(timezone.utc).isoformat()}

    auth = client.auth_test()
    report["auth"] = {
        "ok": auth.get("ok"),
        "team": auth.get("team"),
        "url": auth.get("url"),
        "user": auth.get("user"),
        "bot_user_id": auth.get("user_id"),
    }
    bot_user_id = auth.get("user_id")

    channel = os.environ.get("SEED_CHANNEL_ID")
    team_id = os.environ.get("SEED_TEAM_ID") or os.environ.get("SLACK_TEAM_ID")
    if not channel:
        kwargs = {"types": "public_channel", "limit": 100}
        if team_id:
            kwargs["team_id"] = team_id
        for c in client.conversations_list(**kwargs).get("channels") or []:
            if c.get("name") == "general":
                channel = c["id"]
                break
    report["channel"] = channel
    try:
        client.conversations_join(channel=channel)
    except SlackApiError:
        pass

    # Seed only if not already present.
    hist = client.conversations_history(channel=channel, limit=100).get("messages", [])
    seeded_already = any("[demo seed]" in (m.get("text") or "") for m in hist)
    report["seeded_already"] = seeded_already
    if not seeded_already:
        for trail in [
            seed_demo.GIZMO,
            seed_demo.ONBOARDING,
            seed_demo.RISK_REGISTER,
            seed_demo.COMMITMENTS,
            seed_demo.ACTION_ITEMS,
            seed_demo.CHANGE_DIGEST,
        ]:
            seed_demo._post_script(client, channel, trail)
        time.sleep(1.0)

    # Run each workflow prompt through the real pipeline.
    results = []
    for prompt in PROMPTS:
        deps = AgentDeps(
            client=client,
            user_id=bot_user_id or "U_LOCAL",
            channel_id=channel,
            thread_ts="",
            message_ts="",
            team_id=team_id,
        )
        t0 = time.time()
        try:
            res = run_deterministic_pipeline(prompt, deps)
            elapsed = round(time.time() - t0, 2)
            if res is None:
                results.append({"prompt": prompt, "handled": False, "elapsed_s": elapsed})
                continue
            src = "unknown"
            conf = "unknown"
            for line in res.text.splitlines():
                low = line.lower()
                if "source" in low and "`" in line:
                    src = line
                if "confidence" in low and "`" in line and conf == "unknown":
                    conf = line
            results.append(
                {
                    "prompt": prompt,
                    "handled": True,
                    "elapsed_s": elapsed,
                    "action_ids": _has_action_buttons(res.blocks),
                    "preview": _first_lines(res.text, 5),
                    "source_line": src,
                }
            )
        except Exception as e:  # noqa: BLE001
            results.append({"prompt": prompt, "handled": False, "error": repr(e)})
    report["workflow_runs"] = results

    # Canvas write proof using a decision markdown.
    canvas = {"attempted": False}
    pending = None
    # Find the most recent staged decision from the Gizmo run.
    for node in brain_store.list_nodes(status="proposed", node_type="decision", limit=5):
        pending = node
        break
    if pending is not None:
        canvas["attempted"] = True
        try:
            resp = client.api_call(
                "conversations.canvases.create",
                params={
                    "channel_id": channel,
                    "title": f"E2E Decision: {pending.title}"[:100],
                    "document_content": {"type": "markdown", "markdown": pending.markdown},
                },
            )
            canvas["ok"] = resp.get("ok")
            canvas["canvas_id"] = (
                resp.get("canvas_id") or (resp.get("canvas") or {}).get("id") or resp.get("id")
            )
            canvas["error"] = resp.get("error")
        except SlackApiError as e:
            canvas["ok"] = False
            canvas["error"] = e.response.get("error")
    report["canvas_write"] = canvas

    # Reaction capture proof: post a message, then trigger the handler.
    reaction = {"attempted": True}
    try:
        posted = client.chat_postMessage(
            channel=channel,
            text="[demo seed] Decision: freeze new vendor onboarding until security review lands.",
        )
        ts = posted["ts"]
        before = len(brain_store.list_nodes(status="proposed", node_type="fact", limit=500))

        class _Ctx:
            bot_user_id = None

        _Ctx.bot_user_id = bot_user_id
        event = {
            "reaction": "brain",
            "user": "U07HUMANXYZ",
            "item": {"type": "message", "channel": channel, "ts": ts},
        }
        import logging

        handle_reaction_added(client, _Ctx, event, logging.getLogger("live_verify"))
        after = len(brain_store.list_nodes(status="proposed", node_type="fact", limit=500))
        reaction["message_ts"] = ts
        reaction["fact_nodes_before"] = before
        reaction["fact_nodes_after"] = after
        reaction["created_node"] = after > before
    except Exception as e:  # noqa: BLE001
        reaction["error"] = repr(e)
    report["reaction_capture"] = reaction

    with open("logs/e2e_report.json", "w") as f:
        json.dump(report, f, indent=2)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
