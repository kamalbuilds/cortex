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
