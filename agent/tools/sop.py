"""SOP drafting helper for Cortex."""

from __future__ import annotations

from agents import function_tool
from agents.run_context import RunContextWrapper

from agent.deps import AgentDeps


SOP_TEMPLATE = """# SOP: {title}

## Purpose
{purpose}

## When to use
{when_to_use}

## Steps
{steps}

## Owners
{owners}

## Evidence (how we actually do this today)
{evidence}

## Exceptions / open questions
{exceptions}

---
_Drafted by Cortex from live Slack context. Human approval required before it joins the company brain._
"""


@function_tool
async def draft_and_propose_sop(
    wrapper: RunContextWrapper[AgentDeps],
    title: str,
    purpose: str,
    when_to_use: str,
    steps: str,
    owners: str,
    evidence: str,
    exceptions: str,
) -> str:
    """Draft an SOP from RTS evidence and propose it to the company brain.

    Call search_workspace_context first. Steps should be numbered. Evidence must
    include real permalinks from RTS — never invent sources.

    Args:
        title: SOP title (e.g. Engineer onboarding)
        purpose: Why this SOP exists
        when_to_use: Triggers / situations
        steps: Numbered markdown steps grounded in real practice
        owners: Roles/people who own the process
        evidence: Permalinks + short quotes from RTS
        exceptions: Edge cases or open questions
    """
    markdown = SOP_TEMPLATE.format(
        title=title.strip(),
        purpose=purpose.strip(),
        when_to_use=when_to_use.strip(),
        steps=steps.strip(),
        owners=owners.strip(),
        evidence=evidence.strip(),
        exceptions=exceptions.strip(),
    )
    # Reuse propose_brain_node tool function body via brain_store path
    from agent.brain_store import brain_store
    from agent.tools.brain import _post_approval_buttons

    deps = wrapper.context
    node = brain_store.put(
        node_type="sop",
        title=title.strip()[:120],
        markdown=markdown,
        channel_id=deps.channel_id,
        thread_ts=deps.thread_ts,
        user_id=deps.user_id,
        evidence_summary=evidence.strip()[:1000],
        status="proposed",
    )
    _post_approval_buttons(
        deps, node_id=node.node_id, node_type="sop", title=node.title
    )
    return (
        f"Proposed SOP `{node.node_id}`: {node.title}.\n"
        "Approval buttons posted. Human must Approve before Canvas/brain write.\n\n"
        f"{markdown[:3000]}"
    )
