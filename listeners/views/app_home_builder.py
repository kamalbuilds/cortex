from agent.brain_store import brain_store


def build_app_home_view(
    install_url: str | None = None, is_connected: bool = False
) -> dict:
    """Build Cortex / Ledger App Home: company brain map + status."""
    stats = brain_store.stats()
    approved = brain_store.list_nodes(status="approved", limit=8)
    proposed = brain_store.list_nodes(status="proposed", limit=5)

    blocks: list[dict] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": "Cortex — Company Brain for Slack",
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
                    "• `What is the company brain?`"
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

    if approved:
        lines = ["*Approved brain nodes*"]
        for n in approved:
            lines.append(f"• `[{n.node_type}]` *{n.title}*")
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
                        "click *Write Decision Canvas* or *Approve → Canvas*."
                    ),
                },
            }
        )

    if proposed:
        lines = ["*Awaiting your approval*"]
        for n in proposed:
            lines.append(f"• `[{n.node_type}]` {n.title}")
        blocks.append(
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": "\n".join(lines)[:1500]},
            }
        )

    blocks.append({"type": "divider"})

    if is_connected:
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": ":large_green_circle: *Slack MCP connected* — user-scoped tools available.",
                },
            }
        )
    elif install_url:
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f":red_circle: *Connect user OAuth for private RTS + MCP.* <{install_url}|Connect.>",
                },
            }
        )
    else:
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": (
                        ":large_yellow_circle: *User OAuth not configured in this run.* "
                        "Public RTS + brain tools still work with action_token / bot scopes."
                    ),
                },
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
