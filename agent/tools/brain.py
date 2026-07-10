"""Cortex brain tools: propose nodes, list approved memory."""

from __future__ import annotations

import logging
from typing import Literal

from agents import function_tool
from agents.run_context import RunContextWrapper
from slack_sdk.errors import SlackApiError

from agent.brain_store import brain_store
from agent.deps import AgentDeps

logger = logging.getLogger(__name__)

NodeTypeArg = Literal["decision", "sop", "fact", "risk", "commitment"]


def _post_approval_buttons(
    deps: AgentDeps,
    *,
    node_id: str,
    node_type: str,
    title: str,
) -> None:
    try:
        deps.client.chat_postMessage(
            channel=deps.channel_id,
            thread_ts=deps.thread_ts,
            text=f"Brain update proposed: {title}",
            blocks=[
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": (
                            f":brain: *Company brain update proposed*\n"
                            f"Type: `{node_type}` · *{title}*\n"
                            "Approve to write a durable Canvas and add this to the "
                            "workspace brain. Reject to discard."
                        ),
                    },
                },
                {
                    "type": "actions",
                    "block_id": f"brain_actions_{node_id}",
                    "elements": [
                        {
                            "type": "button",
                            "action_id": "approve_brain_node",
                            "text": {
                                "type": "plain_text",
                                "text": "Approve → Canvas",
                            },
                            "style": "primary",
                            "value": node_id,
                        },
                        {
                            "type": "button",
                            "action_id": "reject_brain_node",
                            "text": {"type": "plain_text", "text": "Reject"},
                            "value": node_id,
                        },
                    ],
                },
                {
                    "type": "context",
                    "elements": [
                        {
                            "type": "mrkdwn",
                            "text": (
                                f"Node `{node_id}` · Human confirmation required · "
                                "No bulk export of RTS data"
                            ),
                        }
                    ],
                },
            ],
        )
    except SlackApiError as e:
        logger.warning("Could not post brain approval buttons: %s", e.response.get("error"))


@function_tool
async def list_company_brain(
    wrapper: RunContextWrapper[AgentDeps],
) -> str:
    """List approved company-brain nodes and pending proposals.

    Call this before answering institutional questions so you can cite durable
    memory in addition to live RTS search.
    """
    _ = wrapper.context
    return brain_store.summary_for_agent()


@function_tool
async def propose_brain_node(
    wrapper: RunContextWrapper[AgentDeps],
    node_type: NodeTypeArg,
    title: str,
    markdown: str,
    evidence_summary: str,
) -> str:
    """Propose a company-brain memory node for human approval.

    Use after RTS search when you have a durable fact, decision, SOP, risk, or
    commitment worth keeping. Never mark as approved yourself; humans click Approve.

    Args:
        node_type: decision | sop | fact | risk | commitment
        title: Short human-readable title
        markdown: Full markdown body with structure and citations
        evidence_summary: 1-3 sentence summary of evidence sources (permalinks)
    """
    deps = wrapper.context
    node = brain_store.put(
        node_type=node_type,
        title=title,
        markdown=markdown,
        channel_id=deps.channel_id,
        thread_ts=deps.thread_ts,
        user_id=deps.user_id,
        evidence_summary=evidence_summary,
        status="proposed",
    )
    _post_approval_buttons(
        deps, node_id=node.node_id, node_type=node_type, title=node.title
    )
    return (
        f"Proposed brain node `{node.node_id}` ({node_type}): {node.title}.\n"
        "Approval buttons posted in-thread. Do not claim it is approved until a human clicks Approve.\n\n"
        f"{markdown[:2500]}"
    )
