"""Scribe pipeline: meeting audio → transcript → cited decisions + action items.

Reuses Cortex ``filter_evidence`` + ``synthesize_decision_answer``. Stages via
``decision_store`` + ``brain_store`` with a shared id so Confirm reuses the
existing Write Decision Canvas path. Action items get their own Confirm/Discard
Block Kit controls.
"""

from __future__ import annotations

import logging
import re
import secrets
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from agent.brain_store import brain_store
from agent.decision_store import decision_store
from agent.pipeline import (
    filter_evidence,
    synthesize_decision_answer,
)
from agent.stt import TranscriptResult, TranscriptTurn, transcribe_audio

logger = logging.getLogger(__name__)

AUDIO_MIME_PREFIXES = ("audio/", "video/")
AUDIO_EXTENSIONS = (
    ".mp3",
    ".m4a",
    ".wav",
    ".ogg",
    ".webm",
    ".mp4",
    ".mov",
    ".flac",
    ".aac",
    ".mpeg",
)

# Action-item cues from spoken meetings (I'll / can you / by Friday / can own).
_ACTION_ITEM_RE = re.compile(
    r"(?is)(?:"
    r"\bi['’]?ll\b"
    r"|\bcan you\b"
    r"|\bcould you\b"
    r"|\bcan\s+\w+\s+own\b"
    r"|\bplease\s+\w+\s+own\b"
    r"|\bby\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|eow|eod)\b"
    r"|\bown(?:s|ing)?\s+the\b"
    r").+"
)

_DUE_RE = re.compile(
    r"\bby\s+(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|EOW|EOD)\b",
    re.I,
)
_OWNER_RE = re.compile(
    r"\b([A-Z][a-z]+)\s+can\s+own\b|\bcan you\b|\bI['’]?ll\b",
    re.I,
)

MEETING_QUERY = (
    "what decisions and action items from this meeting "
    "kill ship rollout migration decision"
)


@dataclass
class ActionItem:
    item_id: str
    task: str
    quote: str
    speaker: str
    offset: str
    proposed_owner: str
    proposed_due: str
    node_id: str | None = None


@dataclass
class ScribeResult:
    text: str
    blocks: list[dict[str, Any]]
    transcript: TranscriptResult | None = None
    decision_id: str | None = None
    action_items: list[ActionItem] = field(default_factory=list)
    error: str | None = None


def is_audio_or_video_file(file_info: dict[str, Any]) -> bool:
    mime = (file_info.get("mimetype") or file_info.get("filetype") or "").lower()
    name = (file_info.get("name") or file_info.get("title") or "").lower()
    if any(mime.startswith(p) for p in AUDIO_MIME_PREFIXES):
        return True
    # Slack sometimes reports filetype without full mime
    if mime in {"mp3", "m4a", "wav", "ogg", "webm", "mp4", "mov", "flac", "aac", "mpeg"}:
        return True
    return any(name.endswith(ext) for ext in AUDIO_EXTENSIONS)


def turns_to_messages(turns: list[TranscriptTurn]) -> list[dict[str, Any]]:
    """Adapt STT turns into Cortex message dicts.

    ``message_ts`` is a transcript offset ``mm:ss`` (not a Slack timestamp).
    ``permalink`` is a bracket citation string for evidence bullets.
    """
    messages: list[dict[str, Any]] = []
    for turn in turns:
        text = (turn.text or "").strip()
        if not text:
            continue
        offset = turn.offset_label()
        speaker = (turn.speaker or "Speaker").strip()
        messages.append(
            {
                "author_name": f"[{offset}] {speaker}",
                "author_user_id": None,
                "channel_id": "meeting",
                "channel_name": "meeting",
                "content": text,
                "text": text,
                "message_ts": offset,
                "thread_ts": offset,
                # No Slack permalink for audio; citation is [mm:ss] in author_name.
                "permalink": "",
                "bot_id": None,
                "source": "transcript",
            }
        )
    return messages


def _meeting_decision_title(messages: list[dict[str, Any]]) -> str | None:
    """Best-effort short title from decision-bearing transcript lines."""
    for m in messages:
        c = (m.get("content") or m.get("text") or "").strip()
        if not c:
            continue
        low = c.lower()
        if re.search(r"\bkill\w*.*\bv2\b|\bv2\b.*\bkill\w*", low) and re.search(
            r"\bv1\b|\bship\w*", low
        ):
            return "Kill v2 rollout, ship v1"
        if re.search(r"\b(kill\w*|decid\w*|cancel\w*|approved)\b", low):
            cleaned = re.sub(r"\s+", " ", c).strip()
            if len(cleaned) > 80:
                cleaned = cleaned[:77] + "…"
            return cleaned
    return None


def extract_action_items(messages: list[dict[str, Any]]) -> list[ActionItem]:
    """Pull action-item candidates with simple spoken-language regex."""
    items: list[ActionItem] = []
    seen: set[str] = set()
    for m in messages:
        content = (m.get("content") or m.get("text") or "").strip()
        if not content:
            continue
        if not _ACTION_ITEM_RE.search(content):
            continue
        key = re.sub(r"\s+", " ", content.lower())[:160]
        if key in seen:
            continue
        seen.add(key)

        due_m = _DUE_RE.search(content)
        proposed_due = due_m.group(0) if due_m else "unspecified"

        owner_m = _OWNER_RE.search(content)
        proposed_owner = "unassigned"
        if owner_m:
            if owner_m.group(1):
                proposed_owner = owner_m.group(1)
            elif re.search(r"\bI['’]?ll\b", content, re.I):
                speaker = m.get("author_name") or "Speaker"
                # strip [mm:ss] prefix if present
                proposed_owner = re.sub(r"^\[\d{1,2}:\d{2}\]\s*", "", str(speaker))
            elif re.search(r"\bcan you\b", content, re.I):
                proposed_owner = "assignee (from 'can you')"

        offset = str(m.get("message_ts") or "00:00")
        speaker = str(m.get("author_name") or "Speaker")
        item_id = secrets.token_urlsafe(6)
        items.append(
            ActionItem(
                item_id=item_id,
                task=content[:240],
                quote=content[:240],
                speaker=speaker,
                offset=offset,
                proposed_owner=proposed_owner,
                proposed_due=proposed_due,
            )
        )
    return items


def download_slack_file(client: WebClient, file_info: dict[str, Any]) -> tuple[bytes, str, str]:
    """Download file bytes via Slack private URL. Returns (bytes, filename, mimetype)."""
    url = (
        file_info.get("url_private_download")
        or file_info.get("url_private")
        or file_info.get("url_download")
    )
    if not url:
        raise RuntimeError(
            "Slack file has no private download URL. "
            "Ensure the bot has `files:read` and the file is accessible."
        )
    # Guard: only fetch slack-hosted private URLs
    host = urlparse(str(url)).hostname or ""
    if "slack.com" not in host and "slack-files.com" not in host and "slack-edge.com" not in host:
        raise RuntimeError(f"Refusing to download non-Slack file host: {host}")

    token = client.token
    if not token:
        raise RuntimeError("Slack client has no bot token for file download.")

    import urllib.request

    req = urllib.request.Request(
        str(url),
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = resp.read()
    except Exception as e:
        raise RuntimeError(f"Failed to download Slack file: {e}") from e

    if not data:
        raise RuntimeError("Downloaded Slack file was empty.")

    filename = file_info.get("name") or file_info.get("title") or "meeting.wav"
    mime = file_info.get("mimetype") or "application/octet-stream"
    return data, str(filename), str(mime)


def fetch_file_info(client: WebClient, file_id: str) -> dict[str, Any]:
    try:
        resp = client.files_info(file=file_id)
    except SlackApiError as e:
        raise RuntimeError(
            f"files.info failed: {e.response.get('error') if e.response else e}"
        ) from e
    if not resp.get("ok"):
        raise RuntimeError(f"files.info not ok: {resp.get('error')}")
    info = resp.get("file") or {}
    if not isinstance(info, dict):
        raise RuntimeError("files.info returned unexpected file payload")
    return info


def _action_item_blocks(item: ActionItem) -> list[dict[str, Any]]:
    node_id = item.node_id or item.item_id
    section = (
        f":clipboard: *Action item*\n"
        f"{item.task}\n\n"
        f"*Quote* `{item.offset}` — {item.quote[:180]}\n"
        f"*Proposed owner:* {item.proposed_owner} · *Due:* {item.proposed_due}"
    )
    return [
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": section[:2900]},
        },
        {
            "type": "actions",
            "block_id": f"scribe_ai_{node_id}",
            "elements": [
                {
                    "type": "button",
                    "action_id": "confirm_action_item",
                    "text": {"type": "plain_text", "text": "Confirm action item"},
                    "style": "primary",
                    "value": node_id,
                },
                {
                    "type": "button",
                    "action_id": "discard_action_item",
                    "text": {"type": "plain_text", "text": "Discard"},
                    "value": node_id,
                },
            ],
        },
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": (
                        f":microphone: From meeting transcript · "
                        f"proposed · id `{node_id}`"
                    ),
                }
            ],
        },
    ]


def _decision_blocks_for_scribe(
    chat: str,
    decision_id: str,
    title: str,
    status: str,
    confidence: str,
) -> list[dict[str, Any]]:
    """Same Confirm path as Cortex: write_decision_canvas / discard_decision."""
    header = (
        f":microphone: *Scribe · meeting decision staged*\n"
        f"*Source:* `transcript` · *Confidence:* from evidence gate\n\n"
    )
    body = header + chat
    return [
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": body[:2900]},
        },
        {
            "type": "actions",
            "block_id": f"scribe_decision_{decision_id}",
            "elements": [
                {
                    "type": "button",
                    "action_id": "write_decision_canvas",
                    "text": {"type": "plain_text", "text": "Write Decision Canvas"},
                    "style": "primary",
                    "value": decision_id,
                },
                {
                    "type": "button",
                    "action_id": "post_decision_summary",
                    "text": {"type": "plain_text", "text": "Post summary in thread"},
                    "value": decision_id,
                },
                {
                    "type": "button",
                    "action_id": "discard_decision",
                    "text": {"type": "plain_text", "text": "Discard"},
                    "value": decision_id,
                },
            ],
        },
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": (
                        f":brain: Staged *{title}* · `{status}` · {confidence} · "
                        f"mode `transcript` · id `{decision_id}`"
                    ),
                }
            ],
        },
    ]


def run_scribe_pipeline(
    *,
    client: WebClient,
    file_id: str,
    channel_id: str,
    user_id: str,
    thread_ts: str = "",
    progress_cb: Any | None = None,
) -> ScribeResult:
    """End-to-end: download → STT → adapt → evidence gate → stage → Block Kit.

    ``progress_cb`` is an optional callable(str) for progress posts.
    """

    def progress(msg: str) -> None:
        if progress_cb:
            try:
                progress_cb(msg)
            except Exception:
                logger.exception("scribe progress_cb failed")

    try:
        progress(":inbox_tray: Fetching meeting file…")
        file_info = fetch_file_info(client, file_id)
        if not is_audio_or_video_file(file_info):
            return ScribeResult(
                text="Not an audio/video file; Scribe ignored it.",
                blocks=[],
                error="not_audio",
            )

        progress(":arrow_down: Downloading audio…")
        audio_bytes, filename, mime = download_slack_file(client, file_info)

        progress(":speech_balloon: Transcribing (real STT)…")
        transcript = transcribe_audio(
            audio_bytes, filename=filename, mime_type=mime
        )

        messages = turns_to_messages(transcript.turns)
        if not messages:
            return ScribeResult(
                text=(
                    "Transcription returned no speaker turns. "
                    "Nothing to extract. No fabricated decisions."
                ),
                blocks=[
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": (
                                ":warning: Empty transcript turns from STT. "
                                "Scribe will not invent decisions."
                            ),
                        },
                    }
                ],
                transcript=transcript,
                error="empty_turns",
            )

        progress(":mag: Extracting decisions and action items…")
        action_items = extract_action_items(messages)

        # Decision path: same evidence gate as Cortex (no quote → no decision).
        filtered = filter_evidence(
            messages,
            query=MEETING_QUERY,
            user_id=user_id,
            extra_tokens=(
                "kill",
                "killing",
                "ship",
                "shipping",
                "rollout",
                "migration",
                "v1",
                "v2",
                "decision",
                "instead",
            ),
        )
        chat, title, markdown, status, confidence = synthesize_decision_answer(
            MEETING_QUERY, filtered
        )
        # Prefer a concrete title from transcript decision language when the
        # generic synthesizer falls back to "Decision reconstruction".
        if status != "insufficient" and title in {
            "Decision reconstruction",
            "Insufficient evidence",
        }:
            title = _meeting_decision_title(filtered) or title
            markdown = re.sub(
                r"(# Decision Record: ).+",
                rf"\g<1>{title}",
                markdown,
                count=1,
            )

        blocks: list[dict[str, Any]] = []
        decision_id: str | None = None

        # Transcript preview always shown (real STT text, never canned).
        preview_lines = []
        for m in messages[:8]:
            preview_lines.append(
                f"`{m.get('message_ts')}` {m.get('author_name')}: "
                f"{(m.get('content') or '')[:160]}"
            )
        preview = "\n".join(preview_lines) if preview_lines else "_(no lines)_"
        provider = transcript.provider or "stt"
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": (
                        f":microphone: *Scribe transcript* (`{provider}`)\n"
                        f"{preview[:2800]}"
                    ),
                },
            }
        )

        if status == "insufficient":
            blocks.append(
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": (
                            ":warning: *No decision language found in the transcript.*\n"
                            "Scribe will not invent a decision. Review the transcript above."
                        ),
                    },
                }
            )
        else:
            decision_id = secrets.token_urlsafe(8)
            decision_store.put(
                title=title[:80],
                markdown=markdown,
                channel_id=channel_id,
                thread_ts=thread_ts,
                user_id=user_id,
                decision_id=decision_id,
            )
            brain_store.put(
                node_type="decision",
                title=title[:120],
                markdown=markdown,
                channel_id=channel_id,
                thread_ts=thread_ts,
                user_id=user_id,
                evidence_summary=f"Scribe meeting transcript ({provider})"[:500],
                status="proposed",
                node_id=decision_id,
            )
            blocks.extend(
                _decision_blocks_for_scribe(
                    chat, decision_id, title, status, confidence
                )
            )

        staged_items: list[ActionItem] = []
        for item in action_items:
            node = brain_store.put(
                node_type="commitment",
                title=item.task[:120],
                markdown=(
                    f"# Action item\n\n"
                    f"**Task:** {item.task}\n\n"
                    f"**Proposed owner:** {item.proposed_owner}\n\n"
                    f"**Proposed due:** {item.proposed_due}\n\n"
                    f"## Evidence (transcript)\n"
                    f"- `[{item.offset}]` {item.speaker}: \"{item.quote}\"\n\n"
                    f"---\n_Staged by Scribe from meeting audio. Confirm before brain commit._"
                ),
                channel_id=channel_id,
                thread_ts=thread_ts,
                user_id=user_id,
                evidence_summary=item.quote[:500],
                status="proposed",
            )
            item.node_id = node.node_id
            staged_items.append(item)
            blocks.extend(_action_item_blocks(item))

        if not action_items:
            blocks.append(
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": (
                            "_No action-item phrasing detected "
                            "(I'll / can you / by Friday / can own)._"
                        ),
                    },
                }
            )

        n_dec = 1 if decision_id else 0
        n_ai = len(staged_items)
        summary = (
            f"Scribe ready: {n_dec} decision(s), {n_ai} action item(s) for review "
            f"(provider `{provider}`)."
        )
        return ScribeResult(
            text=summary,
            blocks=blocks,
            transcript=transcript,
            decision_id=decision_id,
            action_items=staged_items,
        )
    except RuntimeError as e:
        logger.warning("scribe pipeline runtime error: %s", e)
        msg = str(e)
        return ScribeResult(
            text=msg,
            blocks=[
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": f":warning: *Scribe could not finish*\n```{msg[:2500]}```",
                    },
                }
            ],
            error=msg,
        )
    except Exception as e:
        logger.exception("scribe pipeline failed")
        msg = f"Unexpected Scribe error: {e}"
        return ScribeResult(
            text=msg,
            blocks=[
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": f":x: *Scribe failed*\n```{msg[:2500]}```",
                    },
                }
            ],
            error=msg,
        )
