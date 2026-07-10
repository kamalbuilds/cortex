# Ledger architecture

## Overview

Ledger is a Slack-native **decision archaeology** agent.
It answers institutional “why” questions with permission-scoped evidence, then stages a durable Decision Record for human-confirmed Canvas write.

## Components

| Component | Role |
|-----------|------|
| Bolt app (`app.py`) | Socket Mode entry, event routing |
| OpenAI Agents SDK (`agent/agent.py`) | Reasoning loop + tool calling |
| RTS tools (`agent/tools/rts_search.py`) | `assistant.search.context`, thread expand |
| Decision staging (`agent/tools/decision_canvas.py`) | Structured record + confirm buttons |
| Confirm actions (`listeners/actions/decision_actions.py`) | Canvas write / post / discard |
| Slack MCP (optional) | User-token tools when OAuth connected |
| App Home | Status, onboarding, privacy notes |

## Data flow

1. User DMs or `@mentions` Ledger with a decision question.
2. Agent reacts, then calls **RTS** with a natural-language query.
3. Agent expands top threads via `conversations.replies`.
4. Agent synthesizes Decision / Status / Evidence / Dissent / Risks / Confidence.
5. Agent calls `stage_decision_record` → in-thread Block Kit buttons.
6. User clicks **Write Decision Canvas** → `conversations.canvases.create` (or fallback post).

## Security & privacy

- RTS respects user/bot permissions; private content needs user OAuth scopes.
- No bulk workspace export; no training on retrieved messages.
- Pending drafts live in memory with TTL; not a second copy of the workspace.
- Write actions require explicit human confirmation.

## Tech requirements mapping (hackathon)

1. **Slack AI capabilities** — agent view, streaming, suggested prompts, App Home  
2. **MCP server integration** — Slack MCP when `user_token` present  
3. **Real-Time Search API** — first-class `search_workspace_context` tool  

## Demo dependency

Seed script posts a multi-message “Project Gizmo” trail so RTS has something real to retrieve in an empty sandbox.
