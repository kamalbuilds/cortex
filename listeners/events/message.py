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


def handle_message(
    client: WebClient,
    context: BoltContext,
    event: dict,
    logger: Logger,
    say: Say,
    say_stream: SayStream,
    set_status: SetStatus,
):
    """Handle DM messages and threads Ledger is already engaged in."""
    if event.get("subtype"):
        return
    if event.get("bot_id"):
        return

    is_dm = event.get("channel_type") == "im"
    is_thread_reply = event.get("thread_ts") is not None

    if is_dm:
        pass
    elif is_thread_reply:
        history = conversation_store.get_history(context.channel_id, event["thread_ts"])
        if history is None:
            return
    else:
        return

    try:
        channel_id = context.channel_id
        text = event.get("text", "")
        thread_ts = event.get("thread_ts") or event["ts"]
        user_id = context.user_id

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

        deterministic = run_deterministic_pipeline(text, deps)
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
                    {"role": "user", "content": text},
                    {"role": "assistant", "content": deterministic.text},
                ],
            )
            return

        history = conversation_store.get_history(channel_id, thread_ts)

        if history:
            input_items = history + [{"role": "user", "content": text}]
        else:
            input_items = text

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
        logger.exception(f"Failed to handle message: {e}")
        say(
            text=f":warning: Ledger hit a snag. ({e})",
            thread_ts=event.get("thread_ts") or event.get("ts"),
        )
