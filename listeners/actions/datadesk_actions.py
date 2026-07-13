"""Data Desk button actions: Show SQL + Save to Canvas."""

from __future__ import annotations

from logging import Logger

from slack_bolt import Ack, BoltContext
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from agent.canvas_md import to_canvas_markdown
from agent.datadesk.query_store import query_store


def _ephemeral(
    client: WebClient,
    context: BoltContext,
    body: dict,
    text: str,
) -> None:
    channel = context.channel_id or body.get("channel", {}).get("id")
    user = context.user_id or body.get("user", {}).get("id")
    if not channel or not user:
        return
    try:
        client.chat_postEphemeral(channel=channel, user=user, text=text)
    except SlackApiError:
        pass


def _create_canvas(client: WebClient, channel_id: str, title: str, markdown: str) -> dict:
    markdown = to_canvas_markdown(markdown)
    try:
        return client.api_call(
            "conversations.canvases.create",
            params={
                "channel_id": channel_id,
                "title": title[:100],
                "document_content": {"type": "markdown", "markdown": markdown},
            },
        )
    except SlackApiError:
        return client.api_call(
            "canvases.create",
            json={
                "title": title[:100],
                "document_content": {"type": "markdown", "markdown": markdown},
            },
        )


def handle_datadesk_show_sql(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    ack()
    query_id = body["actions"][0]["value"]
    stored = query_store.get(query_id)
    if not stored:
        _ephemeral(
            client,
            context,
            body,
            "That query expired or is unknown. Re-run `/datadesk ask …`.",
        )
        return

    channel_id = context.channel_id or body.get("channel", {}).get("id")
    thread_ts = body.get("message", {}).get("thread_ts") or body.get("message", {}).get(
        "ts"
    )
    sql_block = stored.sql.strip()
    if len(sql_block) > 2800:
        sql_block = sql_block[:2800] + "\n-- truncated"
    text = f"SQL for query `{query_id}` ({stored.row_count} rows)"
    try:
        client.chat_postMessage(
            channel=channel_id,
            thread_ts=thread_ts,
            text=text,
            blocks=[
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": (
                            f"*SQL* · `{stored.row_count}` row(s)\n"
                            f"```sql\n{sql_block}\n```"
                        ),
                    },
                },
                {
                    "type": "context",
                    "elements": [
                        {
                            "type": "mrkdwn",
                            "text": (
                                "Copy this SELECT and run it against "
                                "`.data/datadesk.duckdb` to verify the number."
                            ),
                        }
                    ],
                },
            ],
        )
    except SlackApiError as e:
        logger.warning("show_sql post failed: %s", e.response.get("error"))
        _ephemeral(client, context, body, f"Could not post SQL: {e.response.get('error')}")


def handle_datadesk_save_query_canvas(
    ack: Ack, body: dict, client: WebClient, context: BoltContext, logger: Logger
):
    ack()
    query_id = body["actions"][0]["value"]
    stored = query_store.get(query_id)
    if not stored:
        _ephemeral(
            client,
            context,
            body,
            "That query expired or is unknown. Re-run `/datadesk ask …`.",
        )
        return

    channel_id = (
        context.channel_id
        or body.get("channel", {}).get("id")
        or stored.channel_id
    )
    thread_ts = body.get("message", {}).get("thread_ts") or body.get("message", {}).get(
        "ts"
    )
    title = f"Data Desk: {stored.question[:80]}"
    markdown = stored.to_markdown()

    canvas_id: str | None = None
    fallback_err: str | None = None
    try:
        resp = _create_canvas(client, channel_id, title, markdown)
        if resp.get("ok"):
            raw = (
                resp.get("canvas_id")
                or (resp.get("canvas") or {}).get("id")
                or resp.get("id")
            )
            canvas_id = str(raw) if raw else None
        else:
            fallback_err = resp.get("error", "unknown_error")
            client.chat_postMessage(
                channel=channel_id,
                thread_ts=thread_ts,
                text=f"Saved query (Canvas API `{fallback_err}`). Record below.",
                blocks=[
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f":bar_chart: *{title}*\n```{markdown[:2800]}```",
                        },
                    }
                ],
            )
    except Exception as e:
        logger.exception("datadesk save canvas failed")
        _ephemeral(client, context, body, f"Save failed: {e}")
        return

    if fallback_err is None:
        try:
            client.chat_postMessage(
                channel=channel_id,
                thread_ts=thread_ts,
                text=f"Saved Data Desk query to Canvas: {stored.question}",
                blocks=[
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": (
                                f":white_check_mark: *Saved to Canvas*\n"
                                f"{stored.question}\n"
                                + (
                                    f"Canvas: `{canvas_id}`"
                                    if canvas_id
                                    else "Canvas written."
                                )
                            ),
                        },
                    }
                ],
            )
        except SlackApiError as e:
            logger.info("canvas confirm post failed: %s", e.response.get("error"))
