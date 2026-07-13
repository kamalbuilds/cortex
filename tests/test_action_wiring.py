import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _read(path: str) -> str:
    return (ROOT / path).read_text()


def _core_action_registrations(init_text: str) -> set[str]:
    """Action ids registered outside try/except optional product blocks."""
    ids: set[str] = set()
    in_try = False
    for line in init_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("try:"):
            in_try = True
            continue
        if stripped.startswith("except ") or stripped == "except:":
            in_try = False
            continue
        if in_try:
            continue
        m = re.search(r'app\.action\("([^"]+)"\)', stripped)
        if m:
            ids.add(m.group(1))
    return ids


def test_emitted_action_ids_match_registered_handlers():
    registrations = _core_action_registrations(_read("listeners/actions/__init__.py"))

    emitted: set[str] = set()
    for rel in [
        "listeners/views/feedback_builder.py",
        "listeners/views/app_home_builder.py",
        "agent/tools/decision_canvas.py",
        "agent/tools/brain.py",
        "agent/pipeline.py",
        "agent/incident_pipeline.py",
    ]:
        path = ROOT / rel
        if not path.exists():
            continue
        text = path.read_text()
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


def test_registered_events_include_file_shared():
    text = _read("listeners/events/__init__.py")
    registrations = set(re.findall(r'app\.event\("([^"]+)"\)', text))
    # Optional Scribe event; only assert when the handler is wired.
    if "handle_file_shared" in text:
        assert "file_shared" in registrations


def test_manifest_declares_reaction_capture_event():
    import json

    manifest = json.loads(_read("manifest.json"))
    events = set(manifest["settings"]["event_subscriptions"]["bot_events"])

    assert "reaction_added" in events
    assert "reactions:read" in manifest["oauth_config"]["scopes"]["bot"]


def test_manifest_declares_warroom_scopes_and_command():
    import json

    manifest = json.loads(_read("manifest.json"))
    bot = set(manifest["oauth_config"]["scopes"]["bot"])
    commands = {
        c["command"] for c in manifest["features"].get("slash_commands") or []
    }

    assert "channels:manage" in bot
    assert "commands" in bot
    assert "/incident" in commands
