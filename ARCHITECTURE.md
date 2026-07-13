# Cortex (Ledger) architecture

Permission-native company brain agent for Slack. This document describes the actual runtime paths in the codebase: the deterministic pipeline that answers institutional questions, the LLM fallback lane for freeform questions, the human-approval write path to Slack Canvas, and the disk-backed persistence that makes the company brain compound across turns.

The diagrams below are layered from a ten-second bird's-eye view down to individual sequences, so each level adds detail without repeating the whole system.

## Level 0: system context

The whole loop in one picture. A user asks Cortex a question in Slack, Cortex searches Slack's own context to answer it, durable answers get written back to Slack as a Canvas, and everything a human approves is persisted to disk so the next question can cite it.

```mermaid
flowchart LR
    U["Slack user"]
    SLACK["Slack platform: events, interactivity, Canvas, App Home"]
    CORTEX["Cortex app"]
    OPENROUTER["OpenRouter LLM"]
    STORE["Disk-backed store: .data/cortex_store.json"]

    U -->|"asks a question"| SLACK
    SLACK -->|"delivers the event"| CORTEX
    CORTEX -->|"searches Slack context"| SLACK
    CORTEX -->|"writes a Canvas"| SLACK
    CORTEX -->|"asks a freeform question"| OPENROUTER
    CORTEX -->|"persists memory"| STORE
    SLACK -->|"replies to the user"| U
```

Cortex never bulk-exports the workspace to answer a question: every search is query-scoped and permission-aware. The LLM lane (OpenRouter) only runs for freeform questions the deterministic pipeline does not recognize. Nothing becomes durable memory until a human approves it, at which point it lands in the disk-backed store and the next matching question can cite it without a fresh search.

## Level 1: containers and modules

Zooming in on "Cortex app": two Bolt entrypoints register the same listeners, listeners either hit the deterministic pipeline or fall back to the LLM lane, the LLM lane calls a small tools layer, and both the pipeline and the tools layer read and write the same two disk-backed stores.

```mermaid
flowchart TD
    subgraph ENTRY["Bolt entrypoints"]
        APP["app.py: Socket Mode"]
        OAUTHPY["app_oauth.py: OAuth with bot-token fallback"]
    end

    SLACK["Slack platform: events, interactivity, Canvas, App Home"]

    subgraph LISTEN["Listeners"]
        EVENTS["events: app_mentioned, message, reaction_added, app_home_opened"]
        ACTIONS["actions: decision_actions, brain_actions"]
    end

    subgraph PIPE["Deterministic pipeline: agent/pipeline.py"]
        RUN["run_deterministic_pipeline"]
    end

    subgraph LLMLANE["LLM fallback lane: agent/agent.py"]
        RUNAGENT["run_agent: Cortex agent via OpenRouter"]
    end

    subgraph TOOLS["Tools layer"]
        RTSTOOL["rts_search.py: search_workspace_context, expand_thread"]
        CANVASTOOL["decision_canvas.py: stage_decision_record"]
        BRAINTOOL["brain.py: list_company_brain, propose_brain_node"]
        SOPTOOL["sop.py: draft_and_propose_sop"]
    end

    subgraph PERSIST["Persistence"]
        BSTORE["brain_store.py"]
        DSTORE["decision_store.py"]
        FILE["persist.py: cortex_store.json"]
    end

    APP --> LISTEN
    OAUTHPY --> LISTEN
    SLACK --> EVENTS
    SLACK --> ACTIONS
    EVENTS --> RUN
    RUN -->|"returns None: no workflow matched"| EVENTS
    EVENTS -->|"fallback for a freeform question"| RUNAGENT
    RUN --> SLACK
    RUN --> BSTORE
    RUN --> DSTORE
    RUNAGENT --> TOOLS
    RTSTOOL --> SLACK
    CANVASTOOL --> DSTORE
    CANVASTOOL --> BSTORE
    BRAINTOOL --> BSTORE
    SOPTOOL --> BSTORE
    ACTIONS --> SLACK
    ACTIONS --> BSTORE
    ACTIONS --> DSTORE
    BSTORE --> FILE
    DSTORE --> FILE
```

The deterministic pipeline calls Slack directly (`assistant.search.context`, `conversations.history`) and writes to `brain_store` / `decision_store` itself, it does not go through the tools layer. The tools layer only exists for the LLM lane, which reaches Slack and the same two stores through `function_tool`-wrapped functions instead. Both lanes converge on the same disk file, which is why an answer staged by one lane can be approved and later cited from the other.

## Level 2: the deterministic pipeline

This is `run_deterministic_pipeline` in `agent/pipeline.py`, the differentiator. Ten ordered classifiers (`is_brain_status_query`, `is_people_status_query`, `is_risk_register_query`, `is_commitment_tracker_query`, `is_action_item_query`, `is_change_digest_query`, `is_multiplayer_build_query`, `is_support_reply_query`, `is_decision_query`, `is_sop_query`) route the text to a workflow, or return `None` so the caller falls through to the LLM lane. The step that matters most is the evidence gate: confidence and source mode are computed only from what retrieval actually returned, never from the question text.

```mermaid
flowchart TD
    A["User text arrives in a matched Slack event"]
    B["Classify intent: ordered regex checks in run_deterministic_pipeline"]
    A --> B
    B -->|"no classifier matches"| C["Return None: listener falls through to the LLM agent lane"]
    B -->|"a workflow matched"| D["rts_search: prefer assistant.search.context"]
    D -->|"no token, or an empty result"| E["history_fallback: bounded conversations.history plus replies"]
    D --> F["filter_evidence: drop the question, dupes, and noise, score by workflow keywords"]
    E --> F
    F --> G["Evidence gate: _evidence_tier and _source_mode from evidence only"]
    G -->|"no substantive evidence, no approved node matches"| H["Honesty gate: refuse to fabricate, stage nothing, no buttons"]
    G -->|"no fresh evidence, but an approved brain node matches"| I["Cite the approved brain node: compounding-memory path"]
    G -->|"substantive evidence found"| J["Synthesize the workflow answer: decision, SOP, risk, commitment, action items, or change digest"]
    I --> K["Reply blocks: source mode, confidence tier, citations"]
    J --> K
    K --> L["Approve / Reject / Write Decision Canvas buttons"]
    H --> M["Reply blocks: insufficient-evidence message, no action buttons"]
```

The gate is deliberately simple and auditable rather than model-driven:

- **insufficient**: no substantive (20+ character) evidence survived filtering, and no approved brain node matches the question. The pipeline refuses and stages nothing, no decision node, no SOP node, no buttons.
- **low**: substantive evidence exists but none of it matches the workflow's strong-language pattern (for example `_DECISION_STRONG_RE` for decisions, `_RISK_STRONG_RE` for risks).
- **medium**: exactly one substantive message matches the strong-language pattern.
- **high**: two or more substantive messages match, or an approved brain node directly answers the question.

Source mode is a separate axis rendered alongside confidence on every deterministic answer: `RTS live` when any retrieved message came from `assistant.search.context`, `approved brain` when the answer is backed by an approved node with zero fresh evidence, otherwise `channel-history fallback`.

## Level 3: key sequences

### Ask to a cited answer

```mermaid
sequenceDiagram
    participant User
    participant Slack
    participant Listener
    participant Pipeline
    participant RTS
    participant Store

    User->>Slack: Why did we kill project Gizmo
    Slack->>Listener: app_mention event
    Listener->>Pipeline: run_deterministic_pipeline with text and deps
    Pipeline->>RTS: assistant.search.context query
    RTS-->>Pipeline: matching messages, or empty
    Pipeline->>Pipeline: filter_evidence and the evidence gate
    Pipeline->>Store: brain_store.put proposed decision node
    Pipeline-->>Listener: PipelineResult with text and blocks
    Listener->>Slack: say reply with citations and buttons
    Slack->>User: reply with source mode, confidence, citations
```

### Click Approve to a Canvas write

```mermaid
sequenceDiagram
    participant User
    participant Slack
    participant Listener
    participant Store
    participant CanvasAPI as Canvas API

    User->>Slack: click Write Decision Canvas
    Slack->>Listener: block_actions write_decision_canvas
    Listener->>Store: decision_store.get by decision_id
    Listener->>CanvasAPI: conversations.canvases.create with markdown
    CanvasAPI-->>Listener: canvas id, or an error
    Listener->>Store: brain_store.approve or force_approve
    Listener->>Slack: chat_postMessage confirmation, cosmetic
    Listener->>Slack: chat_update to replace buttons with a status line, cosmetic
    Note over Listener,Slack: a cosmetic chat_update failure never gets reported as the write failing
    Slack->>User: Canvas written and brain updated confirmation
```

### Compounding memory: re-ask now cites the approved node

```mermaid
sequenceDiagram
    participant User
    participant Slack
    participant Listener
    participant Pipeline
    participant Store

    User->>Slack: the same or a similar question again
    Slack->>Listener: message or app_mention event
    Listener->>Pipeline: run_deterministic_pipeline with text and deps
    Pipeline->>Pipeline: rts_search returns little or no new evidence
    Pipeline->>Store: _matching_approved_nodes keyword overlap against approved nodes
    Store-->>Pipeline: an approved decision node matches
    Pipeline-->>Listener: PipelineResult citing the approved brain node and its canvas id
    Listener->>Slack: say reply, citing company brain approved
    Slack->>User: cited answer, even with zero new Slack evidence retrieved
```

## Component table

| File | Responsibility |
|------|-----------------|
| `app.py` | Socket Mode Slack app entry point for local development. No public URL required. |
| `app_oauth.py` | OAuth-capable hosted mode with bot-token fallback, install flow, redirect handling. |
| `manifest.json` | App manifest: scopes, event subscriptions, interactivity, agent view suggested prompts. |
| `agent/pipeline.py` | The deterministic workflow router. Classifies intent, runs RTS search or history fallback, filters evidence, computes confidence tier and source mode, synthesizes decision/SOP/risk/commitment/action-item/change-digest/people-status/multiplayer-board/support-reply answers, stages brain and decision nodes. |
| `agent/agent.py` | LLM fallback agent (OpenAI Agents SDK) used only when the deterministic pipeline returns `None`. Connects Slack MCP when a user token is present. |
| `agent/deps.py` | `AgentDeps` dataclass: the per-turn runtime context (Slack client, user/channel/thread ids, tokens) threaded through the pipeline and tools. |
| `agent/brain_store.py` | `BrainStore`: disk-backed proposed, approved, and rejected company-brain nodes. Owns approve/reject/force_approve and the keyword-overlap match used for compounding-memory citations. |
| `agent/decision_store.py` | `DecisionStore`: disk-backed staged Decision Records, keyed by a shared id so button clicks survive process reloads. |
| `agent/persist.py` | Single JSON file read/write with a thread lock and atomic replace. Path resolved from `CORTEX_STORE_PATH` or `.data/cortex_store.json`. |
| `agent/canvas_md.py` | Normalizes Slack mrkdwn (`*bold*`, `<url\|label>`, `•` bullets) into standard Markdown before a Canvas write, so links and bold render correctly. |
| `agent/tools/rts_search.py` | `search_workspace_context`, `expand_thread`, `check_search_capabilities` tools for the LLM lane, wrapping `assistant.search.context` and `conversations.replies`. |
| `agent/tools/brain.py` | `list_company_brain`, `propose_brain_node` tools for the LLM lane; posts Approve/Reject buttons in-thread. |
| `agent/tools/decision_canvas.py` | `stage_decision_record` tool and the `DECISION_TEMPLATE` markdown shape shared with the deterministic pipeline. |
| `agent/tools/sop.py` | `draft_and_propose_sop` tool and the `SOP_TEMPLATE` markdown shape. |
| `agent/tools/emoji_reaction.py` | `add_emoji_reaction` tool used by the LLM lane to react while it works. |
| `listeners/events/app_mentioned.py` | Handles `@Cortex` mentions: tries the deterministic pipeline first, falls back to the LLM lane, shows a capabilities card on LLM failure. |
| `listeners/events/message.py` | Handles DMs and thread replies inside a conversation Cortex is already engaged in; same deterministic-first, LLM-fallback shape. |
| `listeners/events/reaction_added.py` | Reaction capture: `:brain:`, `:bookmark:`, `:bookmark_tabs:`, `:memo:`, `:pushpin:` on any message proposes a `fact` brain node with Approve/Reject buttons. |
| `listeners/events/app_home_opened.py` | Publishes the App Home view; sets Assistant-surface suggested prompts on the Messages tab. |
| `listeners/actions/decision_actions.py` | `write_decision_canvas`, `post_decision_summary`, `discard_decision`. Isolates the critical Canvas-write-and-brain-approve path from cosmetic UI cleanup so a cosmetic failure can never be reported as a write failure. |
| `listeners/actions/brain_actions.py` | `approve_brain_node`, `reject_brain_node`, `export_brain` (DMs a text export), `clear_brain` (soft-rejects all active nodes, auditable, not a delete). |
| `listeners/views/app_home_builder.py` | Builds the App Home workbench: stats, approved nodes grouped by type, pending approvals, open risks, open commitments, per-workflow suggested prompts, OAuth/model-key status, export/clear controls, privacy note. |
| `scripts/seed_demo.py` | Posts a scripted evidence trail (Gizmo decision thread, onboarding SOP thread, risk register) into a real channel via `chat.postMessage` so RTS and history fallback have real evidence to retrieve. |
| `scripts/clear_brain.py` | Resets local brain/decision state before a demo run. |

## Persistence model

Cortex persists local state in a single JSON file rather than an external database:

- **Decision drafts** (`agent/decision_store.py`): staged Decision Records keyed by id, TTL-pruned, recoverable from `brain_store` if the process reloads between staging and a button click.
- **Company brain nodes** (`agent/brain_store.py`): proposed, approved, and rejected nodes across five types (`decision`, `sop`, `fact`, `risk`, `commitment`). Approved nodes never expire by TTL; proposed and rejected nodes do.

Both stores read and write through `agent/persist.py`, which loads and saves one JSON document under a thread lock with an atomic file replace, at:

```text
<repo>/.data/cortex_store.json
```

Override the path with the `CORTEX_STORE_PATH` environment variable; this is how the test suite isolates its own store from a developer's local file. OAuth installation state used by `app_oauth.py` lives separately under `./data/installations` and `./data/states`.

## Privacy and permission posture

- **Query-scoped, not bulk.** RTS calls (`assistant.search.context`) are issued per question with a natural-language query, never as a workspace-wide export. History fallback is bounded to `conversations.history(limit=80)` plus replies on at most six threads, never a full channel dump.
- **Permission-aware.** RTS honors the calling token's own scopes: a user token searches what that user can see, an action token or bot token searches what the app's granted scopes allow. Cortex does not escalate its own access to answer a question.
- **No durable memory without a human.** Every proposed node (`decision`, `sop`, `fact`, `risk`, `commitment`) sits in `proposed` status until a human clicks Approve. The agent instructions in `agent/agent.py` explicitly forbid the LLM lane from claiming a Canvas or brain write completed before that click.
- **Auditable clear, not silent delete.** The App Home "Clear brain" control marks every active node `rejected` rather than deleting it, so a soft clear is reversible by node id and never destroys history quietly.
- **Retrieved content is not retained as a raw export.** Search results are used to synthesize the current answer and are not stored verbatim outside the staged Decision Record or brain node markdown that a human ultimately approves.
