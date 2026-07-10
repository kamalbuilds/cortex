# Ledger — 3-minute demo script

## Pre-demo (5 min)

1. Sandbox workspace with seeded history: `python scripts/seed_demo.py`
2. User OAuth connected (App Home shows MCP green) if possible
3. Invite `slackhack@salesforce.com` and `testing@devpost.com` to the sandbox

## Recording

### 0:00–0:20 — Pain

Show a busy `#product` channel. Scroll. Say:
> "New PMs ask *why did we kill Gizmo?* and get 40 threads of noise."

### 0:20–0:50 — Invoke

DM Ledger or `@Ledger Why did we kill project Gizmo?`

Show status: *Searching live workspace context via RTS…*

### 0:50–1:30 — Decision card

Point at:
- One-sentence decision
- Status + confidence
- Evidence bullets with real permalinks (click one)

### 1:30–2:10 — Confirm write

Click **Write Decision Canvas**. Show Canvas with structured Decision Record.
Mention: human confirmation, no silent writes, RTS zero-copy.

### 2:10–2:40 — Agency

Optional second prompt: *What open risks remain?* or show **Post summary in thread**.
If MCP connected: mention Slack MCP for supplementary tools.

### 2:40–3:00 — Close

> "Ledger turns Slack into institutional memory with receipts — RTS for truth, Canvas for durability, human for trust."

## Architecture one-liner for judges

Agent shell → RTS `assistant.search.context` + thread expand → Decision Record → confirm → Canvas. MCP optional for user-scoped tools.
