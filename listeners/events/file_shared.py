"""Scribe intake: audio/video file_shared → real STT → staged decisions."""

from __future__ import annotations

import logging
from logging import Logger

from slack_bolt import BoltContext
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from agent.scribe_pipeline import (
    fetch_file_info,
    is_audio_or_video_file,
    run_scribe_pipeline,
)

logger = logging.getLogger(__name__)


def _channel_from_file(file_info: dict, event: dict) -> str | None:
    channel_id = event.get("channel_id") or event.get("channel")
    if channel_id:
        return str(channel_id)
    # files.info shares shape: shares.public / shares.private → channel → [share meta]
    shares = file_info.get("shares") or {}
    for bucket in ("public", "private"):
        ch_map = shares.get(bucket) or {}
        if isinstance(ch_map, dict) and ch_map:
            return str(next(iter(ch_map.keys())))
    channels = file_info.get("channels") or []
    if channels:
        return str(channels[0])
    groups = file_info.get("groups") or []
    if groups:
        return str(groups[0])
    ims = file_info.get("ims") or []
    if ims:
        return str(ims[0])
    return None


def _thread_hint(file_info: dict, channel_id: str) -> str:
    shares = file_info.get("shares") or {}
    for bucket in ("public", "private"):
        ch_map = shares.get(bucket) or {}
        entries = ch_map.get(channel_id) if isinstance(ch_map, dict) else None
        if isinstance(entries, list) and entries:
            ts = entries[0].get("ts") or entries[0].get("thread_ts") or ""
            if ts:
                return str(ts)
    return ""


def handle_file_shared(
    client: WebClient,
    context: BoltContext,
    event: dict,
    logger: Logger,
):
    """On file_shared: if audio/video, run Scribe pipeline and post results."""
    file_id = event.get("file_id") or (event.get("file") or {}).get("id")
    if not file_id:
        logger.info("file_shared without file_id; ignoring")
        return

    user_id = event.get("user_id") or event.get("user") or context.user_id or ""

    try:
        file_info = fetch_file_info(client, str(file_id))
    except Exception as e:
        logger.warning("file_shared files.info failed: %s", e)
        return

    if not is_audio_or_video_file(file_info):
        logger.debug("file_shared non-audio file %s; ignoring", file_id)
        return

    channel_id = _channel_from_file(file_info, event) or context.channel_id
    if not channel_id:
        logger.warning("file_shared audio but no channel for file %s", file_id)
        return

    thread_ts = _thread_hint(file_info, str(channel_id))

    try:
        progress = client.chat_postMessage(
            channel=channel_id,
            thread_ts=thread_ts or None,
            text="Scribe: transcribing meeting audio…",
            blocks=[
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": (
                            ":microphone: *Scribe* received a meeting recording.\n"
                            "Transcribing with real STT (AssemblyAI or OpenAI Whisper)…"
                        ),
                    },
                }
            ],
        )
        progress_ts = progress.get("ts") if progress.get("ok") else None
    except SlackApiError as e:
        logger.warning("file_shared progress post failed: %s", e.response.get("error"))
        progress_ts = None

    def progress_cb(msg: str) -> None:
        if not progress_ts:
            return
        try:
            client.chat_update(
                channel=channel_id,
                ts=progress_ts,
                text=msg,
                blocks=[
                    {
                        "type": "section",
                        "text": {"type": "mrkdwn", "text": msg[:2900]},
                    }
                ],
            )
        except SlackApiError:
            logger.debug("progress update failed", exc_info=True)

    result = run_scribe_pipeline(
        client=client,
        file_id=str(file_id),
        channel_id=str(channel_id),
        user_id=str(user_id or ""),
        thread_ts=thread_ts or (progress_ts or ""),
        progress_cb=progress_cb,
    )

    # Prefer posting results in the progress thread so the channel stays tidy.
    reply_thread = thread_ts or progress_ts or None
    try:
        if progress_ts:
            client.chat_update(
                channel=channel_id,
                ts=progress_ts,
                text=result.text,
                blocks=result.blocks[:45] or [
                    {
                        "type": "section",
                        "text": {"type": "mrkdwn", "text": result.text[:2900]},
                    }
                ],
            )
        else:
            client.chat_postMessage(
                channel=channel_id,
                thread_ts=reply_thread,
                text=result.text,
                blocks=result.blocks[:45]
                or [
                    {
                        "type": "section",
                        "text": {"type": "mrkdwn", "text": result.text[:2900]},
                    }
                ],
            )
    except SlackApiError as e:
        logger.exception("file_shared result post failed: %s", e.response.get("error"))
        try:
            client.chat_postMessage(
                channel=channel_id,
                thread_ts=reply_thread,
                text=result.text[:3000],
            )
        except SlackApiError:
            logger.exception("file_shared plain-text fallback failed")
