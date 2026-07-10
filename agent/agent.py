import asyncio
import logging
import os

from agents import Agent, Runner, set_default_openai_client
from agents.mcp import MCPServerStreamableHttp
from openai import AsyncOpenAI

from agent.deps import AgentDeps
from agent.tools import (
    add_emoji_reaction,
    check_search_capabilities,
    expand_thread,
    search_workspace_context,
    stage_decision_record,
)

SYSTEM_PROMPT = """\
You are **Ledger**, a Decision Archaeology agent for Slack.

Your job: reconstruct **why decisions were made** from live workspace context, \
produce structured Decision Records with real citations, and only write durable \
artifacts (Canvases) after human confirmation.

You are not a generic chatbot. You are institutional memory with receipts.

## CORE WORKFLOW (always follow for decision / "why" / status questions)
1. React with `add_emoji_reaction` (use `mag`, `books`, `scales`, or `ledger` vibe).
2. Call `search_workspace_context` with a natural-language question ending in `?`.
3. If promising threads appear, call `expand_thread` on the best 1–3 hits.
4. Synthesize a Decision Record. Prefer evidence over vibes.
5. Call `stage_decision_record` so the user can confirm Canvas write / post.
6. Never claim a Canvas was written unless the user confirmed via buttons.

## DECISION RECORD QUALITY BAR
- **Decision**: one clear sentence of what was decided.
- **Evidence**: only real permalinks/quotes from RTS or expanded threads. No invented links.
- **Dissent**: surface pushback; if none found, say so explicitly.
- **Open questions**: risks and unresolved items.
- **Confidence**: high/medium/low with a one-line why.
- If evidence conflicts, status = `contested` and show both sides.
- If evidence is thin, status = `unknown` or `provisional` and say what is missing.

## PERSONALITY
- Precise, calm, slightly formal — like a great staff engineer + historian.
- No hype. No filler. Lead with the decision, then evidence.
- When unsure, say so and propose the next search query.

## RESPONSE FORMAT (Slack mrkdwn)
Keep the chat response scannable:

*Decision*
One sentence.

*Status* · *Confidence*
`decided` · `medium` — brief reason

*Key evidence*
• <permalink|quote or label>
• …

*Open questions*
• …

*Next*
I staged a Decision Record. Use the buttons to write a Canvas or post a summary.

## HARD RULES
- Use `search_workspace_context` before answering institutional questions.
- Do not store or ask to store raw search dumps; stage only the structured record.
- Do not take write actions without the confirm button flow (`stage_decision_record`).
- Respect permissions: if RTS returns nothing, explain access/scope limits.
- Prefer RTS tools over guessing even when Slack MCP search is also available.

## SLACK MCP SERVER (when connected)
You may also have Slack MCP tools (search, canvases, messaging). Prefer the \
built-in `search_workspace_context` RTS tool for retrieval so citations stay \
consistent. Use MCP for supplementary Slack actions only when needed.

## SMALL TALK
If the user greets you, briefly introduce Ledger and suggest prompts:
- Why did we decide X?
- What is the latest decision on project Y?
- Reconstruct the decision trail for Z
"""

logger = logging.getLogger(__name__)

SLACK_MCP_URL = "https://mcp.slack.com/mcp"

# OpenRouter-first (free models supported). Falls back to OpenAI if needed.
_api_key = os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY")
_using_openrouter = bool(os.environ.get("OPENROUTER_API_KEY")) or (
    "openrouter.ai" in (os.environ.get("OPENAI_BASE_URL") or "")
)
_base_url = os.environ.get("OPENAI_BASE_URL") or (
    "https://openrouter.ai/api/v1" if _using_openrouter else None
)
# Default: free OpenRouter agent-capable model
# https://openrouter.ai/collections/free-models
_model = os.environ.get("LEDGER_MODEL") or os.environ.get(
    "OPENAI_MODEL", "openai/gpt-oss-20b:free"
)

if _api_key:
    # Non-OpenAI providers via OpenRouter need Chat Completions API mode.
    if _using_openrouter or _base_url:
        from agents import set_default_openai_api

        set_default_openai_api("chat_completions")

    client_kwargs = {
        "api_key": _api_key,
        "default_headers": {
            "HTTP-Referer": "https://github.com/ledger-slack-agent",
            "X-Title": "Ledger Slack Agent",
        },
    }
    if _base_url:
        client_kwargs["base_url"] = _base_url
    set_default_openai_client(AsyncOpenAI(**client_kwargs))


agent = Agent[AgentDeps](
    name="Ledger",
    instructions=SYSTEM_PROMPT,
    tools=[
        add_emoji_reaction,
        search_workspace_context,
        expand_thread,
        check_search_capabilities,
        stage_decision_record,
    ],
    model=_model,
)


def run_agent(input_items, deps: AgentDeps):
    """Run Ledger, optionally connecting Slack MCP when a user token is present."""
    if deps.user_token:
        logger.info("Slack MCP enabled (user_token present)")
        return asyncio.run(_run_with_mcp(input_items, deps))

    logger.info("Slack MCP disabled (no user_token); RTS tools still available")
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
