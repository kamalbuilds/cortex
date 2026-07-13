import os

from agent.brain_store import BrainNode, brain_store

TYPE_LABELS: dict[str, str] = {
    "decision": "Decisions",
    "sop": "SOPs",
    "fact": "Facts",
    "risk": "Risks",
    "commitment": "Commitments",
}
TYPE_ORDER = ["decision", "sop", "fact", "risk", "commitment"]

WORKFLOW_PROMPTS: list[tuple[str, str]] = [
    (
        "Decision reconstruction",
        "@Cortex Why did we kill project Gizmo? Reconstruct the decision trail with citations.",
    ),
    (
        "SOP from reality",
        "@Cortex Write an SOP for engineer onboarding from how we actually do it.",
    ),
    (
        "Risk register",
        "@Cortex What open risks do we have on the Gizmo migration? Add anything new to the risk register.",
    ),
    (
        "Commitment tracker",
        "@Cortex What commitments have we made to the Acme account this quarter?",
    ),
    (
        "Action items",
        "@Cortex Pull the action items from yesterday's planning thread and list the owners.",
    ),
    (
        "Change digest",
        "@Cortex Summarize what changed in #eng-updates this week.",
    ),
    (
        "Multiplayer board",
        "@Cortex Build a multiplayer board for Project Gizmo and Edge accounts we can share in this channel.",
    ),
]


def _group_by_type(nodes: list[BrainNode]) -> list[tuple[str, list[BrainNode]]]:
    groups: dict[str, list[BrainNode]] = {}
    for n in nodes:
        groups.setdefault(n.node_type, []).append(n)
    ordered_types = [t for t in TYPE_ORDER if t in groups]
    ordered_types += [t for t in groups if t not in TYPE_ORDER]
    return [(t, groups[t]) for t in ordered_types]


def _open_nodes(node_type: str, limit: int = 50) -> list[BrainNode]:
    """Open (not yet rejected) nodes of a given type, approved or proposed."""
    nodes = brain_store.list_nodes(
        status="approved", node_type=node_type, limit=limit
    ) + brain_store.list_nodes(status="proposed", node_type=node_type, limit=limit)
    nodes.sort(key=lambda n: n.created_at, reverse=True)
    return nodes


def _model_key_status() -> tuple[bool, str]:
    """Honest read of the configured LLM provider key, matching agent/agent.py."""
    key_present = bool(
        os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY")
    )
    model_name = os.environ.get("LEDGER_MODEL") or os.environ.get(
        "OPENAI_MODEL", "openai/gpt-oss-20b:free"
    )
    return key_present, model_name


def build_app_home_view(
    install_url: str | None = None, is_connected: bool = False
) -> dict:
    """Build Cortex / Ledger App Home: a workbench over the company brain."""
    stats = brain_store.stats()
    approved = brain_store.list_nodes(status="approved", limit=50)
    proposed = brain_store.list_nodes(status="proposed", limit=50)
    model_key_present, model_name = _model_key_status()

    blocks: list[dict] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": "Cortex: Company Brain for Slack",
            },
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    "Permission-native institutional memory. I use *Real-Time Search* "
                    "for live context, propose durable nodes, and only write Canvases "
                    "after you approve.\n\n"
                    "*Try*\n"
                    "• `Why did we kill project Gizmo?`\n"
                    "• `Write an SOP for engineer onboarding from how we actually do it`\n"
                    "• `What risks are we carrying?`\n"
                    "• `What did we commit to this week?`\n"
                    "• `Extract action items from this thread`\n"
                    "• `What changed since yesterday?`"
                ),
            },
        },
        {"type": "divider"},
        {
            "type": "section",
            "fields": [
                {
                    "type": "mrkdwn",
                    "text": f"*Approved*\n{stats['approved']}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Pending*\n{stats['proposed']}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Decisions*\n{stats['decisions']}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*SOPs*\n{stats['sops']}",
                },
            ],
        },
        {"type": "divider"},
    ]

    # Approved brain nodes, grouped and labeled by node type.
    if approved:
        blocks.append(
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": "*Approved brain nodes*"},
            }
        )
        for node_type, nodes in _group_by_type(approved):
            label = TYPE_LABELS.get(node_type, node_type.title())
            lines = [f"*{label}* ({len(nodes)})"]
            lines += [f"• {n.title}" for n in nodes]
            blocks.append(
                {
                    "type": "section",
                    "text": {"type": "mrkdwn", "text": "\n".join(lines)[:2900]},
                }
            )
    else:
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": (
                        "*Approved brain is empty.* Ask a decision question, then "
                        "click *Write Decision Canvas* or *Approve to Canvas*."
                    ),
                },
            }
        )

    blocks.append({"type": "divider"})

    # Pending approvals, with an explicit count.
    if proposed:
        lines = [f"*Pending approval ({len(proposed)})*"]
        for n in proposed:
            lines.append(f"• `[{n.node_type}]` {n.title}")
        blocks.append(
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": "\n".join(lines)[:1500]},
            }
        )
    else:
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": "*Pending approval (0)*\nNothing waiting on you right now.",
                },
            }
        )

    blocks.append({"type": "divider"})

    # Open risks and open commitments, with graceful empty states.
    open_risks = _open_nodes("risk")
    open_commitments = _open_nodes("commitment")

    if open_risks:
        lines = [f"*Open risks ({len(open_risks)})*"]
        lines += [f"• `[{n.status}]` {n.title}" for n in open_risks]
        risks_text = "\n".join(lines)[:2900]
    else:
        risks_text = (
            "*Open risks (0)*\n"
            "No risks tracked yet. Try: `@Cortex What risks are open on <project>?`"
        )
    blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": risks_text}})

    if open_commitments:
        lines = [f"*Open commitments ({len(open_commitments)})*"]
        lines += [f"• `[{n.status}]` {n.title}" for n in open_commitments]
        commitments_text = "\n".join(lines)[:2900]
    else:
        commitments_text = (
            "*Open commitments (0)*\n"
            "No commitments tracked yet. Try: `@Cortex What commitments have we made to <account>?`"
        )
    blocks.append(
        {"type": "section", "text": {"type": "mrkdwn", "text": commitments_text}}
    )

    blocks.append({"type": "divider"})

    # Per-workflow suggested prompts, copy-paste ready.
    blocks.append(
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": "*Suggested prompts by workflow*"},
        }
    )
    prompt_lines = []
    for label, example in WORKFLOW_PROMPTS:
        prompt_lines.append(f"*{label}*\n`{example}`")
    # Chunk into groups so no single block exceeds Slack's 3000 char limit.
    chunk: list[str] = []
    chunk_len = 0
    for line in prompt_lines:
        if chunk and chunk_len + len(line) + 2 > 2800:
            blocks.append(
                {
                    "type": "section",
                    "text": {"type": "mrkdwn", "text": "\n\n".join(chunk)},
                }
            )
            chunk = []
            chunk_len = 0
        chunk.append(line)
        chunk_len += len(line) + 2
    if chunk:
        blocks.append(
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": "\n\n".join(chunk)},
            }
        )

    blocks.append({"type": "divider"})

    # OAuth / MCP / model-key status, read honestly, no fake green checks.
    status_lines = []
    if is_connected:
        status_lines.append(
            ":large_green_circle: *Slack MCP connected*: user-scoped tools available."
        )
    elif install_url:
        status_lines.append(
            f":red_circle: *Connect user OAuth for private RTS + MCP.* <{install_url}|Connect.>"
        )
    else:
        status_lines.append(
            ":large_yellow_circle: *User OAuth not configured in this run.* "
            "Public RTS + brain tools still work with action_token / bot scopes."
        )

    if model_key_present:
        status_lines.append(
            f":large_green_circle: *Model key connected*: `{model_name}`"
        )
    else:
        status_lines.append(
            ":red_circle: *Model key not connected*: set OPENROUTER_API_KEY or "
            "OPENAI_API_KEY to enable the agent."
        )

    blocks.append(
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": "\n".join(status_lines)},
        }
    )

    blocks.append({"type": "divider"})

    # Export / clear controls.
    blocks.append(
        {
            "type": "actions",
            "block_id": "brain_admin_controls",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "Export brain"},
                    "action_id": "export_brain",
                    "value": "export_brain",
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "Clear brain"},
                    "action_id": "clear_brain",
                    "value": "clear_brain",
                    "style": "danger",
                    "confirm": {
                        "title": {"type": "plain_text", "text": "Clear the brain?"},
                        "text": {
                            "type": "mrkdwn",
                            "text": (
                                "This marks every approved and pending node as rejected. "
                                "History stays on disk by node id, but nothing will show "
                                "as approved or pending anymore."
                            ),
                        },
                        "confirm": {"type": "plain_text", "text": "Clear it"},
                        "deny": {"type": "plain_text", "text": "Cancel"},
                    },
                },
            ],
        }
    )

    blocks.extend(
        [
            {"type": "divider"},
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": (
                        "*Privacy*\n"
                        "RTS is query-scoped and permission-aware. We do not bulk-export "
                        "your workspace or train on messages. Durable memory is only what "
                        "you explicitly approve."
                    ),
                },
            },
        ]
    )

    return {"type": "home", "blocks": blocks}
