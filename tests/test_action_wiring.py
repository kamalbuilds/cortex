import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _read(path: str) -> str:
    return (ROOT / path).read_text()


def test_emitted_action_ids_match_registered_handlers():
    registrations = set(
        re.findall(r'app\.action\("([^"]+)"\)', _read("listeners/actions/__init__.py"))
    )

    emitted: set[str] = set()
    for rel in [
        "listeners/views/feedback_builder.py",
        "listeners/views/app_home_builder.py",
        "agent/tools/decision_canvas.py",
        "agent/tools/brain.py",
        "agent/pipeline.py",
    ]:
        text = _read(rel)
        for quoted, keyword in re.findall(
            r'"action_id":\s*"([^"]+)"|action_id="([^"]+)"',
            text,
        ):
            emitted.add(quoted or keyword)

    assert emitted == registrations


def test_registered_events_include_reaction_capture():
    text = _read("listeners/events/__init__.py")
    registrations = set(re.findall(r'app\.event\("([^"]+)"\)', text))

    assert "reaction_added" in registrations
    assert "handle_reaction_added" in text


def test_manifest_declares_reaction_capture_event():
    import json

    manifest = json.loads(_read("manifest.json"))
    events = set(manifest["settings"]["event_subscriptions"]["bot_events"])

    assert "reaction_added" in events
    assert "reactions:read" in manifest["oauth_config"]["scopes"]["bot"]
