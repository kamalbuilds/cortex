"""Unit tests for Scribe transcript adapter + action-item regex.

Does NOT call STT or the network.
"""

from __future__ import annotations

import os
import uuid

os.environ["CORTEX_STORE_PATH"] = f"/tmp/cortex_scribe_{uuid.uuid4().hex}.json"

from agent.scribe_pipeline import (  # noqa: E402
    extract_action_items,
    is_audio_or_video_file,
    turns_to_messages,
)
from agent.stt import TranscriptTurn  # noqa: E402


def test_turns_to_messages_shape():
    turns = [
        TranscriptTurn(
            speaker="Priya",
            text="we're killing the v2 rollout and shipping v1 instead",
            start_sec=14.2,
            end_sec=18.0,
        ),
        TranscriptTurn(
            speaker="Alex",
            text="Priya can own the migration doc by Friday",
            start_sec=22.0,
            end_sec=26.5,
        ),
    ]
    messages = turns_to_messages(turns)
    assert len(messages) == 2
    assert messages[0]["message_ts"] == "00:14"
    assert messages[0]["author_name"] == "[00:14] Priya"
    assert messages[0]["content"].startswith("we're killing")
    assert messages[0]["source"] == "transcript"
    assert messages[0]["channel_name"] == "meeting"
    assert messages[1]["message_ts"] == "00:22"
    assert "migration doc" in messages[1]["content"]


def test_turns_to_messages_skips_empty():
    turns = [
        TranscriptTurn(speaker="A", text="   ", start_sec=0),
        TranscriptTurn(speaker="B", text="real content here that is long enough", start_sec=5),
    ]
    messages = turns_to_messages(turns)
    assert len(messages) == 1
    assert messages[0]["message_ts"] == "00:05"


def test_action_item_regex_can_own_by_friday():
    messages = [
        {
            "author_name": "[00:22] Alex",
            "content": "Priya can own the migration doc by Friday",
            "message_ts": "00:22",
        },
        {
            "author_name": "[00:14] Priya",
            "content": "we're killing the v2 rollout and shipping v1 instead",
            "message_ts": "00:14",
        },
    ]
    items = extract_action_items(messages)
    assert len(items) == 1
    assert "migration doc" in items[0].task
    assert items[0].proposed_owner == "Priya"
    assert "Friday" in items[0].proposed_due


def test_action_item_regex_ill_and_can_you():
    messages = [
        {
            "author_name": "[00:01] Sam",
            "content": "I'll draft the rollback plan this afternoon",
            "message_ts": "00:01",
        },
        {
            "author_name": "[00:05] Sam",
            "content": "can you review the migration doc before standup",
            "message_ts": "00:05",
        },
        {
            "author_name": "[00:09] Sam",
            "content": "the weather is nice today and nothing else",
            "message_ts": "00:09",
        },
    ]
    items = extract_action_items(messages)
    texts = [i.task for i in items]
    assert any("rollback" in t for t in texts)
    assert any("review the migration" in t for t in texts)
    assert not any("weather" in t for t in texts)


def test_is_audio_or_video_file():
    assert is_audio_or_video_file({"mimetype": "audio/wav", "name": "x.wav"})
    assert is_audio_or_video_file({"mimetype": "video/mp4", "name": "meet.mp4"})
    assert is_audio_or_video_file({"mimetype": "", "name": "clip.m4a"})
    assert is_audio_or_video_file({"filetype": "mp3", "name": "a"})
    assert not is_audio_or_video_file({"mimetype": "image/png", "name": "x.png"})
    assert not is_audio_or_video_file({"mimetype": "text/plain", "name": "notes.txt"})


def test_stt_requires_key_without_fabricating(monkeypatch):
    monkeypatch.delenv("ASSEMBLYAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    from agent.stt import transcribe_audio

    try:
        transcribe_audio(b"fake-bytes")
        assert False, "expected RuntimeError"
    except RuntimeError as e:
        msg = str(e)
        assert "ASSEMBLYAI_API_KEY" in msg or "OPENAI_API_KEY" in msg
        assert "invent" in msg.lower() or "fabricat" in msg.lower() or "not" in msg.lower()
