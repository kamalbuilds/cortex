# Cortex (Ledger): Company Brain for Slack

**Slack Agent Builder Challenge** · New Slack Agent track

Permission-native institutional memory: **Real-Time Search** for live context, human-approved **company brain** nodes, **SOPs from reality**, Decision Records, risk registers, commitment trackers, thread action items, change digests, and optional **Slack MCP**.

Not a generic chatbot. Not a fork of Slack. The brain *inside* Slack.

## Why this can win

| Official bar | Cortex |
|--------------|--------|
| Specific workflow | Compounding org memory and decision hygiene |
| Tech only possible with RTS/MCP | Live permissioned search, MCP tools, Canvas, and agent surfaces |
| Impact | Every knowledge org re-debates decisions weekly |
| Demo wow | Brain gets smarter after a human approves durable memory |

## What's implemented

Cortex has a deterministic, evidence-gated path for the workflows judges are likely to probe:

- **Decision archaeology:** `Why did we kill project Gizmo?` reconstructs a Decision Record only from retrieved Slack evidence, stages it, and offers `Write Decision Canvas`.
- **SOP from reality:** `Write an SOP for engineer onboarding from how we actually do it` drafts a process from real workspace messages, then waits for approval.
- **Risk register:** `What risks are we carrying?` turns risk language into a source-linked table.
- **Commitment tracker:** `What did we commit to this week?` extracts who, what, due date, source, and status.
- **Action item extractor:** `Extract action items from this thread` scopes to the current thread when available.
- **Change digest:** `What changed since yesterday?` groups retrieved context into decisions, blockers, launches, and risks.
- **People status without pinging:** `What is Eliza doing?` scans public work signals instead of interrupting the person.
- **Multiplayer board:** `Build a status board for launch` proposes a shared Canvas-style board for the channel.
- **Company brain:** proposed nodes become durable only after a human clicks approve. App Home shows approved memory, pending approvals, open risks, open commitments, suggested workflows, export, and soft clear controls.
- **Reaction capture:** react with `:brain:`, `:bookmark:`, `:memo:`, or `:pushpin:` on any Slack message to propose it as a company-brain node with approval buttons.

Every deterministic answer labels its source mode (`RTS live`, `channel-history fallback`, or `approved brain`) and confidence tier. If no substantive evidence is found, Cortex refuses to fabricate rows, owners, dates, or decisions.

## Capabilities (PromptQL-class, Slack-native)

| PromptQL pillar | Cortex in Slack |
|-----------------|-----------------|
| 1. Ask anything | RTS + history to evidence-grounded answers with citations |
| 2. Build an SOP | SOP from how the team actually works to Approve to Canvas |
| 3. Stop interrupting | `what is Eliza doing?` scans public work, with no ping |
| 4. Multiplayer build | `build a multiplayer dashboard for ...` creates a shared Canvas board |

Plus: company brain, App Home workbench, disk-backed drafts so buttons survive reloads, and Canvas fallbacks when Slack Canvas APIs are unavailable.

Sandbox demo user: **Eliza Berry** (`@eliza_berry`) already has Edge account work in `#acct-edge`.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.sample .env   # OPENROUTER_API_KEY + free model
slack login
slack run -w getledger -f --org-workspace-grant all
```

Seed demo history (see [Demo (90 seconds)](#demo-90-seconds) below for the full clear-then-seed judge script):

```bash
export SLACK_BOT_TOKEN=xoxb-...
export SEED_TEAM_ID=T0BGHG31V7U   # ledger workspace
python scripts/seed_demo.py
```

Try these prompts:

```text
@Cortex Why did we kill project Gizmo?
@Cortex Write an SOP for engineer onboarding from how we actually do it
@Cortex What risks are we carrying?
@Cortex What did we commit to this week?
@Cortex Extract action items from this thread
@Cortex What changed since yesterday?
@Cortex What is already in the company brain?
```

## Demo (90 seconds)

Reset local state, seed the workspace, then run the judge script below.

```bash
# 1. Reset local brain/decision state (asks for confirmation; add --yes to skip)
./.venv/bin/python scripts/clear_brain.py --yes

# 2. Seed a tight, scripted workspace into a real Slack channel
export SLACK_BOT_TOKEN=xoxb-...
export SEED_CHANNEL_ID=C...
./.venv/bin/python scripts/seed_demo.py
```

`seed_demo.py` posts real messages with `chat.postMessage` into `SEED_CHANNEL_ID`: a Gizmo decision thread (leadership kills the project, with rationale and a design dissent reply), an engineer onboarding SOP thread, and a risk register thread with three risks and named owners. Messages are posted as clean, natural workspace chatter (no visible tag) so a demo video looks genuine, and the run prints every posted message's permalink so you can jump straight to the source in Slack. Use `--purge` to delete a prior seed run (including older tagged messages) before reseeding, or `--purge-only` to just clean up.

Judge script, five steps:

1. Ask `@Cortex Why did we kill project Gizmo?` and Cortex answers with a cited Decision Record built only from the seeded thread evidence.
2. Ask `@Cortex Why did we kill project Nova?` (a project that was never seeded) and Cortex refuses to fabricate a decision instead of inventing one.
3. Click **Write Decision Canvas** on the Gizmo answer and a real Canvas appears in the channel.
4. Open App Home and the Approved count increments by one, reflecting the new brain node.
5. Re-ask `@Cortex Why did we kill project Gizmo?` and the answer now cites the approved company-brain memory instead of only channel history.

## Environment

| Variable | Purpose |
|----------|---------|
| `OPENROUTER_API_KEY` | LLM via OpenRouter (OpenAI-compatible client) |
| `LEDGER_MODEL` | e.g. `openai/gpt-oss-20b:free` |
| `OPENAI_BASE_URL` | `https://openrouter.ai/api/v1` |
| `SLACK_BOT_TOKEN` / `SLACK_APP_TOKEN` | Socket Mode |
| `CORTEX_STORE_PATH` | Optional path override for local brain and decision stores |

The `openai` Python package is the **API client dialect**; models run on **OpenRouter** unless configured otherwise.

## Local dev / public URL

`manifest.json` ships with placeholder `https://YOUR_PUBLIC_URL` values for `redirect_urls`, `event_subscriptions.request_url`, and `interactivity.request_url`. Replace them with your own public tunnel (ngrok, Cloudflare Tunnel, a deployed host, etc.) before running `slack manifest update` or installing the app from this manifest. Socket Mode (`python app.py`) does not need a public URL; only the OAuth flow in `app_oauth.py` does.

## Privacy and data retention

Cortex is designed around query-scoped retrieval and human approval:

- RTS calls are query-scoped and permission-aware. Cortex does not bulk-export the workspace.
- Retrieved Slack messages are used for the current answer and cited back as permalinks when available.
- Durable company memory is only what a human approves.
- Drafts and proposed nodes are disk-backed so button clicks survive process reloads.
- Proposed and rejected nodes expire by store TTL; approved nodes remain until cleared.

Cortex persists local state in a single JSON file, not in an external database:

- **Decision drafts** (`agent/decision_store.py`): staged Decision Records before a human approves them.
- **Company brain nodes** (`agent/brain_store.py`): proposed, approved, and rejected decisions, SOPs, facts, risks, and commitments.

Both stores are read/written through `agent/persist.py` at:

```text
<repo>/.data/cortex_store.json
```

Override this path with `CORTEX_STORE_PATH`. The file is gitignored by default.

To clear local brain state from Slack, use the App Home soft clear control. It marks approved and pending nodes as rejected so they no longer appear as active memory. For local development, you can also remove the store file manually:

```bash
rm -f .data/cortex_store.json
# or, if CORTEX_STORE_PATH is set:
rm -f "$CORTEX_STORE_PATH"
```

OAuth installation state used by `app_oauth.py` lives separately under `./data/installations` and `./data/states`.

## Known limitations

- Local persistence is a hackathon-ready JSON store, not a multi-tenant production database.
- Socket Mode is the fastest local path. Hosted OAuth requires replacing placeholder public URLs first.
- If user OAuth or action tokens are unavailable, Cortex can fall back to channel history, but it labels that mode and may have weaker coverage.
- Canvas API availability can vary by workspace and scopes. Cortex falls back to durable thread posts when Canvas creation fails.
- The LLM provider receives the prompt context needed for answer generation according to your configured OpenRouter or OpenAI-compatible endpoint.

## Architecture

See [ARCHITECTURE.md](./ARCHITECTURE.md). Demo script: [scripts/demo_script.md](./scripts/demo_script.md).

## Tests

```bash
pytest -q
```

## License

MIT. Scaffolded from slack-samples bolt-python-starter-agent.
