import json
import logging
import os
from pathlib import Path
from urllib.parse import urljoin

from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.authorization.authorize_result import AuthorizeResult
from slack_bolt.oauth.oauth_settings import OAuthSettings
from slack_sdk import WebClient
from slack_sdk.oauth.installation_store import FileInstallationStore
from slack_sdk.oauth.state_store import FileOAuthStateStore

from agent.health import run_startup_health_check_safely
from listeners import register_listeners

load_dotenv(dotenv_path=".env", override=False)

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# OAuth settings
# ---------------------------------------------------------------------------

_manifest = json.loads(Path("manifest.json").read_text())
BOT_SCOPES = _manifest["oauth_config"]["scopes"]["bot"]
USER_SCOPES = _manifest["oauth_config"]["scopes"]["user"]

installation_store = FileInstallationStore(
    base_dir="./data/installations",
)

state_store = FileOAuthStateStore(
    expiration_seconds=600,
    base_dir="./data/states",
)

_client_id = os.environ.get("SLACK_CLIENT_ID")
_client_secret = os.environ.get("SLACK_CLIENT_SECRET")
_fallback_bot_token = os.environ.get("SLACK_BOT_TOKEN")

# Slack Bolt raises BoltError at construction time if OAuthSettings is created
# without both client_id and client_secret. Only build OAuth when both are
# present; otherwise fall back to a plain bot-token App so the module still
# loads and runs in the pre-OAuth / socket-friendly first-run experience.
oauth_settings = None
if _client_id and _client_secret:
    oauth_settings = OAuthSettings(
        client_id=_client_id,
        client_secret=_client_secret,
        scopes=BOT_SCOPES,
        user_scopes=USER_SCOPES,
        installation_store=installation_store,
        state_store=state_store,
    )
else:
    logger.warning(
        "SLACK_CLIENT_ID / SLACK_CLIENT_SECRET not set; OAuth disabled. "
        "Running with SLACK_BOT_TOKEN only (no install flow)."
    )

# ---------------------------------------------------------------------------
# Bot-token fallback for pre-OAuth first-run experience
# ---------------------------------------------------------------------------
# When installed via Slack CLI, SLACK_BOT_TOKEN is available but Bolt clears
# it when oauth_settings is present. This wrapper lets the bot token serve as
# a fallback so App Home (with the OAuth install URL) and basic bot operations
# work before anyone has completed the OAuth flow.

if oauth_settings is not None and _fallback_bot_token:
    _original_authorize = oauth_settings.authorize

    def _authorize_with_fallback_bot_token(
        *,
        context,
        enterprise_id,
        team_id,
        user_id,
        actor_enterprise_id=None,
        actor_team_id=None,
        actor_user_id=None,
    ):
        result = _original_authorize(
            context=context,
            enterprise_id=enterprise_id,
            team_id=team_id,
            user_id=user_id,
            actor_enterprise_id=actor_enterprise_id,
            actor_team_id=actor_team_id,
            actor_user_id=actor_user_id,
        )
        if result is not None:
            return result

        logger.info(
            "No OAuth installation found (team=%s); falling back to SLACK_BOT_TOKEN",
            team_id,
        )
        try:
            fallback_client = WebClient(
                base_url=os.environ.get("SLACK_API_URL", "https://slack.com/api"),
                token=_fallback_bot_token,
            )
            auth_test = fallback_client.auth_test()
            return AuthorizeResult.from_auth_test_response(
                auth_test_response=auth_test,
                bot_token=_fallback_bot_token,
            )
        except Exception:
            logger.exception("Fallback bot token auth.test failed")
            return None

    oauth_settings.authorize = _authorize_with_fallback_bot_token

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

_app_kwargs = {
    "signing_secret": os.environ.get("SLACK_SIGNING_SECRET"),
    "token": os.environ.get("SLACK_BOT_TOKEN"),
    "client": WebClient(
        base_url=os.environ.get("SLACK_API_URL", "https://slack.com/api"),
        token=os.environ.get("SLACK_BOT_TOKEN"),
    ),
}
if oauth_settings is not None:
    _app_kwargs["oauth_settings"] = oauth_settings

app = App(**_app_kwargs)

run_startup_health_check_safely(app.client)

register_listeners(app)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 3000))
    redirect_uri = os.environ.get("SLACK_REDIRECT_URI", "")
    if redirect_uri:
        install_url = urljoin(redirect_uri, "/slack/install")
        logger.info("Connect the Slack MCP Server: %s", install_url)
    app.start(port=port)
