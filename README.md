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

## Local dev / public URL

`manifest.json` ships with placeholder `https://YOUR_PUBLIC_URL` values for
`redirect_urls`, `event_subscriptions.request_url`, and
`interactivity.request_url`. Replace them with your own public tunnel (ngrok,
Cloudflare Tunnel, a deployed host, etc.) before running `slack manifest
update` or installing the app from this manifest. Socket Mode (`python
app.py`) does not need a public URL at all; only the OAuth flow in
`app_oauth.py` does.

## Limitations & data handling

Cortex persists two kinds of institutional memory to a single local JSON
file, not to a database or external service:

- **Decision drafts** (`agent/decision_store.py`): staged Decision Records
  before a human approves them.
- **Company brain nodes** (`agent/brain_store.py`): proposed and approved
  decisions/SOPs/facts/risks/commitments.

Both are read/written through `agent/persist.py`, which stores everything in
one file at:

```
<repo>/.data/cortex_store.json
```

Override the location with the `CORTEX_STORE_PATH` environment variable
(tests do this to keep runs isolated). The file is gitignored by default.

To clear all local state (drafts and approved brain nodes):

```bash
rm -f .data/cortex_store.json
# or, if CORTEX_STORE_PATH is set:
rm -f "$CORTEX_STORE_PATH"
```

OAuth installation state (`FileInstallationStore` / `FileOAuthStateStore`,
used only by `app_oauth.py`) lives separately under `./data/installations`
and `./data/states` and can be cleared the same way (`rm -rf ./data`).

Nothing here is sent anywhere except the LLM calls made through OpenRouter
(or OpenAI-compatible endpoints) for generating answers, and the Slack API
calls needed to search, read, and write within the workspace's granted
scopes.

## Tests

```bash
pytest -q
```

## License

MIT. Scaffolded from slack-samples bolt-python-starter-agent.
