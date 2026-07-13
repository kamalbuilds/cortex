# End to end verification

Live run of Cortex against the real Slack developer sandbox using the bot token.
This proves the core claim: permission-scoped Slack context becomes an
evidence-grounded answer, a human can approve it, and it persists as Canvas plus
company-brain memory.

Reproduce with:

```bash
PYTHONPATH=. .venv/bin/python scripts/live_verify.py
```

## Environment

| Item | Value |
|------|-------|
| Workspace | ledger (`https://getledger.enterprise.slack.com/`) |
| Bot user | `U0BHC53PX9N` |
| Channel | `C0BGHG4CG58` |
| Retrieval mode observed | `channel-history fallback` (bot token only; no user OAuth in this run) |

Note on retrieval mode: with only a bot token, Slack Real-Time Search runs when a
user token or assistant action token is present. In this run neither was present,
so Cortex used the bounded channel-history fallback and labeled it honestly on
every answer. Connecting user OAuth switches the same flow to `RTS live`.

## Workflow runs

Each prompt ran through the real deterministic pipeline against live channel
evidence. Every answer labeled its source mode and a confidence tier computed
only from retrieved evidence, and staged the correct human-approval buttons.

| Prompt | Handled | Source | Confidence | Buttons | Time (s) |
|--------|---------|--------|-----------|---------|----------|
| Why did we kill project Gizmo? | yes | channel-history fallback | high | write_decision_canvas, post_decision_summary, discard_decision | 5.44 |
| Write an SOP for engineer onboarding ... | yes | channel-history fallback | high | approve_brain_node, reject_brain_node | 3.71 |
| What risks are we carrying? | yes | channel-history fallback | high | approve_brain_node, reject_brain_node | 4.63 |
| What did we commit to this week? | yes | channel-history fallback | high | approve_brain_node, reject_brain_node | 4.45 |
| What changed since yesterday? | yes | channel-history fallback | medium | approve_brain_node, reject_brain_node | 1.23 |
| What is already in the company brain? | yes | brain status | n/a | none (status view) | 0.00 |

All six prompts were handled by the deterministic pipeline. No workflow fell
through to the LLM fallback, and no answer fabricated data.

## Canvas write

A Decision Record was written to a real Slack Canvas through
`conversations.canvases.create`.

| Item | Value |
|------|-------|
| Attempted | yes |
| Result | ok |
| Canvas id | `F0BH10ZA0EN` |
| Error | none |

## Reaction capture

Reacting on a message with `:brain:` proposed that message as a company-brain
node with approval buttons in-thread.

| Item | Value |
|------|-------|
| Reactor | human user (non-bot) |
| Fact nodes before | 4 |
| Fact nodes after | 5 |
| Node created | yes |
| Captured title | Decision: freeze new vendor onboarding until security review lands. |
| Source permalink | captured from `chat.getPermalink` |

The bot correctly ignores its own reactions; only human reactions trigger a
capture proposal.

## Honesty gate check

Covered by automated tests (`tests/test_evidence_gate.py`,
`tests/test_pipeline.py`): with empty retrieval, the decision path returns
`insufficient` and never emits the canned Gizmo decision, and each of the four
newer workflows refuses to fabricate rows.

## Automated suite

```bash
.venv/bin/python -m pytest -q
```

Result at time of verification: all tests passing, ruff clean.
