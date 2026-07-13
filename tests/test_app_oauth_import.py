import importlib
import sys

import agent.health


def _fresh_import_app_oauth(monkeypatch):
    monkeypatch.setattr(
        agent.health,
        "run_startup_health_check_safely",
        lambda client: None,
    )
    sys.modules.pop("app_oauth", None)
    return importlib.import_module("app_oauth")


def test_app_oauth_imports_without_oauth_credentials(monkeypatch):
    monkeypatch.setenv("SLACK_CLIENT_ID", "")
    monkeypatch.setenv("SLACK_CLIENT_SECRET", "")
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-fake-token")
    monkeypatch.setenv("SLACK_SIGNING_SECRET", "fake-signing-secret")

    app_oauth = _fresh_import_app_oauth(monkeypatch)

    assert app_oauth.oauth_settings is None
    assert app_oauth.app is not None


def test_app_oauth_enables_oauth_when_credentials_exist(monkeypatch):
    monkeypatch.setenv("SLACK_CLIENT_ID", "123.abc")
    monkeypatch.setenv("SLACK_CLIENT_SECRET", "fake-client-secret")
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-fake-token")
    monkeypatch.setenv("SLACK_SIGNING_SECRET", "fake-signing-secret")

    app_oauth = _fresh_import_app_oauth(monkeypatch)

    assert app_oauth.oauth_settings is not None
    assert app_oauth.app is not None
