# Scribe demo fixture

Scribe's reliability plan uses a **pre-recorded** meeting clip so the demo is not
at the mercy of live huddle audio or venue Wi-Fi. Everything after the file share
is live and real: Slack download, STT API, evidence gate, Canvas, brain commit.

## Spoken script (target lines)

```
We're killing the v2 rollout and shipping v1 instead.
Priya can own the migration doc by Friday.
We still need a rollback plan.
```

These lines contain strong decision language (`killing` / `shipping`) and an
action item with owner + due (`Priya can own` / `by Friday`) so the evidence
gate and action-item regex have real anchors.

## Generate the WAV

From the repo root on macOS:

```bash
python scripts/make_scribe_fixture.py
```

That script uses `say` plus `sox` or `ffmpeg` when available and writes
`assets/scribe/fixture.wav`.

If generation fails (no `say` / sox / ffmpeg):

1. Record the three lines yourself (Voice Memos, QuickTime, or any recorder).
2. Export as `.wav` or `.m4a`.
3. Save as `assets/scribe/fixture.wav` (or share any audio file in Slack).

## Run the live STT path

```bash
export ASSEMBLYAI_API_KEY=...   # preferred
# or
export OPENAI_API_KEY=...       # Whisper via api.openai.com (not OpenRouter)

# start the app, then in Slack:
# 1. /scribe help
# 2. share fixture.wav in a channel with the bot
```

Scribe **never** fabricates a transcript. Without a key or on STT failure you
get a clear error block, not a canned note.
