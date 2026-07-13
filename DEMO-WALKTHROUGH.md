# Cortex live walkthrough (verified)

Every step below was executed against a live Slack Enterprise Grid workspace
(`getledger`, team `T0BGHG31V7U`, enterprise `E0BGE794DFX`) with the app running
in Socket Mode. Evidence is backend ground truth (Slack API responses and the
running app log), not screenshots.

## Environment at run time
- Startup health: all PASS (bot token + `auth.test`, RTS user+bot scopes, Canvas scopes, model key).
- Socket Mode connected (`hello` frame received).
- Store reset to clean state before the run via `python scripts/clear_brain.py --yes`.
- Workspace seeded via `python scripts/seed_demo.py` (Gizmo decision thread, onboarding SOP thread, risk register, commitments, action items, change digest, each with real permalinks).

## The 5-step judge script

### 1. Cited answer from live search
Ask: `why did we kill project Gizmo?`
- Reply header: `Source: RTS live · Confidence: high`.
- Evidence bullets carry real, clickable permalinks (`.../archives/C0BGHG4CG58/p1783690663...`).
- Confidence is grounded in retrieved evidence, not the question ("decision/kill language present in retrieved channel evidence").
- Action buttons rendered: `write_decision_canvas`, `post_decision_summary`, `discard_decision`.

### 2. Refuse to fabricate (the differentiator)
Ask about a project that does not exist.
- Reply: `Source: channel-history fallback · Confidence: insufficient`.
- Body: "I couldn't find matching Slack evidence for this question, so I'm not going to invent a decision, owners, or a date."
- No fabricated owners/date/dissent, no staged brain node, no buttons.

### 3. Approve to a real Slack Canvas
Click **Write Decision Canvas** on the step 1 answer.
- Live `block_actions` dispatched: `action_id=write_decision_canvas`, value `idYLJyeV2TE`.
- `conversations.canvases.create` returned `ok:true`, **canvas id `F0BH19L5FRQ`**.
- Confirmation posted: "Decision Canvas written + company brain updated".
- Zero user-facing error. The earlier "click shows an error" bug is fixed: the handler now isolates the critical canvas+brain write from cosmetic steps, so a failed button-disable can no longer report a successful write as a failure.

### 4. App Home reflects the compounding brain
- `brain_store` stats after approve: `approved: 1` (`decision` "Kill Project Gizmo", canvas `F0BH19L5FRQ`).
- App Home view renders the Approved count and lists the node.

### 5. Repeat question cites approved memory
Ask the step 1 question again.
- Reply header: `Source: approved brain · Confidence: high — backed by approved company-brain memory`.
- Leads with `From company brain (approved)` citing `Kill Project Gizmo (canvas F0BH19L5FRQ)`.
- Answers even with zero new live search hits, because approved institutional memory now satisfies the question. This is the compounding-memory proof.

## Reproduce it yourself
```bash
python scripts/clear_brain.py --yes
python scripts/seed_demo.py
python app.py            # Socket Mode; needs SLACK_BOT_TOKEN + SLACK_APP_TOKEN
```
Then run the five prompts from `scripts/seed_demo.py` output in the Cortex app or a channel.
