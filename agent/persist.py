"""Disk persistence so decision/brain drafts survive Slack process reloads."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()

# Prefer project-local data; fall back to /tmp for sandbox edge cases.
_DEFAULT = Path(__file__).resolve().parent.parent / ".data" / "cortex_store.json"
STORE_PATH = Path(os.environ.get("CORTEX_STORE_PATH", str(_DEFAULT)))


def load_store() -> dict[str, Any]:
    with _LOCK:
        if not STORE_PATH.exists():
            return {"decisions": {}, "brain": {}}
        try:
            return json.loads(STORE_PATH.read_text())
        except Exception:
            return {"decisions": {}, "brain": {}}


def save_store(data: dict[str, Any]) -> None:
    with _LOCK:
        STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = STORE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2))
        tmp.replace(STORE_PATH)


def update_section(section: str, mutator) -> None:
    """Load, mutate section dict in place via mutator(section_dict), save."""
    data = load_store()
    section_data = data.setdefault(section, {})
    mutator(section_data)
    data[section] = section_data
    save_store(data)
