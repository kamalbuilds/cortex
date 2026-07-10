from dataclasses import dataclass

from slack_sdk import WebClient


@dataclass
class AgentDeps:
    """Runtime dependencies passed into agent tools for each Slack turn."""

    client: WebClient
    user_id: str
    channel_id: str
    thread_ts: str
    message_ts: str
    user_token: str | None = None
    action_token: str | None = None
    team_id: str | None = None
