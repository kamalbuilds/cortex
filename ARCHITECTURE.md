# Cortex (Ledger) architecture

Permission-native company brain agent for Slack. This document describes the actual runtime paths in the codebase: the deterministic pipeline that answers institutional questions, the LLM fallback lane for freeform questions, the human-approval write path to Slack Canvas, and the disk-backed persistence that makes the company brain compound across turns.

## Architecture diagram

```text
                              Slack workspace
   events: app_mention, message.im/mpim, reaction_added, app_home_opened
   interactivity: block_actions (Approve / Reject / Write Canvas clicks)
                                      ▼
         ┌────────────────────────────────────────────────────────┐
         │ Bolt listeners  (listeners/)                           │
         │                                                        │
         │ events/app_mentioned.py       events/message.py        │
         │ events/reaction_added.py     events/app_home_opened.py │
         │ actions/decision_actions.py  actions/brain_actions.py  │
         └────────────────────────────────────────────────────────┘
                                      ▼
    ┌──────────────────────────────────────────────────────────────────┐
    │ Deterministic pipeline  (agent/pipeline.py)                      │
    │ run_deterministic_pipeline() classifies the text:                │
    │ decision / SOP / risk / commitment / action items /              │
    │ change digest / people status / multiplayer board / brain status │
    └──────────────────────────────────────────────────────────────────┘
                     matched a workflow: continue below
     no match (returns None): see LLM agent fallback lane further down
                                      ▼
            ┌───────────────────┐        ┌────────────────────┐
            │ RTS search        │        │ channel / thread   │
            │ assistant.search. │        │ history fallback   │
            │ context           │        │ (bounded, deduped) │
            └───────────────────┘        └────────────────────┘
                                      ▼
       ┌────────────────────────────────────────────────────────────┐
       │ Evidence filter + gate  (agent/pipeline.py)                │
       │ drop the question itself, prior Cortex posts, dupes, short │
       │ noise; score decision/SOP/risk/commitment/action/change    │
       │ language; compute confidence tier + source-mode label      │
       └────────────────────────────────────────────────────────────┘
                                      ▼
       insufficient evidence                    substantive evidence
        ┌──────────────────────┐      ┌────────────────────────────┐
        │ Honesty gate:        │      │ Synthesizer:               │
        │ refuse to fabricate  │      │ decision / SOP / risk /    │
        │ (no rows, owners,    │      │ commitment / action item / │
        │ dates, or brain node │      │ change digest markdown,    │
        │ staged)              │      │ or cite an already-        │
        │                      │      │ approved brain node        │
        └──────────────────────┘      └────────────────────────────┘
                                      ▼
         ┌────────────────────────────────────────────────────────┐
         │ Slack reply: source mode + confidence tier + citations │
         │ Approve / Reject / Write Decision Canvas buttons       │
         │ (omitted when evidence was insufficient)               │
         └────────────────────────────────────────────────────────┘

        LLM agent fallback lane: runs only when the deterministic
             pipeline above returns None (a freeform question)
  ┌──────────────────────────────────────────────────────────────────────┐
  │ agent/agent.py: OpenAI Agents SDK, model via OpenRouter              │
  │ tools: search_workspace_context, expand_thread,                      │
  │ list_company_brain, propose_brain_node, draft_and_propose_sop,       │
  │ stage_decision_record, add_emoji_reaction, check_search_capabilities │
  │ optional Slack MCP (mcp.slack.com/mcp) when user_token is present    │
  └──────────────────────────────────────────────────────────────────────┘
                                      ▼
                 success: streamed Slack reply (say_stream)
       exception: static capabilities card (build_capabilities_card)

        ------------------------------------------------------------

      ┌──────────────────────────────────────────────────────────────┐
      │ Disk-backed stores  (agent/persist.py)                       │
      │ agent/decision_store.py: staged Decision Records             │
      │ agent/brain_store.py: proposed / approved / rejected nodes   │
      │ .data/cortex_store.json  (override: CORTEX_STORE_PATH)       │
      └──────────────────────────────────────────────────────────────┘
                                      ▼
     ┌────────────────────────────────────────────────────────────────┐
     │ Human clicks a button  (listeners/actions/*.py)                │
     │ write_decision_canvas | approve_brain_node | reject_brain_node │
     └────────────────────────────────────────────────────────────────┘
                                      ▼
       ┌────────────────────────────────────────────────────────────┐
       │ conversations.canvases.create  (fallback: canvases.create) │
       │ on Canvas API failure: durable chat.postMessage fallback,  │
       │ never a silent loss of the record                          │
       └────────────────────────────────────────────────────────────┘
                                      ▼
    ┌─────────────────────────────────────────────────────────────────┐
    │ brain_store.approve / force_approve  ->  node status = approved │
    │ App Home rebuilt (views_publish): Approved count increments     │
    │ next matching question cites this node as "approved brain"      │
    │ even with zero new Slack evidence retrieved                     │
    └─────────────────────────────────────────────────────────────────┘
```

## Component table

| File | Responsibility |
|------|-----------------|
| `app.py` | Socket Mode Slack app entry point for local development. No public URL required. |
| `app_oauth.py` | OAuth-capable hosted mode with bot-token fallback, install flow, redirect handling. |
| `manifest.json` | App manifest: scopes, event subscriptions, interactivity, agent view suggested prompts. |
| `agent/pipeline.py` | The deterministic workflow router. Classifies intent, runs RTS search or history fallback, filters evidence, computes confidence tier and source mode, synthesizes decision/SOP/risk/commitment/action-item/change-digest/people-status/multiplayer-board answers, stages brain and decision nodes. |
| `agent/agent.py` | LLM fallback agent (OpenAI Agents SDK) used only when the deterministic pipeline returns `None`. Connects Slack MCP when a user token is present. |
| `agent/deps.py` | `AgentDeps` dataclass: the per-turn runtime context (Slack client, user/channel/thread ids, tokens) threaded through the pipeline and tools. |
| `agent/brain_store.py` | `BrainStore`: disk-backed proposed, approved, and rejected company-brain nodes. Owns approve/reject/force_approve and the keyword-overlap match used for compounding-memory citations. |
| `agent/decision_store.py` | `DecisionStore`: disk-backed staged Decision Records, keyed by a shared id so button clicks survive process reloads. |
| `agent/persist.py` | Single JSON file read/write with a thread lock and atomic replace. Path resolved from `CORTEX_STORE_PATH` or `.data/cortex_store.json`. |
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

## Request and approval sequence

1. A user @mentions Cortex, DMs it, or replies in a thread Cortex is already in. The Bolt listener (`app_mentioned.py` or `message.py`) builds `AgentDeps` from the event and context, including `user_token` (OAuth) or `action_token` (Assistant surface) when present.
2. `run_deterministic_pipeline(text, deps)` classifies the text against ordered intent checks (`is_brain_status_query`, `is_people_status_query`, `is_risk_register_query`, `is_commitment_tracker_query`, `is_action_item_query`, `is_change_digest_query`, `is_multiplayer_build_query`, `is_decision_query`, `is_sop_query`). If none match, it returns `None` and the listener falls through to the LLM agent lane (`agent/agent.py`).
3. For a matched workflow, the pipeline calls `rts_search()`, which prefers `assistant.search.context` with a user or action token and falls back to `history_fallback()` (a bounded `conversations.history` scan plus `conversations.replies` on the top hits) when no token is available or RTS returns nothing.
4. `filter_evidence()` drops the user's own question, previous Cortex system posts, empty or short messages, and near-duplicates, then scores the remainder against workflow-specific keyword sets.
5. `_evidence_tier()` and `_source_mode()` compute confidence and source label strictly from what survived filtering, never from the question text. `_matching_approved_nodes()` separately checks whether an already-approved brain node answers the question even if fresh retrieval came back empty.
6. The pipeline synthesizes a reply: an honest "insufficient evidence" message with no action buttons, or a structured answer (Decision Record, SOP, risk table, commitment table, action item table, or change digest) with Approve/Reject or Write-Decision-Canvas buttons, and stages a corresponding node in `decision_store` and/or `brain_store`.
7. The Bolt listener posts the reply via `say()`. Conversation history is recorded in the in-memory `conversation_store` for thread continuity.
8. When a human clicks a button, `listeners/actions/decision_actions.py` or `brain_actions.py` acknowledges the interaction, calls `conversations.canvases.create` (falling back to the generic `canvases.create`, then to a durable `chat.postMessage` if the Canvas API itself is unavailable), and marks the corresponding store entry `approved`.
9. `App Home` is rebuilt from `brain_store.stats()` and `list_nodes()` the next time it is opened, showing the incremented Approved count and the new node under its type.
10. The next matching question hits `_matching_approved_nodes()` in step 5 above and answers from `approved brain` memory, citing the node and its Canvas id, even with zero new Slack evidence retrieved. This is the compounding-memory loop.

## Data flow inside a single answer

```
user text
  -> cleaned_text (mention markup stripped)
  -> intent classifier (regex/keyword heuristics, no LLM call)
  -> evidence source: RTS messages | history-fallback messages | approved brain node
  -> filter_evidence(): noise removal + keyword scoring + de-dupe
  -> _evidence_tier() + _source_mode(): confidence and provenance from evidence only
  -> synthesize_*(): markdown body (Decision/SOP/risk/commitment/action/digest template)
  -> Slack blocks: section + actions (buttons) + context (mode/confidence/id)
```

## Evidence gate and confidence logic

The gate is the differentiator, so it is deliberately simple and auditable rather than model-driven:

- **`insufficient`**: no substantive (20+ character) evidence survived filtering, and no approved brain node matches the question. The pipeline returns a refusal message and stages nothing. No decision node, no SOP node, no buttons.
- **`low`**: substantive evidence exists but none of it contains the workflow's strong-language pattern (for example `_DECISION_STRONG_RE` for decisions, `_RISK_STRONG_RE` for risks).
- **`medium`**: exactly one substantive message matches the strong-language pattern.
- **`high`**: two or more substantive messages match, or an approved brain node directly answers the question.

Source mode is a separate axis from confidence: `RTS live` when any retrieved message came from `assistant.search.context`, `approved brain` when the answer is backed by an approved node with zero fresh evidence, otherwise `channel-history fallback`. Both labels are rendered on every deterministic answer so a reader always knows where the answer came from, not just how confident it is.

The canned Gizmo decision branch in `synthesize_decision_answer` only fires when the retrieved evidence blob contains both "gizmo" and decision/kill language, never on the user's question alone. Asking about a project that was never discussed and never seeded produces the `insufficient` path regardless of how the question is phrased.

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
