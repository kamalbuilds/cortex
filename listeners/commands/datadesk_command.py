"""Slash command: /datadesk ask|schema|connect."""

from __future__ import annotations

from logging import Logger

from slack_bolt import Ack, BoltContext, Respond
from slack_sdk import WebClient

from agent.datadesk.pipeline import ask, format_schema_text
from agent.datadesk.schema import db_path, introspect_schema


USAGE = (
    "*Data Desk*\n"
    "• `/datadesk ask <question>` — NL → SQL against the warehouse\n"
    "• `/datadesk schema` — list connected tables/columns\n"
    "• `/datadesk connect` — show / reaffirm connected dataset\n"
    "\n"
    "_Example:_ `/datadesk ask what was Edge revenue last week vs the week before?`"
)


def handle_datadesk_command(
    ack: Ack,
    command: dict,
    client: WebClient,
    context: BoltContext,
    logger: Logger,
    respond: Respond,
):
    ack()
    text = (command.get("text") or "").strip()
    channel_id = command.get("channel_id") or context.channel_id or ""
    user_id = command.get("user_id") or context.user_id or ""
    response_url_channel = channel_id

    if not text:
        respond(text=USAGE, response_type="ephemeral")
        return

    parts = text.split(maxsplit=1)
    sub = parts[0].lower()
    rest = parts[1].strip() if len(parts) > 1 else ""

    try:
        if sub in {"help", "?", "-h", "--help"}:
            respond(text=USAGE, response_type="ephemeral")
            return

        if sub == "schema":
            try:
                body = format_schema_text()
            except FileNotFoundError as e:
                respond(text=f":warning: {e}", response_type="ephemeral")
                return
            # Slack section text limit ~3000; truncate carefully
            clipped = body if len(body) < 2800 else body[:2800] + "\n…"
            respond(
                response_type="ephemeral",
                text="Data Desk schema",
                blocks=[
                    {
                        "type": "header",
                        "text": {
                            "type": "plain_text",
                            "text": "Connected schema",
                            "emoji": True,
                        },
                    },
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f"```{clipped}```",
                        },
                    },
                ],
            )
            return

        if sub == "connect":
            path = db_path()
            if not path.exists():
                respond(
                    text=(
                        f":warning: No warehouse at `{path}`. "
                        "Run `python scripts/seed_datadesk.py` then retry."
                    ),
                    response_type="ephemeral",
                )
                return
            schema = introspect_schema(str(path))
            tables = ", ".join(schema["table_names"])
            respond(
                response_type="ephemeral",
                text=f"Connected to {path.name}",
                blocks=[
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": (
                                f":white_check_mark: *Connected dataset*\n"
                                f"• Path: `{path}`\n"
                                f"• Tables: `{tables}`\n"
                                f"• Mode: read-only DuckDB\n"
                                f"\nAsk with `/datadesk ask …`"
                            ),
                        },
                    }
                ],
            )
            return

        if sub == "ask":
            question = rest
            if not question:
                respond(
                    text="Usage: `/datadesk ask <question>`",
                    response_type="ephemeral",
                )
                return
            result = ask(
                question,
                channel_id=response_url_channel or "",
                user_id=user_id or "",
            )
            respond(
                response_type="in_channel",
                text=result.text,
                blocks=result.blocks or None,
            )
            return

        # Bare question without subcommand: treat entire text as ask
        result = ask(
            text,
            channel_id=response_url_channel or "",
            user_id=user_id or "",
        )
        respond(
            response_type="in_channel",
            text=result.text,
            blocks=result.blocks or None,
        )
    except Exception as e:
        logger.exception("datadesk command failed")
        respond(
            text=f":x: Data Desk error: {e}",
            response_type="ephemeral",
        )
