# Scribe: A Voice Meetings Agent for Slack

## 1. One-line pitch and tracks

Scribe turns a spoken Slack meeting into the same durable, cited, human-approved memory that Cortex builds from text: it transcribes the meeting for real, extracts decisions and action items grounded in exact quotes, and writes them to a Decision Canvas and assignable Block Kit tasks, only after a human confirms.

Target tracks: Most Innovative (primary) and Best Technological Implementation.

Submitted separately from Cortex (Ledger). Same workspace, same underlying evidence-gate and human-approval philosophy, different input surface and different technical primitive: speech, not text search.

## 2. Problem

Meetings are where decisions actually get made and where they most reliably evaporate. A team talks for 30 minutes, agrees to kill a feature, assigns three follow-ups with a Friday deadline, and by Monday nobody can point to where that was said. The three concrete failure modes:

- **Decisions made verbally never enter written memory.** Someone has to remember to type up notes, and most don't, or they type up a version that already drifted from what was actually said.
- **Notes are inconsistent and unowned.** Whoever is fastest at typing writes the "official" recap, with their framing, their omissions, no citation back to the moment it was said.
- **Follow-through evaporates.** Action items assigned out loud ("can you own the migration by Friday") have no owner field, no due date field, and no reminder, so they live only in someone's memory until they don't.

Who feels it: engineering managers running standups and planning meetings, PMs running roadmap reviews, and any remote-first or hybrid team where a meeting is the primary place work gets decided but Slack is the primary place work gets tracked. The pain compounds specifically for teams that already trust Slack as their system of record for everything else (the same audience Cortex targets) but have a blind spot for anything that happened out loud.

## 3. The winning loop

- **Exact user:** an engineering manager or PM who just ran or is running a Slack huddle / standup / planning call and wants the outcomes captured without stopping to type.
- **10-second action:** drop a meeting audio file (or `/scribe start` in a huddle) in a channel; Scribe reacts within seconds with "transcribing."
- **Return trigger:** Scribe DMs or posts in-channel "3 decisions, 4 action items ready to review" with Confirm buttons, pulling the user back in minutes, not at meeting's end.
- **Share/invite trigger:** the posted Decision Canvas and assigned action items are visible to the whole channel, so teammates who missed the meeting see it, and other channels start dropping their own recordings in to get the same treatment.
- **The one technical primitive used deeply:** speech to structured, verifiable meeting memory, i.e. turning an unstructured audio stream into decision/action-item records where every claim is backed by a timestamped, quoted line from the transcript, exactly the way Cortex refuses to answer without a Slack permalink. This is the primitive judges have not seen from a generic "meeting notes" bot, because most of those either hallucinate summaries or skip the quote-level citation entirely.
- **Kill list, explicitly out of scope for the hackathon build:**
  - Real-time streaming transcription mid-huddle (no public Slack API exposes raw huddle audio to third-party bots today; see Section 5 and Section 7 for the honest workaround).
  - Multi-speaker diarization beyond "best effort labels from the STT provider." No custom voice-print speaker ID.
  - Calendar integration / auto-join of external meeting links (Zoom, Meet). Manual file drop or Slack file share only.
  - Live translation or multi-language transcription (English-only for the MVP).
  - Editing the transcript itself inside Slack. Corrections happen by re-running extraction or editing the Canvas after write, same as Cortex.

## 4. Core features (MVP-first)

1. **Audio intake.** A user shares an audio/video file in a Slack channel (`file_shared` event) or runs a slash command with an attached recording. MVP treats every meeting as an uploaded file, because that is the only reliable, general-purpose way to get real audio bytes into a bot today (see Section 5).
2. **Transcription (real STT, not mocked).** The file is downloaded via `files.info` + the private download URL and sent to a real speech-to-text provider. Concrete options evaluated for this build:
   - **AssemblyAI** (Universal-2 model): strong free tier, native diarization, easy REST API, good for a hackathon build with no GPU infra.
   - **Deepgram** (Nova-3): fastest turnaround, also does diarization and word-level timestamps, real-time streaming supported for future live-huddle work.
   - **OpenAI Whisper API** (`whisper-1` / `gpt-4o-transcribe`): simplest single-call integration, weaker diarization, no word-level timestamps by default.
   - MVP choice: **AssemblyAI**, because word-level timestamps plus diarization labels are what make the citation-with-quote requirement (Section 3's core primitive) actually verifiable, and its transcript object maps directly onto the evidence-bullet shape Cortex already renders (`author`, `content`, `timestamp/permalink`). This is a direct provider integration, not routed through OpenRouter, because OpenRouter does not proxy audio transcription endpoints; this is the CLAUDE.md-sanctioned exception for a provider-specific capability with no OpenRouter equivalent.
3. **Grounded decision + action-item extraction, reusing Cortex's synthesizers.** The transcript (chunked into speaker turns) is fed through the same evidence-gate shape Cortex uses for Slack messages: each transcript turn becomes a "message" dict (`content`, `author_name`, `message_ts` mapped to a transcript offset), then run through `filter_evidence`, `_evidence_tier`, and `synthesize_decision_answer` / a new `synthesize_action_items`-style pass, so a decision is only surfaced if strong decision language (`_DECISION_STRONG_RE`) actually appears in a real transcript line, and a fabricated decision with no matching quote is refused exactly like an empty-evidence Slack question is refused today.
4. **Decision Canvas write, reusing the approval path.** Extracted decisions render through the existing `DECISION_TEMPLATE` (`agent/tools/decision_canvas.py`) with `Evidence (citations)` populated by transcript quotes instead of Slack permalinks (format: `"[04:12] Priya: we're killing the v2 rollout, ship v1 instead"`), staged via `decision_store`, and written to a real Canvas via the exact `handle_write_decision_canvas` code path in `listeners/actions/decision_actions.py`, unmodified.
5. **Assignable action items via Block Kit.** Each extracted action item (task, quoted trigger line, proposed owner, proposed due date) renders as its own `actions` block with an owner-select `users_select` element and a due-date `datepicker`, plus Confirm / Edit / Discard buttons, so a PM can correct a misheard name or date before it commits, not after.
6. **Human confirm before any brain commit.** No decision or action item reaches `brain_store` as anything other than `status="proposed"` until a human clicks Confirm, mirroring `handle_approve_brain_node` in `listeners/actions/brain_actions.py` exactly. This is a hard requirement, not a nice-to-have: it is the same trust mechanic that makes Cortex's evidence gate credible, and it directly defends against STT misheard-word errors quietly becoming "company memory."
7. **Searchable afterward via the Cortex brain.** Once confirmed, meeting decisions and action items live in the same `brain_store` table Cortex reads from, so `_matching_approved_nodes` and `_approved_brain_citation` already surface them when someone later asks Cortex "why did we decide X" or "what did we commit to this week," with zero new code on the retrieval side. This is the concrete cross-product proof: Scribe writes, Cortex reads.

## 5. Slack-native surface

| Slack surface | Scribe's use | API reality check |
|---|---|---|
| Huddles | Ideal input: "Scribe joins the huddle" | **Not available today.** Slack's Bolt/Web API does not expose a way for a third-party app to receive or record raw huddle audio. Huddles support a limited "Huddle apps" surface for showing an iframe/canvas *inside* an active huddle, not audio capture. Treat "joins a huddle" as the long-term vision; the MVP substitutes an uploaded recording of the huddle (screen+audio capture done by the host, or Slack's own huddle recording feature where available on the plan, exported and re-uploaded as a file). This is the single biggest scope-honesty call in this PRD. |
| Files (`files:read`, `files:write`) | Real surface for MVP: user drops an `.mp3`/`.m4a`/`.mp4` meeting recording as a Slack file share; Scribe downloads via `files.info` | Fully supported, stable, and already the closest analog to how Cortex ingests text (via message history) rather than a live stream. |
| Slash command / App Home button | `/scribe` command or an App Home "Upload a meeting" button opens a file-upload flow and confirms intake | Standard Bolt command + `files.info`/`files.getUploadURLExternal` upload flow. |
| Canvas (`canvases:read`, `canvases:write`) | Decision Canvas write, identical code path to Cortex | Fully supported; reused verbatim from `listeners/actions/decision_actions.py`. |
| Block Kit interactivity | Assignable action-item buttons: `users_select` for owner, `datepicker` for due date, Confirm/Edit/Discard actions | Fully supported; new `listeners/actions/scribe_actions.py` module, same `Ack`/`BoltContext`/`_replace_actions` pattern as `decision_actions.py` and `brain_actions.py`. |
| App Home | "Recent meetings" list (title, duration, decisions count, action-items count, transcript link) + "My open action items" filtered by assignee | Extends the existing App Home builder pattern already used for Cortex's brain status view. |
| `chat.postMessage` / threads | Transcription progress ("Transcribing... 60%"), extraction results, confirmation receipts | Same posting pattern Cortex already uses for staged decisions. |
| Files (transcript artifact) | The full transcript is uploaded back as a Slack file (`files.upload`) attached to the meeting's thread, so the raw evidence is always inspectable, mirroring Cortex's "cite the permalink, never just assert" policy | Fully supported. |

## 6. Architecture

Components:
- **Intake listener** (`listeners/events/file_shared.py`, new): detects an audio/video file share in a monitored channel or a `/scribe` upload, downloads bytes via the file's private URL with the bot token.
- **STT client** (`agent/stt.py`, new): wraps the AssemblyAI REST API (submit job, poll or webhook, fetch transcript with word timestamps + speaker labels). Isolated behind a small interface so Deepgram/Whisper can be swapped without touching the pipeline.
- **Transcript adapter** (`agent/scribe_pipeline.py`, new): converts the STT provider's transcript JSON into the exact `dict[str, Any]` message shape Cortex's pipeline already consumes (`content`, `author_name`, `message_ts`), where `message_ts` encodes a transcript offset instead of a Slack timestamp, and `permalink` is replaced with a `[mm:ss]`-style transcript citation string.
- **Reused evidence gate + synthesizers** (`agent/pipeline.py`, unmodified): `filter_evidence`, `_evidence_tier`, `_DECISION_STRONG_RE`, `_ACTION_STRONG_RE`, `synthesize_decision_answer`, and the `_brain_blocks` / `_decision_blocks` renderers run against the adapted transcript messages exactly as they run against Slack search results today.
- **Action-item Block Kit renderer** (`agent/scribe_pipeline.py`): new function that renders each extracted action item as its own confirmable block with owner/due-date pickers, calling into the same `brain_store.put(..., status="proposed")` convention.
- **Approval listeners** (`listeners/actions/decision_actions.py` reused as-is; `listeners/actions/scribe_actions.py` new for per-action-item confirm/edit/discard): write to Canvas and `brain_store` using the existing `_create_canvas` / `to_canvas_markdown` helpers, unmodified.
- **Company brain** (`agent/brain_store.py`, unmodified): the single store Cortex and Scribe both read/write; a meeting's approved decision or action item is a `BrainNode` indistinguishable in storage from one Cortex proposed from Slack text.

```
                    ┌─────────────────────────┐
                    │   Slack file_shared /    │
                    │   /scribe upload event   │
                    └────────────┬─────────────┘
                                 │  audio bytes (files.info)
                                 ▼
                    ┌─────────────────────────┐
                    │   agent/stt.py           │
                    │   AssemblyAI transcribe  │  ← REAL STT call, no mocks
                    │   (diarized, timestamped)│
                    └────────────┬─────────────┘
                                 │  transcript JSON
                                 ▼
                    ┌─────────────────────────┐
                    │ agent/scribe_pipeline.py │
                    │ adapt turns -> message   │
                    │ dicts (Cortex shape)     │
                    └────────────┬─────────────┘
                                 │  list[dict] messages
                                 ▼
        ┌────────────────────────────────────────────────┐
        │            agent/pipeline.py  (REUSED)          │
        │  filter_evidence -> _evidence_tier ->           │
        │  synthesize_decision_answer / action extraction │
        │  (evidence gate: no quote, no decision)         │
        └───────────────┬──────────────────┬──────────────┘
                         │ decision(s)      │ action item(s)
                         ▼                  ▼
        ┌──────────────────────┐  ┌───────────────────────────┐
        │ decision_store +     │  │ brain_store.put(           │
        │ brain_store.put(     │  │   status="proposed")       │
        │   status="proposed") │  │ + Block Kit owner/due-date  │
        └──────────┬───────────┘  └──────────────┬─────────────┘
                   │ Confirm click                │ Confirm click
                   ▼                               ▼
        ┌──────────────────────┐  ┌───────────────────────────┐
        │ decision_actions.py  │  │ scribe_actions.py (new)    │
        │ (REUSED, unmodified) │  │ owner/due-date commit ->    │
        │ -> Canvas write ->   │  │ brain_store.approve()       │
        │    brain approve     │  │                              │
        └──────────┬───────────┘  └──────────────┬─────────────┘
                   │                               │
                   └───────────────┬───────────────┘
                                   ▼
                    ┌─────────────────────────┐
                    │      brain_store          │
                    │  (shared with Cortex)     │
                    └────────────┬─────────────┘
                                 │
                                 ▼
                    ┌─────────────────────────┐
                    │  Cortex query path:       │
                    │ _matching_approved_nodes  │
                    │  "why did we decide X?"   │
                    │  now answers from the      │
                    │  meeting, cited.           │
                    └─────────────────────────┘
```

## 7. MVP scope and day-by-day plan

**MVP scope, in priority order:**
1. Audio file intake + real transcription (AssemblyAI) end to end, no extraction yet, transcript posted as a readable Slack file.
2. Decision extraction reusing `filter_evidence`/`synthesize_decision_answer`, staged with Confirm, Canvas write reusing `decision_actions.py` unmodified.
3. Action-item extraction with owner/due-date Block Kit pickers, Confirm, `brain_store` commit.
4. App Home "recent meetings" + "my open action items" view.
5. Cross-product proof: ask Cortex a question whose only evidence is a Scribe-confirmed meeting decision, show the citation.

**Day-by-day (5-day build, matching the existing repo's pace):**
- **Day 1:** STT provider wired (`agent/stt.py`), file intake listener, manual test: upload a real short recording, get back a real diarized transcript with timestamps. No extraction yet. This is the highest-risk day; de-risk first.
- **Day 2:** Transcript adapter (`agent/scribe_pipeline.py`) mapping transcript turns into Cortex's message-dict shape; run the existing `filter_evidence` + `synthesize_decision_answer` against a real transcript and verify a real decision surfaces with a real quote, or verify the evidence gate correctly refuses when the recording has no decision language.
- **Day 3:** Decision Canvas write path (reuse `decision_actions.py` as-is, confirm no changes needed beyond the adapter feeding it the right shape); action-item extraction + Block Kit owner/due-date renderer; `scribe_actions.py` confirm handler.
- **Day 4:** App Home views (recent meetings, open action items); polish the progress-update messages ("transcribing... extracting... ready for review"); write tests mirroring `tests/test_pipeline.py` and `tests/test_evidence_gate.py` but against transcript-shaped input.
- **Day 5:** Demo hardening (Section below), README/SUBMISSION docs, live click-through verification per the repo's frontend/production verification protocol, record the demo.

**Reliability plan for the demo (the critical honesty section):**

Live huddle audio is demo-fragile for reasons entirely outside this project's control: Slack Wi-Fi in a venue, a huddle's actual mic quality, no public API to capture huddle audio at all (Section 5), and STT provider latency under network stress. A judge is watching a 90-second window; a single dropped huddle connection kills the whole demo. The plan is not to fake the transcript, it is to remove the least reliable step, live network audio, from the critical path, while keeping every downstream step 100% real:

- The demo uses a **short (60-90 second), pre-recorded audio file of a real spoken meeting**, recorded ahead of time by the team saying actual sentences that contain a real decision and two real action items ("we're cutting the v2 rollout, shipping v1 instead," "Priya, can you own the migration doc by Friday," "still open: do we need a rollback plan"). This file is checked into the repo (or a deterministic fixture path) so the exact same input is used every rehearsal and the live demo.
- **What is pre-captured:** the audio recording itself (so the demo is not at the mercy of live huddle audio quality or Slack's Wi-Fi in a live venue).
- **What is fully live and real at demo time:** the file upload to Slack, the STT API call to AssemblyAI (a real network call, real transcript, real timestamps, real diarization returned live in the moment), the evidence-gate extraction (real regex/keyword matching against the real transcript text, not hardcoded), the Canvas write (a real `conversations.canvases.create` call), the Block Kit action-item buttons (real interactivity), and the brain commit (a real `brain_store.put`/`approve` call) that Cortex then really queries.
- This is honest because nothing about the *extraction, verification, or writing* is faked, only the *moment of speaking* is pre-recorded rather than performed live on stage, which is the same demo-reliability tactic professional product demos use for anything depending on real-time audio/video conditions. No transcript is hand-written; no decision text is hardcoded; if the extraction pipeline breaks, the demo breaks visibly and honestly rather than falling back to a canned response.
- A live huddle walkthrough (join a real huddle, speak, upload the resulting recording afterward) is rehearsed as a stretch/backup path but is not the primary demo path, precisely because it adds a second live-audio dependency (huddle audio quality) on top of the STT dependency already being demoed live.

## 8. 90-second demo script

1. **(0:00-0:10)** In a Slack channel, share the pre-recorded meeting audio file with a short caption: "Scribe, transcribe this." Scribe reacts immediately: "Transcribing (AssemblyAI)..."
2. **(0:10-0:30)** Scribe posts the real transcript (uploaded as a Slack file, first lines pasted inline) with speaker labels and timestamps, live, pulled from the actual API response. Judge can see this is not a canned string, timestamps are non-round numbers.
3. **(0:30-0:55)** Scribe posts a staged decision: `Decision: Kill v2 rollout, ship v1` with the exact quoted transcript line as evidence (`[00:14] Priya: "we're cutting the v2 rollout, shipping v1 instead"`) and two action items with owner-select and due-date pickers pre-filled from the transcript's inferred names/dates, each with its own Confirm/Edit/Discard.
4. **(0:55-1:15)** Presenter clicks **Confirm** on the decision (Write Decision Canvas) and on both action items. A real Canvas opens in Slack with the Decision Record; the two action items show as owned, dated tasks; App Home's "recent meetings" now lists this meeting with counts.
5. **(1:15-1:30)** Presenter switches to the Cortex app and asks, "Why did we decide to ship v1 instead of v2?" Cortex answers by citing the approved brain node this exact meeting just wrote, `*[approved]* Kill v2 rollout, ship v1`, with the transcript-quote-derived summary, proving the two products share one company brain, one written by voice, one queried by text.

## 9. Differentiation

**vs Cortex:** Cortex is a retrieval and synthesis engine over knowledge that already exists as Slack text, it reconstructs decisions from messages and files that were already written down. Scribe is a capture engine for knowledge that has never existed in writing at all, it is the only place in this two-product story where genuinely new information enters the system. Cortex answers "what did we already say"; Scribe answers "what did we just say out loud that nobody wrote down." They share a brain and an evidence-gate philosophy, they do not share an input surface, a technical primitive, or a job.

**vs a generic meeting-notes tool (Otter, Fireflies, Gong, plain Slack huddle transcripts):** most meeting-notes tools produce a wall of prose summary that is either not verifiable against the source audio at all, or verifiable only by scrubbing through a full recording. Scribe's decisions and action items are quote-cited to an exact transcript timestamp the same way Cortex cites a Slack permalink, nothing is asserted without a traceable source line, nothing commits to durable memory without an explicit human click, and the output lands natively in Slack surfaces (Canvas, Block Kit, App Home, the same brain store) rather than a separate app the team has to remember to open. The evidence gate is the differentiator: a generic notes tool will happily summarize a meeting that had no real decision in it; Scribe, like Cortex, would refuse and say so.

## 10. Risks and mitigations

1. **Live audio is demo-fragile (the largest risk).** Mitigation: Section 7's reliability plan, pre-recorded input file with fully live transcription/extraction/write, rehearsed backup live-huddle path, and an explicit fallback message ("transcription failed, retry or upload again") instead of ever fabricating a transcript on error.
2. **No public Slack API for raw huddle audio capture.** Mitigation: honest MVP scope is upload-based (Section 5's kill list and API-reality table); positioned as the natural v2 once/if Slack exposes a huddle-audio or huddle-recording API, not claimed as already working.
3. **STT accuracy on domain jargon, accents, cross-talk.** Mitigation: surface STT confidence per word/segment where the provider exposes it, treat "insufficient evidence" the exact way Cortex's `_evidence_tier` already does when strong decision/action language does not clearly appear in a segment, and always show the exact quote next to the extracted claim so a human can catch a misheard word before confirming, never silently upgrading a garbled segment into an authoritative decision.
4. **Speaker attribution errors (diarization mislabels who said what).** Mitigation: action-item owner field is a human-editable `users_select` populated with a best-guess from the diarized name, not auto-committed; the Confirm step exists specifically to let a human correct "Speaker 2" to the right person before it becomes an assigned, dated task.
5. **Latency (STT round-trip plus extraction taking too long for a live demo or a real user's patience).** Mitigation: chunked/async processing with progress messages ("Transcribing... Extracting..."), sized meeting length in the demo (60-90 seconds of audio, not a 45-minute meeting) to keep provider round-trip well under the 90-second demo window, and for production-length meetings a background job with a completion notification rather than a blocking request.
6. **Over-claiming what got captured.** Mitigation: same evidence-gate discipline as Cortex, if no substantive decision or action-item language is found in a segment, Scribe says so explicitly rather than inventing a decision to fill the summary, and the transcript file is always attached so a human can verify nothing was dropped.
