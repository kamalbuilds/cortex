# Cortex demo script

A spoken script for a roughly 2 to 3 minute recorded demo. Read the plain text verbatim. Bracketed lines are stage directions, not spoken. Perform each step in a real Slack workspace with `scripts/seed_demo.py` already run, so the evidence exists before you start recording.

Speaking tone: confident, concrete, no filler words.

---

## 0:00 to 0:15, Hook

[Screen: Slack workspace, a busy channel with normal chatter. Do not scroll dramatically, just have it visible.]

**Say:**
"Every team re-debates decisions it already made, because the answer is buried in Slack scroll. This is Cortex. It answers institutional questions with real citations, and it refuses to invent an answer when the evidence isn't there. Watch."

---

## 0:15 to 0:45, Step 1: cited answer from live search

[Screen: switch to the seeded channel. Click into the message box.]

**Type exactly:**
```
@Cortex Why did we kill project Gizmo?
```

[Wait for the response to post. Point at the header line, then the evidence bullets one at a time.]

**Say while it's loading:**
"Cortex is searching live workspace context right now with Slack's Real-Time Search, permission-scoped to what this token can see."

**Say once the answer appears:**
"Source: RTS live, confidence high. Every bullet here is a real, clickable permalink back to the actual thread, not a summary I'm trusting blindly."

[Click one permalink to prove it opens the real source message. Then return to the channel.]

**Say:**
"Decision, owners, dissent, open questions, all pulled from that thread. And there are action buttons waiting on a human: Write Decision Canvas, post a summary, or discard."

---

## 0:45 to 1:15, Step 2: refuse to fabricate, the differentiator

[Screen: same channel, new message.]

**Type exactly:**
```
@Cortex Why did we kill project Nova?
```

[Nova was never seeded. Wait for the response.]

**Say while it's loading:**
"Now I'll ask about a project that was never discussed in this workspace. A generic chatbot would invent something plausible here."

**Say once the answer appears:**
"This is the differentiator. Source: channel-history fallback, confidence insufficient. Cortex says it flat out: 'I couldn't find matching Slack evidence for this question, so I'm not going to invent a decision, owners, or a date.' No fabricated owner, no fabricated date, no staged brain node, no buttons. Confidence here is computed from the evidence Cortex actually retrieved, never from how I phrased the question. That's what makes the rest of this system trustworthy enough to build durable memory on."

---

## 1:15 to 1:45, Step 3: approve to a real Slack Canvas

[Screen: scroll back up to the Gizmo answer from Step 1.]

**Say:**
"Back to the real answer. A human is still in the loop for every durable write."

[Click the **Write Decision Canvas** button.]

**Say while it processes:**
"That single click calls Slack's real Canvas API, `conversations.canvases.create`, right now."

[Wait for the confirmation post and the Canvas to appear in the channel sidebar. Open the Canvas.]

**Say:**
"There it is, a real Canvas, in this channel, with the full Decision Record. Not a screenshot, not a mockup. And the confirmation says the company brain was updated in the same step."

---

## 1:45 to 2:10, Step 4: App Home reflects the compounding brain

[Screen: open the Cortex App Home tab.]

**Say:**
"This is the company brain workbench. Before that click, Approved was zero."

[Point at the Approved stat.]

**Say:**
"Now it's incremented by one, and the Kill Project Gizmo decision is listed right here, alongside pending approvals, open risks, open commitments, and suggested prompts for every workflow. Nothing here was hand-typed for this demo. It's read live from the same store the buttons just wrote to."

---

## 2:10 to 2:35, Step 5: repeat question cites approved memory

[Screen: back to the channel. New message.]

**Type exactly:**
```
@Cortex Why did we kill project Gizmo?
```

[Wait for the response.]

**Say while it's loading:**
"One more time, the exact same question."

**Say once the answer appears:**
"Source: approved brain, confidence high, backed by approved company-brain memory. It leads with 'From company brain, approved' and cites the Canvas directly. It answered that instantly, with zero new Slack search required, because the brain already knows. This is the compounding-memory proof: every approved decision makes the next answer faster and more certain, and it all stayed inside Slack."

---

## 2:35 to 2:50, Close

[Screen: back to App Home, or a clean shot of the channel.]

**Say:**
"Cortex is Slack-native, not a chatbot bolted onto Slack. It's permission-native, it never bulk-exports your workspace. It refuses to hallucinate when the evidence isn't there. And it compounds, one approved decision at a time, becoming the company brain your team already has, just finally usable."

[End recording.]

---

## Notes for the presenter

- Run `./.venv/bin/python scripts/clear_brain.py --yes` then `./.venv/bin/python scripts/seed_demo.py` before recording so the Approved count starts at zero and the Gizmo thread evidence is fresh.
- Keep Step 2's project name (Nova, or any name not present in `scripts/seed_demo.py`) genuinely unseeded. The refusal only lands if the evidence gate is real.
- If Canvas creation fails for any reason during a live take, Cortex posts a durable fallback record in-thread instead of erroring silently. Narrate that as resilience, not a bug, if it happens.
- Full backend-verified transcript of this exact five-step run against a live Slack Enterprise Grid workspace is in [DEMO-WALKTHROUGH.md](./DEMO-WALKTHROUGH.md).
