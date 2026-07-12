"""Startup health checks for Cortex.

Logs clear PASS/WARN lines about which capabilities are configured before the
Slack app starts serving events. Never logs secret values, only presence
booleans and derived facts (e.g. scopes, team name). A failed check is
non-fatal: the bot should still boot so operators can see what is missing
from the App Home / logs rather than crash-looping.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class HealthReport:
    """Machine-readable summary of a startup health check run."""

    bot_token_present: bool = False
    auth_ok: bool = False
    auth_team: str | None = None
    auth_user: str | None = None
    rts_user_scope_capable: bool = False
    rts_action_token_capable: bool = False
    canvas_scope_present: bool = False
    model_api_key_present: bool = False
    model_api_key_source: str | None = None
    warnings: list[str] = field(default_factory=list)

    def add_warning(self, message: str) -> None:
        self.warnings.append(message)


def _load_manifest_scopes() -> tuple[list[str], list[str]]:
    """Read bot/user scopes declared in manifest.json, if present.

    Used only to report configured capability, never to read secrets.
    """
    import json
    from pathlib import Path

    manifest_path = Path("manifest.json")
    if not manifest_path.exists():
        return [], []
    try:
        manifest = json.loads(manifest_path.read_text())
    except Exception:
        return [], []
    scopes = manifest.get("oauth_config", {}).get("scopes", {})
    return list(scopes.get("bot") or []), list(scopes.get("user") or [])


def run_startup_health_check(client: object | None = None) -> HealthReport:
    """Run startup health checks and log PASS/WARN lines.

    ``client`` is any object exposing ``auth_test()`` (a real slack_sdk
    WebClient in production, a test double in tests). This function never
    raises: failures are captured as WARN log lines plus entries on the
    returned report so callers can wire it in without risking boot.
    """

    report = HealthReport()

    # --- Slack bot token -----------------------------------------------
    bot_token = os.environ.get("SLACK_BOT_TOKEN")
    report.bot_token_present = bool(bot_token)
    if not report.bot_token_present:
        report.add_warning("SLACK_BOT_TOKEN is not set")
        logger.warning("[health] SLACK_BOT_TOKEN: MISSING")
    else:
        logger.info("[health] SLACK_BOT_TOKEN: PASS (present)")

    if report.bot_token_present and client is not None:
        try:
            auth_test = client.auth_test()
            ok = bool(getattr(auth_test, "get", lambda *_: None)("ok", True))
            report.auth_ok = ok if isinstance(auth_test, dict) else True
            team = None
            user = None
            if isinstance(auth_test, dict):
                team = auth_test.get("team")
                user = auth_test.get("user")
            else:
                team = getattr(auth_test, "get", lambda *a: None)("team")
                user = getattr(auth_test, "get", lambda *a: None)("user")
            report.auth_team = team
            report.auth_user = user
            logger.info(
                "[health] auth.test: PASS (team=%s, user=%s)", team, user
            )
        except Exception as exc:  # noqa: BLE001 - never crash boot on health check
            report.auth_ok = False
            report.add_warning(f"auth.test failed: {exc.__class__.__name__}")
            logger.warning(
                "[health] auth.test: WARN (call failed: %s)", exc.__class__.__name__
            )
    elif report.bot_token_present:
        logger.info("[health] auth.test: SKIPPED (no client provided)")

    # --- RTS capability (user_token / action_token scopes) --------------
    bot_scopes, user_scopes = _load_manifest_scopes()
    report.rts_user_scope_capable = any(
        s.startswith("search:read") for s in user_scopes
    )
    report.rts_action_token_capable = any(
        s.startswith("search:read") for s in bot_scopes
    )
    if report.rts_user_scope_capable:
        logger.info(
            "[health] RTS (user token search:read.*): PASS (declared in manifest)"
        )
    else:
        report.add_warning("No user-token search:read.* scopes declared")
        logger.warning(
            "[health] RTS (user token search:read.*): WARN (not declared in manifest)"
        )
    if report.rts_action_token_capable:
        logger.info(
            "[health] RTS (bot/action_token search:read.*): PASS (declared in manifest)"
        )
    else:
        logger.info(
            "[health] RTS (bot/action_token search:read.*): capability not declared"
        )

    # --- Canvas scopes ----------------------------------------------------
    report.canvas_scope_present = any(
        s.startswith("canvases:") for s in bot_scopes + user_scopes
    )
    if report.canvas_scope_present:
        logger.info("[health] Canvas scopes: PASS (canvases:* declared)")
    else:
        report.add_warning("No canvases:* scopes declared")
        logger.warning("[health] Canvas scopes: WARN (not declared in manifest)")

    # --- Model API key (OpenRouter / OpenAI-compatible) -------------------
    if os.environ.get("OPENROUTER_API_KEY"):
        report.model_api_key_present = True
        report.model_api_key_source = "OPENROUTER_API_KEY"
    elif os.environ.get("OPENAI_API_KEY"):
        report.model_api_key_present = True
        report.model_api_key_source = "OPENAI_API_KEY"
    else:
        report.model_api_key_present = False

    if report.model_api_key_present:
        logger.info(
            "[health] Model API key: PASS (source=%s)", report.model_api_key_source
        )
    else:
        report.add_warning("No OPENROUTER_API_KEY or OPENAI_API_KEY set")
        logger.warning(
            "[health] Model API key: WARN (no OPENROUTER_API_KEY or OPENAI_API_KEY)"
        )

    return report


def run_startup_health_check_safely(client: object | None = None) -> HealthReport | None:
    """Wrapper that guarantees startup health checks never crash boot."""
    try:
        return run_startup_health_check(client)
    except Exception as exc:  # noqa: BLE001 - health checks must never block boot
        logger.warning("[health] startup health check failed to run: %s", exc.__class__.__name__)
        return None
