import os
from logging import Logger
from urllib.parse import urljoin

from slack_bolt import BoltContext
from slack_sdk import WebClient

from listeners.views.app_home_builder import build_app_home_view

SUGGESTED_PROMPTS = [
    {
        "title": "Why did we decide X?",
        "message": "Why did we kill project Gizmo? Reconstruct the decision trail with citations.",
    },
    {
        "title": "Latest decision on a topic",
        "message": "What is the latest decision about pricing? Include dissent and open risks.",
    },
    {
        "title": "Rebuild a case file",
        "message": "Build a Decision Record for the Q3 launch scope change with evidence links.",
    },
]


def handle_app_home_opened(
    client: WebClient, event: dict, context: BoltContext, logger: Logger
):
    """Handle app_home_opened for Home tab and agent DM prompts."""
    try:
        if event.get("tab") == "messages":
            client.assistant_threads_setSuggestedPrompts(
                channel_id=event["channel"],
                title="What decision should we reconstruct?",
                prompts=SUGGESTED_PROMPTS,
            )
            return

        user_id = context.user_id
        install_url = None
        is_connected = False

        if os.environ.get("SLACK_CLIENT_ID"):
            if context.user_token:
                is_connected = True
            else:
                redirect_uri = os.environ.get("SLACK_REDIRECT_URI", "")
                install_url = urljoin(redirect_uri, "/slack/install")

        view = build_app_home_view(install_url=install_url, is_connected=is_connected)
        client.views_publish(user_id=user_id, view=view)
    except Exception as e:
        logger.exception(f"Failed to handle app_home_opened: {e}")
