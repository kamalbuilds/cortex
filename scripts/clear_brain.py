#!/usr/bin/env python3
"""Clear Cortex's local brain and decision store so demo runs start clean.

Usage:
  python scripts/clear_brain.py                 # prints what it will do, asks to confirm
  python scripts/clear_brain.py --yes           # clears local store without prompting
  python scripts/clear_brain.py --file-only --yes   # explicit: local store only (default)
  python scripts/clear_brain.py --slack --yes       # also asked to clean seeded Slack messages

The local store (agent/persist.py) backs both agent/brain_store.py (company
brain nodes) and agent/decision_store.py (pending Decision Records). Both
modules read/write the same JSON file, so resetting it through the same
load_store/save_store API they use is equivalent to clearing every node
without deleting the file itself or guessing at its shape.
"""

from __future__ import annotations

import argparse

from agent.persist import load_store, save_store, store_path


def _counts(data: dict) -> dict[str, int]:
    brain = data.get("brain") or {}
    decisions = data.get("decisions") or {}
    return {"brain_nodes": len(brain), "decision_drafts": len(decisions)}


def clear_local_store() -> dict[str, int]:
    """Reset the disk-backed store to an empty structure via the real persist API.

    Returns the counts of what was cleared (for reporting), not what remains.
    """
    data = load_store()
    counts = _counts(data)
    save_store({"decisions": {}, "brain": {}})
    return counts


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="clear_brain.py",
        description="Clear Cortex demo state (company brain + decision drafts) so every run starts clean.",
    )
    parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Skip the confirmation prompt and clear immediately.",
    )
    parser.add_argument(
        "--file-only",
        action="store_true",
        help="Only reset the local brain/decision store; never touch Slack. "
        "This is the default behavior even without the flag; pass it to be explicit "
        "and to override --slack.",
    )
    parser.add_argument(
        "--slack",
        action="store_true",
        help="Also attempt to clean up seeded demo messages in Slack. "
        "Not implemented: message deletion requires per-message chat.delete calls "
        "against known permalinks/timestamps, which this script does not track. "
        "Passing this flag will print that honestly instead of pretending to delete anything.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    path = store_path()
    want_slack = args.slack and not args.file_only

    print(f"Cortex store: {path}")
    print("Plan: reset company brain nodes and pending decision drafts to empty.")
    if args.slack and args.file_only:
        print("--file-only overrides --slack: Slack messages will not be touched.")
    elif want_slack:
        print(
            "--slack was passed, but deleting seeded Slack messages is not "
            "implemented in this script. No Slack messages will be touched here. "
            "To remove them yourself, call chat.delete for each seeded message's "
            "channel + ts (the seed script prints permalinks you can use for that)."
        )

    if not args.yes:
        try:
            reply = input("Proceed? [y/N] ").strip().lower()
        except EOFError:
            reply = ""
        if reply not in {"y", "yes"}:
            print("Aborted; nothing was changed.")
            return 1

    counts = clear_local_store()
    total = counts["brain_nodes"] + counts["decision_drafts"]
    print(
        f"Cleared {total} node(s) from {path} "
        f"({counts['brain_nodes']} brain node(s), {counts['decision_drafts']} decision draft(s))."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
