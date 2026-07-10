# Cortex (Ledger) architecture

Permission-native **company brain** agent for Slack.

## Product bar

| Capability | How |
|------------|-----|
| Ask anything with live context | RTS `assistant.search.context` + thread expand |
| Compounding memory | Propose nodes → human Approve → Canvas + brain |
| SOPs from reality | RTS practice → `draft_and_propose_sop` |
| Decision archaeology | Structured Decision Record + Canvas |
| External tools | Optional Slack MCP when user OAuth connected |

## Stack

```text
User DM / @mention
        │
        ▼
┌────────────────────────────┐
│  Cortex agent (OpenAI Agents SDK)
│  model via OpenRouter free tier
└────────────┬───────────────┘
     ┌───────┼────────────┬──────────────┐
     ▼       ▼            ▼              ▼
  list_   RTS search   propose_     draft SOP
  brain   + expand     brain node
     │                      │
     │                      ▼
     │              Human Approve / Reject
     │                      │
     │                      ▼
     │                 Slack Canvas
     │                 + approved brain_store
     └──────── cite on next question ────────┘
```

## Privacy

- RTS is query-scoped; no bulk workspace export
- Pending drafts are in-memory with TTL
- Only human-approved content becomes durable memory

## Hackathon tech mapping

1. **Slack AI / Agent** — agent view, streaming, App Home, suggested prompts  
2. **RTS API** — first-class retrieval tools  
3. **MCP** — Slack MCP when user token present  

## Demo dependency

`scripts/seed_demo.py` posts Project Gizmo + engineer onboarding trails so RTS has real evidence.
