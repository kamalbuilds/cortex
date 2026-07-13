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

CAPABILITY_EXAMPLES = [
    ("Decision reconstruction", "@Cortex why did we kill project Gizmo?"),
    ("SOP from reality", "@Cortex what's our onboarding SOP?"),
    ("Risk register", "@Cortex what risks are we carrying?"),
    ("Commitment tracker", "@Cortex what did we commit to this week?"),
    ("Action items", "@Cortex extract action items from this thread"),
    ("Change digest", "@Cortex what changed since yesterday?"),
    ("People status", "@Cortex what is @user doing?"),
    ("Multiplayer board", "@Cortex build a dashboard for X"),
]


def build_capabilities_card() -> tuple[str, list[dict]]:
    """Pure builder for the fallback card shown when the reasoning-model lane fails.

    Kept dependency-free (no Slack client, no exceptions) so it is trivially unit
    testable and safe to call from an except block.
    """
    text = (
        "I could not reach the reasoning model for that one. "
        "Here is what Cortex can help with."
    )
    blocks: list[dict] = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": "Here is what Cortex can do"},
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    "I ran into trouble reaching the reasoning model for that question. "
                    "Try one of these instead, copy and paste works:"
                ),
            },
        },
        {"type": "divider"},
    ]
    for label, example in CAPABILITY_EXAMPLES:
        blocks.append(
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": f"*{label}*\n`{example}`"},
            }
        )
    return text, blocks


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

        # Reliable demo path: one structured reply + confirm buttons (no double post)
        deterministic = run_deterministic_pipeline(cleaned_text, deps)
        if deterministic is not None:
            say(
                text=deterministic.text,
                blocks=deterministic.blocks,
                thread_ts=thread_ts,
            )
            conversation_store.set_history(
                channel_id,
                thread_ts,
                [
                    {"role": "user", "content": cleaned_text},
                    {"role": "assistant", "content": deterministic.text},
                ],
            )
            return

        history = conversation_store.get_history(channel_id, thread_ts)

        if history:
            input_items = history + [{"role": "user", "content": cleaned_text}]
        else:
            input_items = cleaned_text

        try:
            result = run_agent(input_items, deps)

            streamer = say_stream()
            streamer.append(markdown_text=result.final_output)
            feedback_blocks = build_feedback_blocks()
            streamer.stop(blocks=feedback_blocks)

            conversation_store.set_history(channel_id, thread_ts, result.to_input_list())
        except Exception as agent_error:
            logger.exception(
                f"Cortex reasoning-model lane failed, showing capabilities card: {agent_error}"
            )
            card_text, card_blocks = build_capabilities_card()
            say(text=card_text, blocks=card_blocks, thread_ts=thread_ts)

    except Exception as e:
        logger.exception(f"Failed to handle app mention: {e}")
        say(
            text=f":warning: Ledger hit a snag. ({e})",
            thread_ts=event.get("thread_ts") or event["ts"],
        )
