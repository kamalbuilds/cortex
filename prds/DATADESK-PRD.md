# Data Desk: Trustworthy Natural-Language Analytics for Slack

## 1. One-line pitch and target tracks

Data Desk is a Slack agent that answers business-metric questions in plain English by writing real SQL against a live warehouse, showing the exact query and row counts it ran, and refusing to answer when the schema cannot support the question. It never invents a number.

Target tracks: Most Innovative, Best Technological Implementation, New Slack Agent.

This is a separate submission from Cortex (the company-brain agent in this same repo). Data Desk shares Cortex's evidence-gate discipline and Canvas-approval pattern but points them at structured warehouse data instead of unstructured chat history.

## 2. Problem

Every data question in a growing company follows the same broken loop: someone asks "what was Edge revenue last week vs the week before?" in Slack, a founder or PM pastes a number from memory or an old dashboard screenshot, someone else asks "where did that come from," and the thread dies without an answer anyone can check. The person who actually knows how to query the warehouse is busy, so the number that ships is whichever one got said most confidently, not whichever one is correct.

Who feels this:

- **Ops and finance leads** who need a number now, not after a Jira ticket to the data team resolves in three days.
- **Founders and PMs** in weekly review threads who ask "how are we tracking against X" and get a vibe instead of a figure.
- **The on-call analyst or eng lead** who becomes the involuntary human API for "can you just check the database," derailing their day for a one-line SELECT.
- **Anyone downstream of a pasted number** (board decks, investor updates, standups) who inherits an unverifiable claim and has no way to audit it later.

The failure mode is not "no analytics tool exists." It is that the analytics tool lives in a different tab than the conversation, so people route around it with guesses, and guesses that sound confident get treated as facts.

## 3. The winning loop

- **Exact user:** an ops lead, PM, or founder sitting in a Slack channel who needs one number to settle a conversation right now, not a dashboard tour.
- **10-second action:** `@Data Desk what was Edge revenue last week vs the week before?` typed directly in the channel where the question already came up. No context switch, no login to a BI tool.
- **Return trigger:** the same person (or a teammate in the same thread) asks a follow-up metric question minutes later, because the first answer was fast and checkable, so the channel starts routing every "what's the number on X" question to the agent instead of to a person.
- **Share/invite trigger:** the verified answer, complete with the SQL and a chart, gets pointed at with "see the pinned Canvas" in the next standup or exec update; a teammate in a different channel sees that and adds the agent there too because they want the same audit trail for their own numbers.
- **Proof artifact a judge verifies in under 90 seconds:** a real number in a Block Kit table, with a "Show SQL" affordance revealing the exact SELECT statement, the row count it scanned, and the tables/columns it touched, backed by a database the judge can independently query. A judge can copy that SQL and run it themselves against the seeded warehouse and get the identical number.
- **The one technical primitive used deeply:** natural language to SQL to verified, cited execution against a real warehouse, with a hard refusal path when the schema cannot answer the question. Everything else (charts, Canvas, App Home) is in service of making that primitive trustworthy and reusable in Slack, not a separate feature to spread thin.
- **Kill list (what Data Desk explicitly does NOT do, so the wedge stays sharp):**
  - No write access to the warehouse, ever. Read-only role, hard-enforced at the connection layer, not just prompted against.
  - No general-purpose chatbot behavior, no small talk, no unrelated Q&A. If it isn't a data question, it says so and stops.
  - No multi-warehouse federation, no BI-tool replacement (no drag-and-drop dashboard builder), no scheduled/recurring reports in MVP.
  - No natural-language DDL, no schema migrations, no "fix my data" requests.
  - No answering from memory or from a prior similar question's cached number when the current question's filters differ. Every displayed number is re-derived from a fresh, shown query.

## 4. Core features (MVP-first)

1. **NL to SQL with schema grounding.** The live table/column list (names, types, short descriptions) for the connected dataset is injected into every prompt so the model can only reference columns that actually exist. No hallucinated column names reach the SQL layer because generation is grounded in the introspected schema, checked again at validation time (see guardrail below).
2. **Safe read-only execution.** Every generated query runs through a guardrail layer before touching the database: statement must start with `SELECT` (or `WITH ... SELECT`), no `INSERT`/`UPDATE`/`DELETE`/`DROP`/`ALTER`/`;`-stacked statements, a `LIMIT` is injected if missing, a query timeout and row cap are enforced, and the DB connection itself uses a read-only role/user so even a guardrail bug cannot mutate data.
3. **Result verification (the trust core).** Every answer shows: the exact SQL executed, the row count returned, which tables/columns were used, and any assumptions the model made resolving ambiguous phrasing ("last week" resolved to specific calendar dates, "revenue" resolved to a specific column/aggregation). This is Data Desk's equivalent of Cortex's evidence gate: no number ships without the receipt that proves where it came from.
4. **Block Kit result table.** The query result renders as a real Slack table (Block Kit `table` block where available, falling back to a monospace `section` table), not a screenshot, not a wall of text.
5. **Chart image upload.** For time-series or comparison results, Data Desk renders a chart (matplotlib/plotly to PNG) and uploads it via `files.upload`/`files.completeUploadExternal` inline in the same response, so the visual and the verified number sit in the same message.
6. **Save-as-Canvas with the query.** A confirm button ("Save to Canvas") writes the question, the SQL, the result table, the chart, and a timestamp into a Slack Canvas, so the channel has one durable, re-runnable, auditable artifact instead of a number that scrolls off screen. This directly reuses Cortex's human-approval-before-durable-write pattern and Canvas creation path.
7. **Refuse when unanswerable.** If the question requires a column/table that does not exist in the connected schema (or the connected dataset genuinely does not cover the topic), Data Desk says so explicitly, names the tables it does have, and suggests the nearest answerable question. It never approximates by substituting a similar-sounding column.
8. **Per-channel dataset scoping.** Each channel (or workspace, for MVP simplicity with a stretch to per-channel) is bound to exactly one connected dataset via `/datadesk connect`, so a question always resolves against a known, intentional schema rather than an ambiguous global namespace.

## 5. Slack-native surface

| Slack surface | How Data Desk uses it |
|---|---|
| Slash command | `/datadesk ask <question>`, `/datadesk connect <dataset>`, `/datadesk schema` (list current tables/columns) |
| @mention / Assistant thread | `@Data Desk what was Edge revenue last week vs the week before?` in any channel the app is added to, matching Cortex's app_mention + assistant surface |
| Block Kit table | Query results render as native Slack tables inside the response message, with a collapsible "Show SQL" section block |
| Chart image via file upload | Time-series/comparison answers include a PNG chart uploaded through the Slack Files API in the same message thread |
| Canvas | "Save to Canvas" button persists question + SQL + result + chart + timestamp; a per-channel "Saved Queries" Canvas accumulates a running, re-runnable audit log |
| App Home | Lists connected dataset(s), recent saved queries, and a "Try asking" suggested-prompts panel, mirroring Cortex's App Home workbench pattern |
| Confirm buttons | Before running a query estimated to scan above a row/time threshold, Data Desk posts a confirm prompt ("This will scan ~2.1M rows, proceed?") with Approve/Cancel buttons rather than running silently |

## 6. Architecture

Component list:

- **Slack Bolt app** (same runtime pattern as Cortex: `slack-bolt`, Socket Mode or HTTP, `app_mention`/slash-command listeners, action listeners for buttons).
- **NL-to-SQL agent** using the OpenAI Agents SDK wired to OpenRouter (same `set_default_openai_client` + `OPENROUTER_API_KEY` pattern as `agent/agent.py`), with the live schema (table names, column names/types, short semantic descriptions) injected into the system prompt on every call so generation is grounded, never memorized.
- **Schema introspector**: on `/datadesk connect`, queries `information_schema` (Postgres) or `PRAGMA table_info`/`DESCRIBE` (DuckDB) and caches a compact schema summary per channel/workspace.
- **Guardrailed SQL executor**: parses the generated statement (single-statement check, `SELECT`-only allowlist), connects through a read-only DB role, enforces row limit + statement timeout, and returns `(rows, row_count, columns, elapsed_ms)`.
- **Verifier**: packages the SQL text, row count, resolved-assumption notes (for example "last week" to explicit dates), and a schema citation (tables/columns touched) into the same evidence-gate shape Cortex uses for its answers, so every response is self-auditing.
- **Chart renderer**: matplotlib (server-side, no browser) renders line/bar charts from the result set to PNG, uploaded via Slack's Files API.
- **Canvas writer**: reuses the `to_canvas_markdown` normalization and `conversations.canvases.create` / `canvases.create` fallback pattern from `agent/canvas_md.py` and `listeners/actions/brain_actions.py`, writing question + SQL + table + chart reference into a per-channel Canvas only after a human clicks Approve/Save.
- **Refusal path**: when schema grounding cannot resolve a required column/table, short-circuits before SQL generation and returns a named list of what is actually queryable, mirroring Cortex's `_insufficient_evidence_result`.

Architecture diagram:

```
+-----------+     @mention /       +--------------------+
|  Slack    |  slash command       |   Bolt Listener     |
| Channel   +---------------------->  (app_mention, cmd,  |
|           |                      |   button actions)    |
+-----+-----+                      +----------+-----------+
      ^                                       |
      | Block Kit table                       v
      | + chart image                +--------------------+
      | + Show SQL section           |  Schema Introspector |
      |                              |  (per-channel cache)  |
      |                              +----------+-----------+
      |                                         |
      |                                         v
      |                              +--------------------+
      |                              |  NL -> SQL Agent      |
      |                              |  (OpenRouter, schema  |
      |                              |   grounded prompt)    |
      |                              +----------+-----------+
      |                                         |
      |                     unanswerable?  yes  |  no
      |                     +-------------------+-------------------+
      |                     v                                       v
      |          +--------------------+                  +--------------------+
      |          |   Refusal Path      |                  |  SQL Guardrails     |
      |          |  (named tables       |                  |  SELECT-only,       |
      |          |   it can answer)      |                  |  LIMIT, timeout,    |
      |          +--------------------+                  |  read-only role     |
      |                                                    +----------+-----------+
      |                                                               |
      |                                                               v
      |                                                    +--------------------+
      |                                                    |  Warehouse           |
      |                                                    |  (Postgres / DuckDB) |
      |                                                    +----------+-----------+
      |                                                               |
      |                                                               v
      |                                                    +--------------------+
      |                                                    |  Verifier            |
      |                                                    |  SQL + row count +   |
      |                                                    |  assumptions         |
      |                                                    +----------+-----------+
      |                                                               |
      |                                    Approve / Save to Canvas   v
      +<-----------------------------------------------------+  Chart Renderer      |
                                                               +----------+-----------+
                                                                          |
                                                                          v
                                                               +--------------------+
                                                               |  Canvas Writer       |
                                                               |  (per-channel saved  |
                                                               |   queries log)       |
                                                               +--------------------+
```

Reused from Cortex, verbatim pattern (not copy-pasted code across repos, but the same discipline reimplemented for structured data):

- Evidence-gate philosophy: an answer only ships with a citable, checkable source; absence of a valid source produces an explicit refusal, never a best-guess. Cortex's `_insufficient_evidence_result` becomes Data Desk's "unanswerable from this schema" response.
- Human-approval-before-durable-write: nothing is saved to Canvas until a human clicks a button, matching `approve_brain_node` / `write_decision_canvas` in `listeners/actions/`.
- Canvas markdown normalization (`agent/canvas_md.py`) and the channel-scoped-then-generic Canvas API fallback (`listeners/actions/brain_actions.py`).
- OpenRouter-backed model wiring identical in shape to `agent/agent.py` (`set_default_openai_client`, `OPENAI_BASE_URL` override, `LEDGER_MODEL`-style env var for model choice).

## 7. MVP scope and day-by-day plan

Real data source (pick one, both are real, neither is mocked):

- **Option A (default): DuckDB over a public seeded CSV dataset.** Load a real, freely licensed dataset (for example NYC TLC trip data, or a public e-commerce/orders dataset) into DuckDB files committed to the repo or fetched at setup time. DuckDB needs no server, so the demo environment is always available and the "warehouse" is a real embedded analytical database executing real SQL, not a mock.
- **Option B: Postgres with a seeded schema.** A `docker-compose` Postgres instance with a seed script (`scripts/seed_datadesk.sql`) that creates realistic tables (`accounts`, `invoices`, `usage_events`) with enough synthetic-but-structurally-real rows (thousands, not five) to make "last week vs the week before" comparisons meaningful. Used if the demo needs multi-table joins closer to a real SaaS billing schema.

Either way: schema is real, rows are real (seeded once, not faked per-request), and the executed SQL is the actual query, not a templated fill-in.

SQL-safety guardrails, concretely:

- Statement-shape check: reject anything that is not a single `SELECT`/`WITH...SELECT` statement (regex plus a lightweight SQL parser, for example `sqlglot`, to reject stacked statements and comments hiding a second statement).
- Deny-list on keywords regardless of position: `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `TRUNCATE`, `GRANT`, `ATTACH`, `COPY`, `PRAGMA` (except the introspection path itself, which never takes model-generated input).
- DB-level enforcement: the execution connection uses a Postgres role with `GRANT SELECT` only on the seeded schema (or DuckDB opened `read_only=True`), so even a guardrail bypass cannot mutate data.
- Row cap: inject `LIMIT 500` if the model-generated SQL has no limit; hard-cap displayed rows in Block Kit to a readable table size regardless.
- Cost/time cap: statement timeout (for example 5 seconds for Postgres `SET statement_timeout`, or a wall-clock cutoff around the DuckDB call) so a runaway scan cannot hang the bot or the demo.
- Confirm-before-run: if a cheap `EXPLAIN`/row-estimate step shows the query would scan above a configured threshold, post the confirm-button prompt from section 5 instead of running immediately.

Day-by-day plan:

- **Day 1:** Stand up the Slack app (manifest, Bolt listeners for `/datadesk`, app_mention, button actions), reusing the OAuth/socket-mode scaffolding pattern already in this repo. Load Option A dataset into DuckDB and write the schema introspector.
- **Day 2:** Build the NL-to-SQL agent (OpenRouter wiring, schema-grounded prompt), the SQL guardrail layer, and the executor. Get one hardcoded-in-spirit-but-real question ("total revenue last week") working end-to-end from Slack message to a real number back in Slack.
- **Day 3:** Add the verifier (SQL + row count + assumptions rendering), Block Kit table formatting, and the refusal path for out-of-schema questions. Confirm the refusal fires correctly on a genuinely unanswerable question against the seeded schema.
- **Day 4:** Add chart rendering and Slack file upload, the confirm-before-expensive-query flow, and the per-channel dataset scoping (`/datadesk connect`).
- **Day 5:** Add Canvas save (question + SQL + result + chart), App Home (connected dataset, saved queries list, suggested prompts), and run the full 90-second demo script end to end multiple times to catch flakiness before submission.

## 8. Demo script (90 seconds)

1. **(0-20s)** In `#finance-ops`, type: `@Data Desk what was Edge revenue last week vs the week before?`
   Agent responds with a Block Kit table showing both weeks' totals and the delta, a "Show SQL" section revealing the exact `SELECT ... WHERE date BETWEEN ...` query with the resolved calendar dates, the row count scanned, and a small bar chart image comparing the two weeks.
2. **(20-40s)** Click "Show SQL" to expand it live on screen; point out the row count and the explicit date range the model resolved from "last week" versus "the week before" so nothing was left to guesswork.
3. **(40-60s)** Click "Save to Canvas." The Canvas opens (or is linked) showing the question, the SQL, the table, and the chart now persisted, ready for the next person in the channel to re-run or audit without re-asking.
4. **(60-80s)** Ask a deliberately unanswerable question: `@Data Desk what's our customer NPS score this quarter?` (NPS is not in the seeded schema). Agent refuses explicitly, names the tables it does have access to (accounts, invoices, usage_events), and suggests a nearest answerable question instead of guessing or inventing a plausible-sounding NPS number.
5. **(80-90s)** Close by pointing at the App Home tab: connected dataset name, the saved query from step 3 listed, and suggested prompts, showing the whole surface lives natively in Slack.

## 9. Differentiation

**Vs Cortex (this repo's other submission):** Cortex retrieves and reconstructs from unstructured Slack chat history and human-approved memory; its ground truth is "what did people say in this workspace." Data Desk's ground truth is a structured warehouse with a real schema; its job is translation and verification of SQL, not retrieval of prose. They share a philosophy (never answer without a checkable source, human-gated durable writes to Canvas) but operate on entirely different data planes and entirely different failure modes: Cortex fails by having no matching message; Data Desk fails by having no matching column. Both handle their failure mode the same way, honest refusal, but the underlying mechanism, SQL generation and execution guardrails versus keyword/RTS evidence filtering, is not shared code and not the same problem.

**Vs a generic text-to-SQL toy:** most NL-to-SQL demos stop at "generate SQL, run it, print a number," which means any hallucinated column name, wrong join, or misresolved date range ships silently as a confident-looking answer. Data Desk's wedge is that the SQL, the row count, and the resolved assumptions are always shown alongside the number, so a hallucination is visible and checkable in the same message rather than hidden behind a clean-looking table. Layered on top of that: a hard refusal path when the schema cannot answer the question (rather than the model quietly substituting a similar-sounding column), Slack-native confirm gates before expensive queries, and a Canvas-backed audit trail so the channel accumulates a durable, re-runnable library of verified queries instead of a scrollback of unverifiable pasted numbers.

## 10. Data/seed plan and risks

**Data/seed plan:** Ship with DuckDB loaded from a real public dataset (Option A, section 7) committed or fetched via a setup script, so the demo environment always has real rows and a real schema with no network dependency at demo time. Keep an alternate Postgres seed script (Option B) for judges who want to see a more SaaS-shaped multi-table schema (accounts/invoices/usage) if that reads better for the "Edge revenue" framing in the problem statement. Either way, seeding happens once via a script, not per-request, and every demoed number is computed by the agent's own generated SQL against those real rows at query time.

| Risk | Mitigation |
|---|---|
| SQL injection / destructive statements from a manipulated or adversarial prompt | Statement-shape allowlist (SELECT/WITH only), keyword deny-list, single-statement enforcement via a real SQL parser (not just regex), and a database-level read-only role so even a bypass cannot mutate data |
| Hallucinated columns/tables in generated SQL | Schema grounding injects the live, introspected schema into every prompt; a post-generation validation step checks every referenced table/column against the cached schema before execution and triggers the refusal path on any mismatch instead of running a broken or wrong query |
| Big/expensive queries costing time or (in a real warehouse) money | Row/time-scan estimate before execution with a Slack confirm-button gate above a configured threshold, hard statement timeout, injected `LIMIT` when missing, and a capped result-row display regardless of how many rows matched |
| Misresolved relative dates ("last week," "this quarter") producing a technically-correct-looking but wrong number | Verifier always renders the resolved concrete date range alongside the SQL, so a wrong resolution is visible and disputable in the same message rather than hidden inside opaque SQL |
| Per-channel schema drift or wrong dataset bound to a channel | `/datadesk schema` command always available to show exactly what is connected; `/datadesk connect` requires an explicit action to rebind, no silent fallback to a different dataset |
| Demo-time flakiness (empty warehouse, cold cache) | Seed script runs at setup, not at demo time; schema introspection is cached per channel on connect so the first real question in the demo does not pay a cold-start penalty |
