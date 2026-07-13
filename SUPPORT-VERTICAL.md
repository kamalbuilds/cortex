# Cortex for Support

A thin vertical on top of the existing Cortex deterministic pipeline. It answers
support-desk questions like "draft a reply from how we resolved this before" by
searching prior resolved threads, citing the real resolution with a permalink,
and drafting a customer-ready reply that a human reviews and edits before it is
ever sent.

## Demo prompt

Seed the workspace first:

```
python scripts/seed_demo.py
```

This posts a resolved support thread (`Support resolution thread` in
`NAMED_SCRIPTS`): a customer report of exports timing out, the diagnosis, the
resolution steps actually taken, and a follow-up confirming it worked.

Then ask Cortex:

```
@Cortex Draft a reply for a customer whose export is timing out, based on how we resolved this before
```

Other phrasings that route to the same vertical: "how did we resolve the
export timeout issue?", "reply to this customer about their export", "what
did we tell the customer about exports?", "resolution for export timeouts".

## What it does

1. Classifies the question with `is_support_reply_query` in `agent/pipeline.py`.
2. Searches for evidence with the same `rts_search` / `history_fallback` path
   every other Cortex workflow uses, then narrows it with `filter_evidence`
   using support-specific tokens (`ticket`, `resolved`, `resolution`, `root
   cause`, `workaround`, `escalat`, ...).
3. Runs the evidence through the same P0 evidence gate as the rest of the
   pipeline: `_is_substantive`, `_evidence_tier`, `_source_mode`. If there is
   no substantive matching evidence, it takes the honesty path, the same one
   the risk register, commitment tracker, action items, and change digest
   workflows use: no invented resolution, no drafted reply, no brain node
   staged, and guidance on how to widen access instead.
4. When evidence exists, it produces two clearly separated things in one
   reply:
   - *Based on how we resolved this before*: a short cited section pointing
     at the real prior resolution message, with its real Slack permalink.
   - *Draft reply (review and edit before sending)*: a customer-facing reply
     drafted from that resolution, in a labeled block, meant to be copied and
     edited by a human. Cortex never sends this itself.
5. Stages the resolution as a `sop`-type node in the company brain via
   `brain_store.put` and reuses `_brain_blocks` so the message carries the
   same *Approve to Canvas* / *Reject* buttons every other Cortex workflow
   uses. Approving it writes the resolution to a Canvas and marks the node
   approved, exactly like approving a decision or SOP today. No new action
   handler was needed.

## Reuse story

Nothing new was built at the architecture level. The vertical is implemented
as one classifier (`is_support_reply_query`) and one synthesizer
(`synthesize_support_reply`) wired into the same `run_deterministic_pipeline`
dispatch table that already routes risk register, commitment tracker, action
item, and change digest questions.

Primitives reused as-is:

- `rts_search` / `history_fallback` for retrieval
- `filter_evidence` for noise removal, with a support-specific token list
- `_is_substantive`, `_evidence_tier`, `_source_mode` for the evidence gate
- `_evidence_bullets` for cited, permalinked evidence rendering
- `_brain_blocks` for the human-in-the-loop Approve/Reject UI
- `brain_store.put` / `brain_store.approve` for staging and promoting memory
- `listeners/actions/brain_actions.py` for the Canvas write on approval,
  completely unchanged

## How it differs from base Cortex

Base Cortex answers "why did we decide X" or "how do we do X" with a
decision record or an SOP. Cortex for Support answers a narrower,
support-desk-shaped question: "what do I tell this customer right now,
based on precedent." The differences are in framing and output shape, not
architecture:

- **Support-desk framing.** The trigger phrasing targets ticket/customer
  language, not decision or process language, and is deliberately scoped so
  it never shadows the decision, SOP, or risk classifiers.
- **A drafted reply, not just a record.** Every other workflow produces an
  internal artifact (a decision record, an SOP, a risk table). This one also
  produces an external-facing draft meant to leave the building, which is why
  it is rendered in its own labeled block and paired with an explicit "a
  human sends this, not Cortex" statement.
- **Resolution memory that compounds.** Approving a support reply into the
  company brain means the next similar ticket has a citable precedent
  immediately, the same compounding-memory effect the decision and SOP
  workflows already rely on, applied to support resolutions instead of
  product decisions.
