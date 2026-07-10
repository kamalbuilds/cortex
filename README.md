# Cortex (Ledger) — Company Brain for Slack

**Slack Agent Builder Challenge** · New Slack Agent track

Permission-native institutional memory: **Real-Time Search** for live context, human-approved **company brain** nodes, **SOPs from reality**, Decision Records, optional **Slack MCP**.

Not a generic chatbot. Not a fork of Slack. The brain *inside* Slack.

## Why this can win

| Official bar | Cortex |
|--------------|--------|
| Specific workflow | Compounding org memory + decision hygiene |
| Tech only possible with RTS/MCP | Live permissioned search + MCP tools + agent surfaces |
| Impact | Every knowledge org re-debates decisions weekly |
| Demo wow | Brain gets smarter mid-demo after Approve |

## Capabilities (PromptQL-class, Slack-native)

| PromptQL pillar | Cortex in Slack |
|-----------------|-----------------|
| 1. Ask anything | RTS + history → Decision Record with citations |
| 2. Build an SOP | SOP from how the team actually works → Approve → Canvas |
| 3. Stop interrupting | `what is Eliza doing?` scans public work (e.g. #acct-edge) — **no ping** |
| 4. Multiplayer build | `build a multiplayer dashboard for …` → shared Canvas board |

Plus: company brain (propose → approve), App Home map, disk-backed drafts so buttons survive reloads.

Sandbox demo user: **Eliza Berry** (`@eliza_berry`) already has Edge account work in `#acct-edge`.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.sample .env   # OPENROUTER_API_KEY + free model
slack login
slack run -w getledger -f --org-workspace-grant all
```

Seed demo history:

```bash
export SLACK_BOT_TOKEN=xoxb-...
export SEED_TEAM_ID=T0BGHG31V7U   # ledger workspace
python scripts/seed_demo.py
```

Demo prompts:

```text
@Cortex Why did we kill project Gizmo?
@Cortex Write an SOP for engineer onboarding from how we actually do it
@Cortex What is already in the company brain?
```

## Environment

| Variable | Purpose |
|----------|---------|
| `OPENROUTER_API_KEY` | LLM via OpenRouter (OpenAI-compatible client) |
| `LEDGER_MODEL` | e.g. `openai/gpt-oss-20b:free` |
| `OPENAI_BASE_URL` | `https://openrouter.ai/api/v1` |
| `SLACK_BOT_TOKEN` / `SLACK_APP_TOKEN` | Socket Mode |

The `openai` Python package is the **API client dialect**; models run on **OpenRouter**.

## Architecture

See [ARCHITECTURE.md](./ARCHITECTURE.md). Demo script: [scripts/demo_script.md](./scripts/demo_script.md).

## Tests

```bash
pytest -q
```

## License

MIT. Scaffolded from slack-samples bolt-python-starter-agent.
