"""Real speech-to-text clients for Scribe.

Provider order:
1. AssemblyAI when ``ASSEMBLYAI_API_KEY`` is set (preferred: diarization + timestamps)
2. OpenAI Whisper when ``OPENAI_API_KEY`` is set (direct OpenAI, not OpenRouter)

Never fabricates a transcript. Raises ``RuntimeError`` with setup instructions
when no key is present or the provider fails.
"""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

ASSEMBLYAI_UPLOAD = "https://api.assemblyai.com/v2/upload"
ASSEMBLYAI_TRANSCRIPT = "https://api.assemblyai.com/v2/transcript"
OPENAI_TRANSCRIPTIONS = "https://api.openai.com/v1/audio/transcriptions"

_SETUP_MSG = (
    "No speech-to-text API key configured. Scribe will not invent a transcript.\n\n"
    "Set one of:\n"
    "  export ASSEMBLYAI_API_KEY=...   # preferred (diarization + word timestamps)\n"
    "  export OPENAI_API_KEY=...       # Whisper fallback (direct OpenAI, not OpenRouter)\n\n"
    "Then share a short meeting audio/video file in Slack, or run:\n"
    "  python scripts/make_scribe_fixture.py\n"
    "and upload assets/scribe/fixture.wav"
)


@dataclass
class TranscriptTurn:
    """One speaker turn with a start offset in seconds."""

    speaker: str
    text: str
    start_sec: float
    end_sec: float = 0.0
    confidence: float | None = None

    def offset_label(self) -> str:
        total = max(0, int(self.start_sec))
        return f"{total // 60:02d}:{total % 60:02d}"


@dataclass
class TranscriptResult:
    text: str
    turns: list[TranscriptTurn] = field(default_factory=list)
    provider: str = ""
    duration_sec: float | None = None
    raw: dict[str, Any] = field(default_factory=dict)


def _require_key() -> tuple[str, str]:
    """Return (provider, api_key) or raise with setup instructions."""
    aai = (os.environ.get("ASSEMBLYAI_API_KEY") or "").strip()
    if aai:
        return "assemblyai", aai
    oai = (os.environ.get("OPENAI_API_KEY") or "").strip()
    if oai:
        return "openai", oai
    raise RuntimeError(_SETUP_MSG)


def transcribe_audio(
    audio_bytes: bytes,
    *,
    filename: str = "meeting.wav",
    mime_type: str = "audio/wav",
) -> TranscriptResult:
    """Transcribe raw audio/video bytes via the configured STT provider.

    Real HTTP only. Never returns a fabricated transcript on failure.
    """
    if not audio_bytes:
        raise RuntimeError("Empty audio payload; cannot transcribe.")

    provider, api_key = _require_key()
    if provider == "assemblyai":
        return _transcribe_assemblyai(audio_bytes, api_key)
    return _transcribe_openai_whisper(audio_bytes, api_key, filename=filename, mime_type=mime_type)


def _http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"STT HTTP {e.code} from {url}: {err_body}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"STT network error calling {url}: {e}") from e

    if not body:
        return {}
    try:
        parsed = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError as e:
        raise RuntimeError(f"STT returned non-JSON body from {url}") from e
    if not isinstance(parsed, dict):
        raise RuntimeError(f"STT returned unexpected JSON type from {url}")
    return parsed


def _transcribe_assemblyai(audio_bytes: bytes, api_key: str) -> TranscriptResult:
    headers = {"authorization": api_key}
    upload_headers = {**headers, "content-type": "application/octet-stream"}

    upload = _http_json(
        ASSEMBLYAI_UPLOAD,
        method="POST",
        headers=upload_headers,
        data=audio_bytes,
        timeout=120.0,
    )
    upload_url = upload.get("upload_url")
    if not upload_url:
        raise RuntimeError(f"AssemblyAI upload failed: {upload}")

    payload = json.dumps(
        {
            "audio_url": upload_url,
            "speaker_labels": True,
            "auto_chapters": False,
        }
    ).encode("utf-8")
    created = _http_json(
        ASSEMBLYAI_TRANSCRIPT,
        method="POST",
        headers={**headers, "content-type": "application/json"},
        data=payload,
        timeout=60.0,
    )
    transcript_id = created.get("id")
    if not transcript_id:
        raise RuntimeError(f"AssemblyAI create transcript failed: {created}")

    # Poll until completed or error. Demo fixtures are short; cap wait.
    poll_url = f"{ASSEMBLYAI_TRANSCRIPT}/{transcript_id}"
    deadline = time.time() + 180
    result: dict[str, Any] = {}
    while time.time() < deadline:
        result = _http_json(poll_url, headers=headers, timeout=30.0)
        status = (result.get("status") or "").lower()
        if status == "completed":
            break
        if status == "error":
            err = result.get("error") or "unknown error"
            raise RuntimeError(f"AssemblyAI transcription failed: {err}")
        time.sleep(1.5)
    else:
        raise RuntimeError(
            "AssemblyAI transcription timed out after 180s. "
            "Retry with a shorter recording."
        )

    text = (result.get("text") or "").strip()
    if not text:
        raise RuntimeError(
            "AssemblyAI returned an empty transcript. "
            "Check mic quality / that the file contains speech."
        )

    turns = _assemblyai_turns(result)
    if not turns:
        turns = [TranscriptTurn(speaker="Speaker", text=text, start_sec=0.0)]

    duration_ms = result.get("audio_duration")
    duration_sec = float(duration_ms) if duration_ms is not None else None
    # AssemblyAI audio_duration is seconds in modern API; older docs said ms.
    # Values > 1000 for a short clip almost certainly mean ms.
    if duration_sec is not None and duration_sec > 1000:
        duration_sec = duration_sec / 1000.0

    return TranscriptResult(
        text=text,
        turns=turns,
        provider="assemblyai",
        duration_sec=duration_sec,
        raw=result,
    )


def _assemblyai_turns(result: dict[str, Any]) -> list[TranscriptTurn]:
    turns: list[TranscriptTurn] = []
    utterances = result.get("utterances") or []
    for u in utterances:
        text = (u.get("text") or "").strip()
        if not text:
            continue
        speaker = u.get("speaker")
        if speaker is None or speaker == "":
            label = "Speaker"
        else:
            label = f"Speaker {speaker}" if len(str(speaker)) <= 2 else str(speaker)
        start_ms = u.get("start") or 0
        end_ms = u.get("end") or start_ms
        # AssemblyAI utterance times are milliseconds
        start_sec = float(start_ms) / 1000.0
        end_sec = float(end_ms) / 1000.0
        conf = u.get("confidence")
        turns.append(
            TranscriptTurn(
                speaker=label,
                text=text,
                start_sec=start_sec,
                end_sec=end_sec,
                confidence=float(conf) if conf is not None else None,
            )
        )
    return turns


def _transcribe_openai_whisper(
    audio_bytes: bytes,
    api_key: str,
    *,
    filename: str,
    mime_type: str,
) -> TranscriptResult:
    """OpenAI Whisper transcription (verbose_json for segment timestamps).

    Uses multipart form via stdlib only (no extra deps). Direct api.openai.com,
    never OpenRouter (OpenRouter does not proxy audio transcription).
    """
    boundary = f"----ScribeBoundary{int(time.time() * 1000)}"
    safe_name = filename or "meeting.wav"
    content_type = mime_type or "application/octet-stream"

    def part(name: str, value: bytes, *, filename: str | None = None, ct: str | None = None) -> bytes:
        disposition = f'form-data; name="{name}"'
        if filename:
            disposition += f'; filename="{filename}"'
        headers = [f"--{boundary}", f"Content-Disposition: {disposition}"]
        if ct:
            headers.append(f"Content-Type: {ct}")
        headers.append("")
        head = "\r\n".join(headers).encode("utf-8") + b"\r\n"
        return head + value + b"\r\n"

    body = b"".join(
        [
            part("model", b"whisper-1"),
            part("response_format", b"verbose_json"),
            part("file", audio_bytes, filename=safe_name, ct=content_type),
            f"--{boundary}--\r\n".encode("utf-8"),
        ]
    )

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
    }
    result = _http_json(
        OPENAI_TRANSCRIPTIONS,
        method="POST",
        headers=headers,
        data=body,
        timeout=120.0,
    )

    text = (result.get("text") or "").strip()
    if not text:
        raise RuntimeError(
            "OpenAI Whisper returned an empty transcript. "
            "Check that the file contains speech."
        )

    turns: list[TranscriptTurn] = []
    for seg in result.get("segments") or []:
        seg_text = (seg.get("text") or "").strip()
        if not seg_text:
            continue
        start = float(seg.get("start") or 0.0)
        end = float(seg.get("end") or start)
        turns.append(
            TranscriptTurn(
                speaker="Speaker",
                text=seg_text,
                start_sec=start,
                end_sec=end,
            )
        )
    if not turns:
        turns = [TranscriptTurn(speaker="Speaker", text=text, start_sec=0.0)]

    duration = result.get("duration")
    return TranscriptResult(
        text=text,
        turns=turns,
        provider="openai-whisper",
        duration_sec=float(duration) if duration is not None else None,
        raw=result,
    )
