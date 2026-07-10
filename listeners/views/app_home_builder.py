def build_app_home_view(
    install_url: str | None = None, is_connected: bool = False
) -> dict:
    """Build Ledger App Home Block Kit view."""
    blocks = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": "Ledger — Decision Archaeology",
            },
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    "I reconstruct *why decisions were made* from live Slack context "
                    "using the *Real-Time Search (RTS) API*, stage structured Decision "
                    "Records, and write Canvases only after you confirm.\n\n"
                    "*Try me*\n"
                    "• DM: `Why did we kill project Gizmo?`\n"
                    "• Channel: `@Ledger what did we decide about pricing?`\n"
                    "• Follow up: `Show dissent and open risks`"
                ),
            },
        },
        {"type": "divider"},
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    "*How Ledger works*\n"
                    "1. *RTS search* — permission-aware, live workspace context\n"
                    "2. *Thread expand* — full discussion trail\n"
                    "3. *Decision Record* — decision, evidence, dissent, confidence\n"
                    "4. *Human confirm* — Canvas write only after you click"
                ),
            },
        },
        {"type": "divider"},
    ]

    if is_connected:
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": ":large_green_circle: *Slack MCP connected* — search + canvas tools available via user token.",
                },
            }
        )
        blocks.append(
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": "RTS tools work with bot + action_token or your connected user token. Private channels require user OAuth scopes.",
                    }
                ],
            }
        )
    elif install_url:
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f":red_circle: *Connect your user token for full RTS + MCP.* <{install_url}|Connect Ledger.>",
                },
            }
        )
        blocks.append(
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": "Connecting enables private-channel search, Slack MCP tools, and richer decision trails.",
                    }
                ],
            }
        )
    else:
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": (
                        ":red_circle: *User OAuth not configured in this run.* "
                        "RTS still works for public content when action_token is present. "
                        "See README to enable Slack MCP + private search."
                    ),
                },
            }
        )
        blocks.append(
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": "Hackathon tip: connect user OAuth so judges can demo private-channel archaeology.",
                    }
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
                        "Ledger retrieves context on demand via RTS. It does not bulk-export "
                        "workspace data or train models on your messages."
                    ),
                },
            },
        ]
    )

    return {"type": "home", "blocks": blocks}
