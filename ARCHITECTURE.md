# Cortex (Ledger) architecture

Permission-native **company brain** agent for Slack.

## Product bar

| Capability | How |
|------------|-----|
| Ask anything with live context | RTS `assistant.search.context` plus thread expansion |
| Evidence-gated answers | Source mode and confidence tier on deterministic answers |
| Compounding memory | Propose nodes to human Approve to Canvas plus brain |
| SOPs from reality | RTS practice to structured SOP proposal |
| Decision archaeology | Structured Decision Record with evidence, dissent, confidence, and Canvas action |
| Risk and commitment tracking | Evidence-linked tables for risks, commitments, action items, and change digests |
| External tools | Optional Slack MCP when user OAuth is connected |
| App Home workbench | Brain map, pending approvals, open risks, open commitments, prompts, export, clear |
| Reaction capture | Emoji reaction to proposal flow for saving important messages |

## Runtime path

```text
User DM / @mention / engaged thread
        │
        ▼
┌──────────────────────────────────────┐
│  Deterministic Cortex workflow router │
│  decision, SOP, risk, commitments,    │
│  reaction capture,                    │
│  action items, change digest, people, │
│  multiplayer board                    │
└────────────┬─────────────────────────┘
             │
             ▼
┌──────────────────────────────────────┐
│  Evidence retrieval                   │
│  1. RTS when user/action token exists │
│  2. bounded channel/thread fallback   │
│  3. approved brain memory             │
└────────────┬─────────────────────────┘
             │
             ▼
┌──────────────────────────────────────┐
│  Evidence gate                        │
│  source mode + confidence tier        │
│  no evidence means no fabrication     │
└────────────┬─────────────────────────┘
             │
             ▼
┌──────────────────────────────────────┐
│  Slack response with citations        │
│  and human approval buttons           │
└────────────┬─────────────────────────┘
             │
             ▼
┌──────────────────────────────────────┐
│  Human Approve / Reject               │
└────────────┬─────────────────────────┘
             │
             ▼
┌──────────────────────────────────────┐
│  Slack Canvas write or thread fallback│
│  plus approved local brain node       │
└────────────┬─────────────────────────┘
             │
             ▼
┌──────────────────────────────────────┐
│  App Home workbench and future answers│
│  cite approved company memory         │
└──────────────────────────────────────┘
```

## Core modules

| Module | Responsibility |
|--------|----------------|
| `app.py` | Socket Mode Slack app for local development |
| `app_oauth.py` | OAuth-capable hosted mode with bot-token fallback |
| `agent/pipeline.py` | Deterministic workflow router, retrieval, filters, source labels, confidence tiers, answer synthesis |
| `agent/agent.py` | LLM agent fallback with Slack MCP connection when user token exists |
| `agent/tools/rts_search.py` | RTS tool wrapper, result formatting, thread expansion, capability check |
| `agent/brain_store.py` | Disk-backed proposed, approved, and rejected brain nodes |
| `agent/decision_store.py` | Disk-backed staged Decision Records |
| `listeners/actions/*.py` | Approve, reject, write Canvas, export, clear, feedback actions |
| `listeners/views/app_home_builder.py` | Company brain App Home workbench |
| `scripts/seed_demo.py` | Sandbox evidence trails for controlled local validation |

## Evidence and confidence model

Deterministic workflows use the same safety pattern:

1. Search live workspace context through RTS when available.
2. Fall back to bounded channel or thread history only when needed.
3. Filter out the user question, prior Cortex posts, short noise, duplicates, and weak matches.
4. Compute a confidence tier from retrieved evidence only:
   - `insufficient`: no substantive evidence.
   - `low`: substantive evidence but no workflow-specific strong language.
   - `medium`: one strong evidence item.
   - `high`: two or more strong evidence items.
5. Refuse to stage durable memory when evidence is insufficient.

This prevents the flagship Gizmo and SOP paths from becoming canned answers. The user's wording alone cannot trigger a confident decision.

## Privacy and retention

- RTS is query-scoped and permission-aware. Cortex does not bulk-export workspace history.
- Search results are not persisted as raw exports.
- Durable memory is restricted to human-approved brain nodes.
- Proposed and rejected nodes expire by TTL; approved nodes remain until cleared.
- Local persistence defaults to `.data/cortex_store.json` and can be overridden with `CORTEX_STORE_PATH`.
- App Home export lets a user inspect approved memory; App Home clear marks active nodes rejected.

## Hackathon tech mapping

1. **Slack AI / Agent:** agent view, streaming, App Home, suggested prompts.
2. **RTS API:** first-class live retrieval via `assistant.search.context`.
3. **Slack Canvas:** approved decisions, SOPs, boards, risks, commitments, and digests become durable artifacts.
4. **Slack MCP:** optional user-token connected tool surface.
5. **Human-in-the-loop Slack actions:** approvals, rejects, export, clear, feedback.

## Demo dependency

`scripts/seed_demo.py` posts Project Gizmo and engineer onboarding trails so RTS has real evidence in the sandbox workspace.
