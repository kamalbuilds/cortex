"""Slash command: /scribe help (and usage for meeting uploads)."""

from __future__ import annotations

from logging import Logger

from slack_bolt import Ack, BoltContext, Respond
from slack_sdk import WebClient

HELP_TEXT = """:microphone: *Scribe* turns meeting audio into cited decisions and action items.

*How to use*
1. Record a short standup / planning clip (60–90s is ideal).
2. Share the audio or video file in a channel where Scribe is invited.
3. Scribe downloads the file, runs *real* speech-to-text (AssemblyAI or OpenAI Whisper), then stages:
   • Decision Record (Confirm → Write Decision Canvas)
   • Action items (Confirm / Discard each)
4. Nothing enters the company brain until a human clicks Confirm.

*Commands*
• `/scribe` or `/scribe help` — this message
• Drop a `.wav` / `.m4a` / `.mp3` / `.mp4` in-channel — auto intake via `file_shared`

*Setup*
```
export ASSEMBLYAI_API_KEY=...   # preferred
# or
export OPENAI_API_KEY=...       # Whisper (direct OpenAI, not OpenRouter)
```

*Fixture for demos*
```
python scripts/make_scribe_fixture.py
# upload assets/scribe/fixture.wav
```

Scribe never fabricates a transcript. If STT is unconfigured or fails, you get a clear error instead of a canned note.
"""


def handle_scribe_command(
    ack: Ack,
    command: dict,
    respond: Respond,
    client: WebClient,
    context: BoltContext,
    logger: Logger,
):
    ack()
    text = (command.get("text") or "").strip().lower()
    if text in {"", "help", "?", "usage", "start"}:
        respond(response_type="ephemeral", text=HELP_TEXT)
        return

    respond(
        response_type="ephemeral",
        text=(
            f"Unknown `/scribe` argument: `{text}`\n\n"
            "Try `/scribe help`, or share a meeting audio file in this channel."
        ),
    )
