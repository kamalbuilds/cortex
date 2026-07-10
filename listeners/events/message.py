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
            streamer = say_stream()
            streamer.append(markdown_text=deterministic)
            feedback_blocks = build_feedback_blocks()
            streamer.stop(blocks=feedback_blocks)
            conversation_store.set_history(
                channel_id,
                thread_ts,
                [
                    {"role": "user", "content": text},
                    {"role": "assistant", "content": deterministic},
                ],
            )
            return

        history = conversation_store.get_history(channel_id, thread_ts)

        if history:
            input_items = history + [{"role": "user", "content": text}]
        else:
            input_items = text

        result = run_agent(input_items, deps)

        streamer = say_stream()
        streamer.append(markdown_text=result.final_output)
        feedback_blocks = build_feedback_blocks()
        streamer.stop(blocks=feedback_blocks)

        conversation_store.set_history(channel_id, thread_ts, result.to_input_list())

    except Exception as e:
        logger.exception(f"Failed to handle message: {e}")
        say(
            text=f":warning: Ledger hit a snag. ({e})",
            thread_ts=event.get("thread_ts") or event.get("ts"),
        )
