import re
from logging import Logger

from slack_bolt import BoltContext, Say, SayStream, SetStatus
from slack_sdk import WebClient

from agent import AgentDeps, run_agent
from agent.pipeline import run_deterministic_pipeline
from listeners.views.feedback_builder import build_feedback_blocks
from thread_context import conversation_store

LOADING = [
    "Checking company brain…",
    "Searching live workspace context via RTS…",
    "Expanding threads…",
    "Synthesizing evidence…",
    "Staging brain / decision proposal…",
]


def handle_app_mentioned(
    client: WebClient,
    context: BoltContext,
    event: dict,
    logger: Logger,
    say: Say,
    say_stream: SayStream,
    set_status: SetStatus,
):
    """Handle @Ledger mentions in channels."""
    try:
        channel_id = context.channel_id
        text = event.get("text", "")
        thread_ts = event.get("thread_ts") or event["ts"]
        user_id = context.user_id

        cleaned_text = re.sub(r"<@[A-Z0-9]+>", "", text).strip()

        if not cleaned_text:
            say(
                text=(
                    "I'm *Cortex* (Ledger) — your company brain in Slack.\n"
                    "• Why did we kill project Gizmo?\n"
                    "• Write an SOP for engineer onboarding from how we actually do it\n"
                    "• What is already in the company brain?"
                ),
                thread_ts=thread_ts,
            )
            return

        set_status(status="Reconstructing decision…", loading_messages=LOADING)

        deps = AgentDeps(
            client=client,
            user_id=user_id,
            channel_id=channel_id,
            thread_ts=thread_ts,
            message_ts=event["ts"],
            user_token=context.user_token,
            action_token=event.get("assistant_thread", {}).get("action_token")
            or event.get("action_token"),
            team_id=context.team_id,
        )

        # Reliable demo path: RTS + structured Decision/SOP without free-model flakiness
        deterministic = run_deterministic_pipeline(cleaned_text, deps)
        if deterministic is not None:
            streamer = say_stream()
            streamer.append(markdown_text=deterministic)
            feedback_blocks = build_feedback_blocks()
            streamer.stop(blocks=feedback_blocks)
            conversation_store.set_history(
                channel_id,
                thread_ts,
                [
                    {"role": "user", "content": cleaned_text},
                    {"role": "assistant", "content": deterministic},
                ],
            )
            return

        history = conversation_store.get_history(channel_id, thread_ts)

        if history:
            input_items = history + [{"role": "user", "content": cleaned_text}]
        else:
            input_items = cleaned_text

        result = run_agent(input_items, deps)

        streamer = say_stream()
        streamer.append(markdown_text=result.final_output)
        feedback_blocks = build_feedback_blocks()
        streamer.stop(blocks=feedback_blocks)

        conversation_store.set_history(channel_id, thread_ts, result.to_input_list())

    except Exception as e:
        logger.exception(f"Failed to handle app mention: {e}")
        say(
            text=f":warning: Ledger hit a snag. ({e})",
            thread_ts=event.get("thread_ts") or event["ts"],
        )
