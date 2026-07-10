# Ledger — Decision Archaeology for Slack

**Slack Agent Builder Challenge** entry (New Slack Agent track).

Ledger reconstructs **why decisions were made** from live workspace context using the **Real-Time Search (RTS) API**, stages structured **Decision Records**, and writes **Canvases** only after human confirmation. Optional **Slack MCP** connection unlocks user-scoped tools.

## Why Ledger

Decisions die in threads. New hires re-debate old choices. Ledger answers:

> Why did we kill project Gizmo?

…with citations, dissent, open risks, confidence, and a durable Canvas.

| Pillar | How Ledger uses it |
|--------|--------------------|
| **Slack AI / Agent** | Agent view, streaming replies, App Home, suggested prompts |
| **Real-Time Search API** | `assistant.search.context` + `conversations.replies` for evidence |
| **MCP** | Slack MCP server when user OAuth is connected |

## Architecture

```text
User (DM / @mention)
        │
        ▼
┌───────────────────┐
│  Ledger Agent     │  OpenAI Agents SDK + Bolt
│  (system prompt)  │
└─────────┬─────────┘
          │
    ┌─────┴──────┬──────────────────┐
    ▼            ▼                  ▼
 RTS search   expand_thread   stage_decision_record
 (live)       (full trail)    (confirm buttons)
    │                               │
    └────────── synthesize ─────────┘
                    │
         Human clicks "Write Canvas"
                    │
                    ▼
              Slack Canvas
```

**Privacy:** RTS results are used in-turn only. No bulk export. No training on workspace data. Canvas write requires a button click.

## Quick start

### 1. Prerequisites

- Python 3.10+
- [Slack CLI](https://docs.slack.dev/tools/slack-cli/) (`slack` v3+)
- Developer Program sandbox: https://api.slack.com/developer-program
- LLM key: **OpenRouter** (`OPENROUTER_API_KEY`) or OpenAI

### 2. Install

```bash
cd /path/to/slack
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.sample .env
# Edit .env with OPENROUTER_API_KEY (or OPENAI_API_KEY)
```

### 3. Login and create the app

```bash
slack login
slack app link   # or: create app from manifest.json in api.slack.com
# Prefer CLI:
slack run
```

If you are not logged in yet:

```bash
slack login
```

Then install to your **developer sandbox** workspace and re-install after manifest scope changes.

### 4. Seed demo history

```bash
# Invite @Ledger to a public channel first
export SLACK_BOT_TOKEN=xoxb-...
export SEED_CHANNEL_ID=C...
python scripts/seed_demo.py
```

### 5. Demo prompt

```text
@Ledger Why did we kill project Gizmo?
```

Click **Write Decision Canvas** on the staged record.

## Environment

See `.env.sample`.

| Variable | Purpose |
|----------|---------|
| `OPENROUTER_API_KEY` | Preferred LLM provider |
| `OPENAI_API_KEY` | Alternative / fallback |
| `OPENAI_BASE_URL` | Defaults to OpenRouter when using OpenRouter key |
| `LEDGER_MODEL` | Model id (e.g. `openai/gpt-4o-mini` on OpenRouter) |
| `SLACK_BOT_TOKEN` / `SLACK_APP_TOKEN` | Socket Mode without CLI |
| `SLACK_CLIENT_ID` / `SECRET` / … | User OAuth for private RTS + MCP |

## Project layout

```text
agent/                 Ledger agent, RTS tools, decision staging
listeners/             Bolt events + actions (confirm buttons)
thread_context/        Short-lived conversation memory
scripts/seed_demo.py   Project Gizmo decision trail
scripts/demo_script.md 3-minute video script
manifest.json          App scopes (RTS, canvas, agent)
```

## Hackathon submission checklist

- [ ] Sandbox URL shared with `slackhack@salesforce.com` and `testing@devpost.com`
- [ ] Architecture diagram (use the ASCII diagram above or export to PNG)
- [ ] ~3 min demo video following `scripts/demo_script.md`
- [ ] Track: **New Slack Agent**
- [ ] Description names RTS + MCP + Agent surfaces explicitly

## Judging map

| Criterion | Ledger signal |
|-----------|----------------|
| Technological Implementation | RTS tool path, MCP optional path, agent tools, confirm writes |
| Design | App Home, suggested prompts, Block Kit confirm, Canvas output |
| Potential Impact | Every knowledge-work team re-debates decisions weekly |
| Quality of Idea | Not a generic chatbot; decision archaeology with receipts |

## Tests

```bash
source .venv/bin/activate
pip install -e ".[test]"
pytest -q
```

## License

MIT (see `LICENSE`). Built on [slack-samples/bolt-python-starter-agent](https://github.com/slack-samples/bolt-python-starter-agent).
