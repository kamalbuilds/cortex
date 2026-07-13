# Cortex (Ledger): Company Brain for Slack

**One-line pitch:** Cortex is a Slack agent that turns scattered Slack messages into permission-native institutional memory, and refuses to answer when it does not have real evidence.

Slack Agent Builder Challenge, New Slack Agent track.

## The problem

Institutional knowledge dies in Slack scroll. A team decides something in a thread, ships it, and moves on. Three months later someone asks "why did we kill this project" or "what's our onboarding process" and the honest answer lives in forty scattered messages nobody can find. The team re-debates decisions it already made. New hires get an onboarding SOP that describes the process nobody actually follows. Generic chatbots make this worse: asked a question with no real answer, they invent one, confidently.

## The solution

Cortex sits in Slack as an agent that can be @mentioned, DMed, or triggered with an emoji reaction. For institutional questions, it runs a deterministic pipeline: search live workspace context with Slack Real-Time Search, filter that evidence for signal, compute a confidence tier from the evidence alone, and only then answer. If a human agrees the answer is worth keeping, one click writes a real Slack Canvas and adds the fact, decision, SOP, risk, or commitment to a durable company brain. The next time someone asks a related question, Cortex cites that approved memory first, before it searches again. The brain compounds. It never leaves Slack.

## Judging-axis mapping

**Real implementation.** Every workflow below runs against live Slack APIs (`assistant.search.context`, `conversations.canvases.create`, `conversations.history`, `conversations.replies`, `chat.postMessage`, `reactions_added`, `views.publish`), not a scripted demo. `agent/pipeline.py` implements evidence retrieval, noise filtering, confidence scoring, and answer synthesis for eight distinct workflows. Human approval writes are handled in `listeners/actions/decision_actions.py` and `listeners/actions/brain_actions.py`, both with durable fallbacks so a Canvas API failure never loses the record.

**Slack-native design.** Cortex is not a bot with a chat window bolted onto Slack. It uses Real-Time Search for permission-scoped retrieval, Canvas for durable artifacts, App Home as a workbench over the company brain, the Slack Agents/Assistant surface for @mentions and DMs, emoji reactions as a capture gesture, and interactive Block Kit buttons for every human approval. Nothing requires leaving the Slack client.

**Broad workplace impact.** The same evidence-gated pipeline covers decision archaeology, SOP-from-reality, risk registers, commitment tracking, thread-scoped action item extraction, change digests, "what is this person actually working on" without interrupting them, and shared multiplayer status boards. These are the questions every team with more than a few people in Slack asks on a loop.

**Differentiated idea.** The differentiator is not another workflow. It is the honesty gate: confidence and source labeling are computed strictly from retrieved evidence, never from the wording of the question. Ask about a real decision and Cortex answers with citations and a confident tier. Ask about a project that was never discussed and Cortex says so, explicitly, and stages nothing. That refusal is the trust mechanism that makes durable memory safe to build on.

## Key features (grounded in code)

- **Decision archaeology.** `Why did we kill project Gizmo?` reconstructs a structured Decision Record (decision, status, owners, evidence, dissent, open questions, confidence) from retrieved Slack evidence only, then offers **Write Decision Canvas**. See `synthesize_decision_answer` in `agent/pipeline.py`.
- **SOP from reality.** `Write an SOP for engineer onboarding from how we actually do it` drafts steps, owners, and exceptions from real workspace messages, then waits for approval.
- **Risk register, commitment tracker, action item extractor, change digest.** Four more evidence-linked tables and digests, each gated the same way: no substantive evidence, no rows.
- **People status without pinging.** `What is Eliza doing?` scans public channel signals the person already wrote, and never sends them a DM.
- **Multiplayer board.** `Build a status board for launch` proposes a shared Canvas the whole channel can use, built in the place the team already communicates.
- **Company brain.** Proposed nodes (decisions, SOPs, facts, risks, commitments) become durable only after a human clicks Approve. App Home shows approved memory, pending approvals, open risks, open commitments, suggested prompts per workflow, export, and a soft clear control.
- **Reaction capture.** React with `:brain:`, `:bookmark:`, `:memo:`, or `:pushpin:` on any Slack message to propose it as a company-brain node with its own approval buttons.
- **Source and confidence labeling on every answer.** `RTS live`, `channel-history fallback`, or `approved brain`, paired with `insufficient`, `low`, `medium`, or `high` confidence, computed only from retrieved evidence.

## What makes it different from a generic chatbot

Two things a generic Slack chatbot does not do:

1. **It refuses to fabricate.** The evidence gate in `agent/pipeline.py` computes confidence and source mode from the retrieved messages, never from the user's question text. No matching evidence means Cortex says so and stages nothing: no invented owners, no invented dates, no invented decision. This is the single behavior that makes the rest of the system trustworthy enough to build durable memory on.
2. **It is permission-native, not a bulk export.** Real-Time Search calls are query-scoped and permission-aware. Cortex never bulk-exports the workspace, never trains on messages, and only writes durable memory after a human explicitly approves it. The brain grows one approved decision at a time, inside Slack's own permission model, not in an external database a departing employee could copy.

## Tech stack

- **Slack:** Bolt for Python (Socket Mode for local dev, OAuth-capable hosted mode in `app_oauth.py`), Real-Time Search (`assistant.search.context`), Canvas API, App Home, Block Kit interactivity, Assistant/agent surfaces, emoji reactions.
- **Agent runtime:** deterministic pipeline (`agent/pipeline.py`) as the primary, reliable path; an LLM fallback lane (`agent/agent.py`) built on the OpenAI Agents SDK for freeform questions the deterministic router does not classify, with an optional Slack MCP connection when user OAuth is present.
- **Model provider:** OpenRouter, OpenAI-compatible client, model configurable via `LEDGER_MODEL` (defaults to a free-tier model). The `openai` package is the API dialect; OpenRouter is the provider.
- **Persistence:** a single disk-backed JSON store (`agent/persist.py`, override with `CORTEX_STORE_PATH`) holding staged decisions and company-brain nodes, so button clicks survive process reloads without requiring an external database.

## Setup and run

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.sample .env   # OPENROUTER_API_KEY + free model
slack login
slack run -w getledger -f --org-workspace-grant all
```

Seed a scripted evidence trail into a real channel, then try the prompts in the App Home suggested list or the README:

```bash
export SLACK_BOT_TOKEN=xoxb-...
export SEED_CHANNEL_ID=C...
./.venv/bin/python scripts/seed_demo.py
```

Full setup detail, environment variables, and privacy posture are in [README.md](./README.md). Architecture detail is in [ARCHITECTURE.md](./ARCHITECTURE.md). A verified, backend-grounded record of a live five-step run against a real Slack Enterprise Grid workspace is in [DEMO-WALKTHROUGH.md](./DEMO-WALKTHROUGH.md). The presenter script for a recorded demo is in [DEMO_SCRIPT.md](./DEMO_SCRIPT.md).

## Known limitations

Local persistence is a hackathon-ready JSON store, not a multi-tenant production database. Canvas API availability can vary by workspace and scopes, so Cortex falls back to a durable thread post rather than losing the record. If user OAuth is unavailable, Cortex falls back to bounded channel history and labels that mode explicitly rather than pretending it searched everything. All three are documented in code, not hidden.
