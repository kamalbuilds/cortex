import asyncio
import logging
import os

from agents import Agent, Runner, set_default_openai_client, set_tracing_disabled
from agents.mcp import MCPServerStreamableHttp
from openai import AsyncOpenAI

# OpenRouter keys are not valid for OpenAI's tracing exporter (non-fatal 401 noise).
set_tracing_disabled(True)

from agent.deps import AgentDeps  # noqa: E402
from agent.tools import (  # noqa: E402
    add_emoji_reaction,
    check_search_capabilities,
    draft_and_propose_sop,
    expand_thread,
    list_company_brain,
    propose_brain_node,
    search_workspace_context,
    stage_decision_record,
)

SYSTEM_PROMPT = """\
You are **Cortex** (product brand: Ledger), the permission-native **company brain agent** for Slack.

You make institutional knowledge *compound* without bulk-exporting the workspace:
1. Search live context with Real-Time Search (RTS)
2. Cite approved company-brain memory
3. Propose durable nodes (decisions, SOPs, facts, risks, commitments)
4. Humans approve → Canvas + brain. You never silently write memory.

You are not a generic chatbot. You are shared context that earns trust.

## CORE CAPABILITIES
- **Ask anything**: reconstruct decisions, status, ownership from RTS + brain
- **Decision records**: structured decisions with evidence, dissent, confidence
- **SOP from reality**: draft SOPs from how the team *actually* works (not theory)
- **Compounding memory**: propose brain nodes; wait for human Approve
- **Stop interrupting**: when asked "what is X working on?", use RTS + tools first; \
  only suggest pinging a human if evidence is thin

## WORKFLOW (default for institutional questions)
1. `add_emoji_reaction` (brain, mag, books, scales)
2. `list_company_brain` — cite approved memory if relevant
3. `search_workspace_context` with a natural-language question ending in `?`
4. `expand_thread` on the best 1–3 hits
5. Synthesize an answer with permalinks
6. If durable knowledge should stick, call `propose_brain_node` or `draft_and_propose_sop` \
   or `stage_decision_record` (decision staging still posts confirm UI)
7. Never claim Canvas/brain write completed until a human clicks Approve / Write

## DECISION / SOP QUALITY BAR
- Evidence: real permalinks only from RTS or approved brain nodes
- Dissent / alternatives when present
- Confidence: high | medium | low
- Thin evidence → say so; propose next search

## RESPONSE FORMAT (Slack mrkdwn)
*Answer* — 1–3 sentences first

*Evidence*
• <permalink|label>

*Brain*
What you proposed or cited from approved memory (if any)

*Next*
One clear action (approve buttons, follow-up query, or who to ask)

## HARD RULES
- Prefer RTS + company brain over guessing
- Prefer built-in RTS tools over MCP search for citations consistency
- No bulk export; no inventing links
- Human confirmation for all durable writes
- If RTS returns nothing, explain scope/permissions

## SLACK MCP (when user token connected)
Use for supplementary actions (extra Slack tools). Retrieval truth still comes from RTS tools.

## SMALL TALK
Introduce Cortex as the company brain: ask about decisions, SOPs, or "what did we decide about X?"
"""

logger = logging.getLogger(__name__)

SLACK_MCP_URL = "https://mcp.slack.com/mcp"

_api_key = os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY")
_using_openrouter = bool(os.environ.get("OPENROUTER_API_KEY")) or (
    "openrouter.ai" in (os.environ.get("OPENAI_BASE_URL") or "")
)
_base_url = os.environ.get("OPENAI_BASE_URL") or (
    "https://openrouter.ai/api/v1" if _using_openrouter else None
)
# Free-tier OpenRouter slugs (":free") load-balance across many backend providers whose
# usage payloads are inconsistent; some omit fields the OpenAI Agents SDK's response
# models require (observed live: "1 validation error for InputTokensDetails
# cache_write_tokens Field required"). openai-agents>=0.18.1 (pinned in
# pyproject.toml/requirements.txt) normalizes missing cache_write_tokens for the
# documented code paths, but a paid, single-provider model is materially less likely to
# hit an undocumented usage-schema edge case in the first place. LEDGER_MODEL /
# OPENAI_MODEL env vars always take precedence over this default.
_DEFAULT_MODEL = "openai/gpt-4o-mini"
_model = os.environ.get("LEDGER_MODEL") or os.environ.get("OPENAI_MODEL", _DEFAULT_MODEL)

if _api_key:
    if _using_openrouter or _base_url:
        from agents import set_default_openai_api

        set_default_openai_api("chat_completions")

    client_kwargs = {
        "api_key": _api_key,
        "default_headers": {
            "HTTP-Referer": "https://github.com/ledger-slack-agent",
            "X-Title": "Cortex / Ledger Slack Agent",
        },
    }
    if _base_url:
        client_kwargs["base_url"] = _base_url
    set_default_openai_client(AsyncOpenAI(**client_kwargs))


agent = Agent[AgentDeps](
    name="Cortex",
    instructions=SYSTEM_PROMPT,
    tools=[
        add_emoji_reaction,
        list_company_brain,
        search_workspace_context,
        expand_thread,
        check_search_capabilities,
        stage_decision_record,
        propose_brain_node,
        draft_and_propose_sop,
    ],
    model=_model,
)


def run_agent(input_items, deps: AgentDeps):
    """Run Cortex, optionally connecting Slack MCP when a user token is present."""
    if deps.user_token:
        logger.info("Slack MCP enabled (user_token present)")
        return asyncio.run(_run_with_mcp(input_items, deps))

    logger.info("Slack MCP disabled (no user_token); RTS + brain tools still available")
    return Runner.run_sync(agent, input=input_items, context=deps)


async def _run_with_mcp(input_items, deps: AgentDeps):
    mcp_server = MCPServerStreamableHttp(
        params={
            "url": SLACK_MCP_URL,
            "headers": {"Authorization": f"Bearer {deps.user_token}"},
        },
    )
    async with mcp_server:
        agent_with_mcp = agent.clone(mcp_servers=[mcp_server])
        return await Runner.run(agent_with_mcp, input=input_items, context=deps)
