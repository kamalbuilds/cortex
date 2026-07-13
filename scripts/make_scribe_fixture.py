#!/usr/bin/env python3
"""Generate assets/scribe/fixture.wav for the Scribe demo.

Uses macOS ``say`` plus ``sox`` or ``ffmpeg`` when available. Speaks the
canonical meeting lines from the Scribe reliability plan.

If audio tools are missing, prints setup instructions. Does not invent a
transcript for the app — only prepares a real audio file for STT.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = (
    "we're killing the v2 rollout and shipping v1 instead. "
    "Priya can own the migration doc by Friday. "
    "We still need a rollback plan."
)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "scribe" / "fixture.wav"


def _have(cmd: str) -> bool:
    return shutil.which(cmd) is not None


def _run(cmd: list[str]) -> None:
    print("+", " ".join(cmd))
    subprocess.run(cmd, check=True)


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)

    if sys.platform != "darwin" or not _have("say"):
        print(
            "Cannot auto-generate fixture audio on this machine.\n"
            "Need macOS `say` (and sox or ffmpeg) to synthesize speech.\n\n"
            "Manual path:\n"
            f"  1. Record these lines: {SCRIPT!r}\n"
            f"  2. Save as {OUT}\n"
            "  3. Set ASSEMBLYAI_API_KEY or OPENAI_API_KEY\n"
            "  4. Share the file in Slack for a live STT demo\n"
        )
        return 1

    with tempfile.TemporaryDirectory(prefix="scribe_fixture_") as tmp:
        tmp_path = Path(tmp)
        aiff = tmp_path / "fixture.aiff"
        _run(["say", "-v", "Samantha", "-o", str(aiff), SCRIPT])

        if _have("sox"):
            _run(["sox", str(aiff), "-r", "16000", "-c", "1", str(OUT)])
        elif _have("ffmpeg"):
            _run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(aiff),
                    "-ar",
                    "16000",
                    "-ac",
                    "1",
                    str(OUT),
                ]
            )
        else:
            # `say` can write CAF/AIFF; copy AIFF next to target with note
            fallback = OUT.with_suffix(".aiff")
            fallback.write_bytes(aiff.read_bytes())
            print(
                f"Wrote {fallback} (AIFF). Install sox or ffmpeg to convert to WAV:\n"
                f"  brew install sox\n"
                f"  sox {fallback} -r 16000 -c 1 {OUT}\n"
            )
            return 0

    size = OUT.stat().st_size
    print(f"Wrote {OUT} ({size} bytes)")
    print("Share this file in Slack with ASSEMBLYAI_API_KEY or OPENAI_API_KEY set.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
