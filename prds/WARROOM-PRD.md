# War Room: PRD

## 1. Pitch and tracks

War Room is an AI incident commander that lives inside Slack. When an alert fires, or a human types `/incident`, it opens a dedicated incident channel, pulls cited "what did we do last time" evidence from Slack Real-Time Search, drafts a live runbook Canvas and a customer status Canvas, and coordinates every paging/status/close action through a human confirm button. It never posts externally or closes an incident without a human tap, and it never states a fix without a citation.

Target tracks: New Slack Agent (primary), Best Technological Implementation, Most Innovative.

This is a separate submission from Cortex. Cortex is institutional chat memory (decisions, SOPs, risk registers, reconstructed after the fact). War Room is a live, autonomous incident operator acting in real time while an incident is open, with irreversible actions gated behind human approval.

## 2. Problem

Incident response inside a Slack-first company is chaotic in three predictable ways:

- **On-call engineer**, 2am, alert fires: has to manually create a channel, invite people, and reconstruct "have we seen this error before" by grepping old channels or asking in `#eng`. The fix that worked six weeks ago is buried in a thread nobody can find under pressure.
- **Incident commander**: spends the first 10 minutes on coordination overhead (who's paged, what's the channel, what's the current theory) instead of triage. Status updates to stakeholders and customers are drafted from scratch every time, inconsistent in tone and often wrong on impact scope.
- **Support lead**: has no reliable, timestamped record of what was said publicly and when, so post-incident "what did we tell customers" audits are guesswork, and the retro doc is written from memory two days later when details have decayed.

The shared failure: tribal knowledge about past incidents does not compound. Every incident is triaged from a blank slate even though the workspace already contains the answer.

## 3. The winning loop

- **Exact user**: the on-call engineer who gets paged, and the incident commander who runs the channel.
- **10-second action**: type `/incident payment-api 500s spiking` (or an alert webhook fires automatically). War Room replies in under 10 seconds with a live incident channel link, already populated with the top 3 cited similar past incidents and a draft runbook.
- **Return trigger**: the next alert. Once an on-call engineer sees War Room correctly surface "this looks like INC-042 from March, here's the exact fix with a link," they will run `/incident` again instead of grepping Slack manually. Increasing incident volume, not decreasing it, is what drives repeat usage of an incident tool, so the loop is durable.
- **Share/invite trigger**: the incident channel itself is the share mechanism. War Room auto-invites the on-call rotation and any responders named in similar past incidents ("Priya fixed this last time"), and the customer status Canvas is visible to anyone added to the channel, including support leads who were not paged but want to watch. Each incident channel is also a advertisement of the tool to everyone pulled into it.
- **Proof artifact a judge can verify in under 90 seconds**: open the seeded `#inc-2026-payment-api` channel, see the RTS-cited "similar past incident" block with real permalinks, click the pending confirm button on the PagerDuty page action, approve it, and watch the status Canvas update live. All in one channel, no hidden state.
- **The one technical primitive used deeply**: Slack Real-Time Search (`assistant.search.context`) repurposed as an incident-similarity engine. Cortex uses RTS to answer "why did we decide X." War Room uses the identical primitive to answer "has this exact failure signature happened before, and what fixed it," queried the instant an incident opens, not after a human types a question. This is the same API surface, a genuinely different use: proactive real-time retrieval driving an autonomous action loop instead of reactive Q&A.
- **Kill list (explicitly not building)**:
  - No custom anomaly-detection or metrics-alerting engine. War Room consumes alerts, it does not generate them (Datadog/PagerDuty/webhook already do that job well).
  - No freeform chat "ask me anything about incidents" mode. Every War Room message is either evidence-with-citation or an action-with-confirm button, never open-ended chit-chat that could hallucinate.
  - No auto-paging without confirmation, ever, even for "obviously severity 1" alerts. The demo win is trust, not speed at the cost of trust.
  - No multi-tenant SaaS layer, billing, or admin console. Single-workspace MVP.
  - No mobile app or non-Slack surface. If it is not a Slack surface (channel, Canvas, App Home, Block Kit, slash command), it is out of scope.

## 4. Core features (MVP-first)

1. **Alert/`/incident` intake**: a `POST /incident/webhook` endpoint accepts a generic alert payload (severity, service, summary, source) from Datadog/any monitor, and a `/incident <free text>` slash command accepts a human-typed report. Both normalize into the same `IncidentDraft` shape and enter the same pipeline.
2. **Incident channel creation**: `conversations_create` a channel named `inc-YYYY-MM-DD-<service>-<slug>`, `conversations_setTopic` with a one-line status, `conversations_invite` the on-call rotation (from a static on-call roster or PagerDuty schedule) plus any humans named as responders in similar past incidents.
3. **RTS similar-incident retrieval with citations**: on channel creation, immediately call `assistant.search.context` (same call shape as `agent/pipeline.py::rts_search`) with the incident summary as query, filtered to messages, across public/private/mpim/im per scope. Rank hits by keyword overlap with the current alert's service/error signature (reusing the `_evidence_bullets` / `_dedupe_messages` pattern), and post the top 3 with real permalinks. Zero hits means an honest "no matching past incident found" message, never a fabricated one, per the Cortex evidence gate pattern (see Architecture).
4. **Live runbook Canvas**: a per-incident Canvas seeded from the matched past incident's resolution steps (if any) plus a blank timeline. Every responder message tagged with an "add to runbook" shortcut appends a bullet with a permalink, so the Canvas grows as the incident is worked instead of being reconstructed afterward.
5. **Customer status Canvas**: a separate, support-facing Canvas with a plain-language impact statement, current status (`investigating` / `identified` / `monitoring` / `resolved`), and a timestamped update log. Every edit requires a human confirm tap before it is marked "ready to publish externally"; War Room drafts, a human approves.
6. **MCP actions with human confirm**: three MCP-backed actions, each rendered as a Block Kit button with a confirmation dialog before firing: page an additional responder (PagerDuty MCP), open/link a tracking issue (GitHub MCP), and post/update the public status page (status-page MCP or a self-hosted stand-in, see section 7). No MCP call ever fires from a bare LLM decision; every call requires the human tap.
7. **Incident timeline**: an auto-maintained, append-only log (channel messages plus tagged runbook additions plus every confirmed action) rendered both in-channel via a pinned message and in the runbook Canvas, timestamped in the channel's own timezone.
8. **Post-incident review doc**: on `/incident resolve`, War Room compiles the timeline, the runbook Canvas, and the customer status Canvas into a single retro Canvas with sections for root cause, timeline, what worked, action items (reusing the Cortex action-item extraction pattern from `agent/pipeline.py::synthesize_action_items`), and links back to the original incident channel, written into the brain store as a `node_type="incident"` record so the next similar alert finds it via RTS.

## 5. Slack-native surface map

| Slack surface | Real capability used |
|---|---|
| Real-Time Search (`assistant.search.context`) | Similar-past-incident retrieval, queried automatically on incident open, not only on user question |
| Canvas (`conversations.canvases.create` / edit) | Live runbook, customer status doc, post-incident retro doc; one Canvas per artifact, each independently editable and pinned |
| App Home | "Active incidents" board: every open incident with severity, age, current owner, one-tap jump-to-channel; closed incidents roll into a searchable history list |
| Block Kit confirm buttons + `confirm` dialogs | Every irreversible action (page someone, post to status page, close incident) requires a tap plus a native Slack confirmation dialog before the handler fires |
| Slash command `/incident` | Human-initiated incident open, and `/incident resolve` / `/incident update` for lifecycle transitions |
| Incoming webhook + Events API | Alert intake from external monitors (Datadog, generic webhook), and `reaction_added` for "pin this message to the runbook" (:pushpin: on any message auto-appends it to the runbook Canvas, same shortcut pattern as Cortex's :brain: reaction capture) |
| MCP servers | PagerDuty (page/ack), GitHub (issue create/link), status page (post/update public incident). Each MCP tool call is proposed by the agent then gated behind a Block Kit confirm button, never auto-fired |

## 6. Architecture

### What is reused verbatim from Cortex (the proven spine)

- **Deterministic evidence gate**: `agent/pipeline.py::_evidence_tier`, `_source_mode`, `filter_evidence`, `_dedupe_messages`. War Room reuses this exact tier logic (`insufficient` / `low` / `medium` / `high`, computed only from retrieved evidence, never from the query) to score "how confident are we that this is the same incident as before." A `_INCIDENT_STRONG_RE` pattern (root cause / resolved / rollback / hotfix language) slots into the same `_evidence_tier(messages, strong_re)` signature Cortex already uses for decision/SOP/risk tiers.
- **RTS search call shape**: `agent/tools/rts_search.py::search_workspace_context` and `agent/pipeline.py::rts_search` (the `assistant.search.context` params, user-token-preferred/action-token-fallback client selection, `history_fallback` when RTS is unavailable). War Room calls this unmodified with an incident-signature query instead of a decision question.
- **Human-in-the-loop approval pattern**: `listeners/actions/decision_actions.py` and `listeners/actions/brain_actions.py` (`handle_write_decision_canvas`, `handle_approve_brain_node`, the `_replace_actions` block-swap-on-click pattern, `_ephemeral` error surfacing). War Room's MCP action buttons (`page_responder`, `post_status_update`, `resolve_incident`) are new action handlers built on this same Bolt action-handler shape: ack, confirm dialog, execute, replace the action block with a "done, by whom, when" context line.
- **Canvas write path**: `listeners/actions/decision_actions.py::_create_canvas` (channel-scoped `conversations.canvases.create` with generic `canvases.create` fallback) and `agent/canvas_md.py::to_canvas_markdown` (Slack mrkdwn to standard Markdown normalization). War Room's runbook, status, and retro Canvases all go through this unchanged function.
- **Brain store as compounding memory**: `agent/brain_store.py` pattern (approved/proposed nodes, `list_nodes`, keyword-overlap matching via `_matching_approved_nodes`/`_tokenize_for_match`). War Room adds a new `node_type="incident"` so every resolved incident becomes a matchable node for the next RTS-similarity pass, giving the same "compounding memory" story Cortex has, but for operational incidents instead of decisions/SOPs.
- **OAuth scopes and manifest shape**: `manifest.json` scope list (`search:read.*`, `channels:history`, `canvases:read/write`, `chat:write`) is the baseline; War Room's manifest adds `channels:manage` (create incident channels), `chat:write.public`, `incoming-webhook`, and `commands` for `/incident`.

### What is new

- **Incident state machine**: `open -> investigating -> identified -> monitoring -> resolved`, persisted per-channel (SQLite, same storage tier as `agent/decision_store.py` and `agent/brain_store.py`), driving which action buttons are legal at each state (cannot "resolve" from `open` without at least one runbook entry, for example).
- **MCP action layer**: a thin `agent/tools/mcp_actions.py` wrapping real MCP client calls to PagerDuty, GitHub, and the status page server, each exposed as a `function_tool` the agent can propose but never execute directly, mirroring how `agents.function_tool` is used in `agent/tools/rts_search.py`, except every result of these three tools returns a "proposed, awaiting confirm" envelope instead of executing.
- **Alert webhook intake**: a new Flask/Bolt route (`app.py` already exposes a Flask app; add `POST /incident/webhook`) that verifies a shared secret, normalizes the alert payload, and calls the same incident-open pipeline the `/incident` slash command uses.

### Component list

- `app.py` / `app_oauth.py` (reused, extended with the webhook route)
- `agent/incident_pipeline.py` (new, mirrors `agent/pipeline.py` shape: intake -> RTS similarity -> evidence tier -> Canvas draft -> Block Kit response)
- `agent/tools/mcp_actions.py` (new, MCP-backed function tools with confirm-gated execution)
- `agent/incident_store.py` (new, incident state machine + timeline, same storage pattern as `decision_store.py`)
- `listeners/actions/incident_actions.py` (new, confirm-button handlers: page, post-status, resolve)
- `listeners/commands/incident_command.py` (new, `/incident` slash command)
- reused: `agent/tools/rts_search.py`, `agent/canvas_md.py`, `agent/pipeline.py` evidence-gate functions, `agent/brain_store.py`

### Request/confirm sequence

```
Alert / /incident
       |
       v
+-------------------+
| incident_pipeline |---- RTS search (assistant.search.context) ----> cited past incidents
+-------------------+
       |
       v
conversations_create (inc-... channel)
       |
       v
Post: cited similar incidents + draft runbook Canvas + status Canvas
       |
       v
Responder clicks "Page on-call SRE" (MCP: PagerDuty)
       |
       v
+------------------+      Block Kit confirm dialog      +------------------+
| Agent proposes   | -----------------------------------> | Human approves  |
| MCP action       |                                       | (tap Confirm)  |
+------------------+                                       +------------------+
                                                                   |
                                                                   v
                                                     mcp_actions.page_responder()
                                                     executes real PagerDuty call
                                                                   |
                                                                   v
                                                     Action block replaced:
                                                     "Paged @sre-oncall by @ic, 03:14"
                                                                   |
                                                                   v
                                                     Timeline + Canvas append (real permalink)
```

### ASCII architecture diagram

```
+------------------------------------------------------------------------+
|                              Slack workspace                           |
|                                                                          |
|  /incident  --+        alert webhook  --+                              |
|               |                          |                              |
|               v                          v                              |
|         +-----------------------------------------+                    |
|         |     agent/incident_pipeline.py (new)     |                    |
|         |  intake -> normalize -> IncidentDraft     |                    |
|         +-----------------------------------------+                    |
|                       |                                                 |
|                       v                                                 |
|   +-----------------------------+     +--------------------------+     |
|   | agent/tools/rts_search.py   |     | agent/pipeline.py         |     |
|   | (reused, unmodified)        |---->| evidence gate: tier/mode  |     |
|   | assistant.search.context    |     | (reused, unmodified)      |     |
|   +-----------------------------+     +--------------------------+     |
|                       |                                                 |
|                       v                                                 |
|         +-----------------------------------------+                    |
|         |     conversations_create (inc-<svc>)      |                    |
|         |     conversations_invite (on-call roster)  |                    |
|         +-----------------------------------------+                    |
|                       |                                                 |
|                       v                                                 |
|   +----------------+  +----------------+  +--------------------------+  |
|   | Runbook Canvas |  | Status Canvas  |  | App Home: active board  |  |
|   | (canvas_md.py, |  | (canvas_md.py, |  | (all open incidents)    |  |
|   | reused)        |  | reused)        |  +--------------------------+  |
|   +----------------+  +----------------+                                |
|                       |                                                 |
|                       v                                                 |
|         +-----------------------------------------+                    |
|         | listeners/actions/incident_actions.py     |                    |
|         | (new, same handler shape as               |                    |
|         |  decision_actions.py / brain_actions.py)  |                    |
|         +-----------------------------------------+                    |
|                       |                                                 |
|             Block Kit confirm dialog (human tap required)              |
|                       |                                                 |
|                       v                                                 |
|         +-----------------------------------------+                    |
|         |   agent/tools/mcp_actions.py (new)        |                    |
|         |   MCP: PagerDuty | GitHub | status page   |                    |
|         +-----------------------------------------+                    |
|                       |                                                 |
|                       v                                                 |
|         agent/incident_store.py (new): timeline + state machine         |
|                       |                                                 |
|                       v                                                 |
|         retro Canvas -> agent/brain_store.py node_type="incident"      |
|         (compounding memory: next RTS pass finds this one)             |
+------------------------------------------------------------------------+
```

## 7. MVP scope and build plan

Real, no mocks: the webhook intake accepts a genuinely real HTTP POST (test it with a real `curl` against a real deployed endpoint, or a real Datadog webhook pointed at a tunnel). PagerDuty and GitHub integrations use real MCP servers against real (free-tier or trial) PagerDuty/GitHub accounts, not stubbed responses. The status page action posts to a real self-hosted status page instance (e.g. a small self-hosted status-page server) rather than a placeholder JSON blob, since a real public status-page SaaS trial account is a reasonable substitute if time allows. What is legitimately seeded rather than "faked": a small set of past-incident Slack messages posted into the workspace ahead of the demo (5 to 8 realistic incident threads with resolutions), exactly the way Cortex's own demo seeds decision/SOP history, so RTS has something real to retrieve. Seeded content is real Slack messages, retrieved through the real RTS API, not a hardcoded lookup table.

Day-by-day (assume a five-day build window):

- **Day 1**: incident state machine (`agent/incident_store.py`), `/incident` slash command, `conversations_create` + invite flow, port the evidence-gate functions from `agent/pipeline.py` into `agent/incident_pipeline.py` with an incident-specific strong-language regex. Verify: type `/incident test`, confirm a real channel is created and the on-call roster is invited.
- **Day 2**: RTS similarity search wired into incident open, evidence-gated "similar past incidents" post with real permalinks, runbook Canvas creation via the reused `_create_canvas`/`to_canvas_markdown` path. Verify: seed 5 to 8 realistic past-incident threads, open a new incident with matching keywords, confirm cited hits with working permalinks appear, and confirm an empty-match case posts the honest "no matching past incident" message instead of fabricating one.
- **Day 3**: alert webhook intake route, customer status Canvas, `:pushpin:` reaction-to-runbook shortcut (mirrors Cortex's `:brain:` reaction capture pattern), App Home active-incidents board. Verify: real `curl` POST to the webhook opens a real channel end to end; pin a message and confirm it lands in the runbook Canvas.
- **Day 4**: MCP action layer (PagerDuty, GitHub, status page) with confirm-button gating, incident timeline, `/incident resolve` transition and legality checks in the state machine. Verify: click "Page on-call," confirm the dialog, confirm a real PagerDuty incident/ack appears in the PagerDuty account; click resolve before any runbook entry exists and confirm the state machine blocks it.
- **Day 5**: post-incident retro Canvas generation (timeline + runbook + status history + extracted action items), write-back into `agent/brain_store.py` as `node_type="incident"`, full demo dry run, README/manifest polish, second full click-through to catch any silent-catch or unbounded-history regressions per the frontend integration verification checklist.

## 8. 90-second demo script

1. (0:00-0:10) A real Datadog-style webhook fires (`curl` against the live endpoint) reporting `payment-api 500s spiking`. War Room creates `#inc-2026-07-14-payment-api-500s` and invites the seeded on-call rotation.
2. (0:10-0:30) In-channel, War Room posts the top 2 cited similar past incidents pulled live via RTS (`assistant.search.context`), each with a real permalink to the seeded incident thread, plus a draft runbook Canvas pre-filled with the prior fix's steps. Confidence tier and source mode are shown inline (`high, root-cause language present in retrieved evidence`), same evidence-gate presentation Cortex uses.
3. (0:30-0:50) Incident commander clicks "Page on-call SRE." A native Slack confirm dialog appears. Commander taps Confirm. The action block updates to "Paged @sre-oncall via PagerDuty, 03:14" and a real PagerDuty incident opens (shown on a second screen/tab as proof).
4. (0:50-1:10) Commander opens the customer status Canvas, taps "Draft update," War Room fills in a plain-language impact statement citing the confirmed root cause; commander edits one line and taps "Confirm publish." Status page updates live (shown on the real self-hosted status page).
5. (1:10-1:25) Commander runs `/incident resolve`. State machine requires the runbook to be non-empty (it is), transitions to resolved, and War Room generates the retro Canvas: full timeline, root cause, action items with owners, links back to the incident channel.
6. (1:25-1:30) Cut to App Home: the incident now shows in "Resolved" history, and a fresh `/incident` typed with a similar description would immediately surface this one, proving the compounding-memory loop closes.

## 9. Differentiation

**Vs Cortex**: Cortex answers questions about the past on demand (why did we decide X, what's the SOP), triggered by a human asking. War Room acts continuously and autonomously for the duration of an open incident, triggered by an alert or a slash command, coordinating multiple humans and multiple external systems in real time, with every irreversible step gated behind a confirm tap. Cortex's output is a citation-backed answer; War Room's output is a running incident with live state, and its "memory" (the retro Canvas feeding the brain store) is a byproduct of doing the operational work, not the product itself.

**Vs a generic IT helpdesk bot**: a helpdesk bot triages individual tickets and answers FAQ-style questions one at a time. War Room stands up a coordinated multi-person incident workspace (channel, two Canvases, App Home board, timeline) as a single unit of work, integrates with the real on-call/paging/status-page stack via MCP instead of just answering questions about it, and its differentiator is the confirm-gated action layer, not conversational quality. A helpdesk bot that can only chat has no action surface; War Room's entire value is the actions it is trusted to propose and a human is willing to approve, quickly, under pressure.

## 10. Data/seed plan, risks, mitigations

**Seed data**: 5 to 8 real Slack message threads posted into the workspace before the demo, describing realistic past incidents (service name, symptom, root cause, fix, resolver) written as normal Slack messages, not injected as a database fixture. This mirrors exactly how the Cortex demo seeds Gizmo/onboarding history, retrieved live through the real RTS API rather than through a lookup table, so the "similar incident" feature is provably real at query time.

**External endpoints**: a real PagerDuty account (free trial tier is sufficient for a demo API key and one service) via its MCP server; a real GitHub repo via the GitHub MCP server for issue creation; a real self-hosted status-page instance (or a real trial account on a status-page SaaS) as the target of the "post status update" action. None of these three are mocked; if a given trial account cannot be provisioned in time, the fallback is a real self-hosted equivalent (a small open-source status-page server, a local PagerDuty-compatible webhook receiver) rather than a hardcoded fake response.

**Risks and mitigations**:
- *RTS returns nothing on a fresh/small workspace*: mitigated by the same evidence gate Cortex already has: an honest "no matching past incident" message, never a fabricated one, and a seeded history sized so at least a few queries hit real matches during the demo.
- *MCP server rate limits or trial-account friction mid-demo*: mitigate by rehearsing the exact demo query against the live PagerDuty/GitHub/status-page accounts at least once per day during the build window, and by keeping a second, pre-warmed trial account as a fallback.
- *Confirm-gate friction slows the demo down*: this is deliberate and load-bearing for the "never acts silently" story; the mitigation is rehearsal, not removing the gate.
- *Channel-creation rate limits under `conversations_create` if the demo is re-run repeatedly*: mitigate by archiving demo incident channels between rehearsals and keeping a channel-naming scheme (`inc-YYYY-MM-DD-HHmm-<service>`) that avoids name collisions.
- *getLogs/history-style unbounded scans on a large workspace*: the RTS similarity search is already limit-bounded (`limit: 15` in `assistant.search.context`, same as Cortex), and the on-call-user activity scan pattern from `agent/pipeline.py::_scan_user_activity` (bounded channel history scans) is the template for any additional Slack-native lookups added later, so no unbounded `conversations_history` calls are introduced.
