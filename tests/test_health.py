import json
import os

from agent.health import run_startup_health_check, run_startup_health_check_safely


class _FakeAuthTestOk(dict):
    """Slack SDK responses behave like dicts; a fake auth.test() success."""

    def __init__(self):
        super().__init__(ok=True, team="Ledger", user="cortex")


class _FakeClientOk:
    def auth_test(self):
        return _FakeAuthTestOk()


class _FakeClientFails:
    def auth_test(self):
        raise RuntimeError("secret-token-xoxb-should-never-leak")


SECRET_TOKEN = "xoxb-fake-secret-value-should-never-appear"


def test_health_check_passes_with_working_client(monkeypatch, capsys):
    monkeypatch.setenv("SLACK_BOT_TOKEN", SECRET_TOKEN)
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-fake-secret-value")

    report = run_startup_health_check(_FakeClientOk())

    assert report.bot_token_present is True
    assert report.auth_ok is True
    assert report.auth_team == "Ledger"
    assert report.model_api_key_present is True
    assert report.model_api_key_source == "OPENROUTER_API_KEY"

    captured = capsys.readouterr()
    assert SECRET_TOKEN not in captured.out
    assert SECRET_TOKEN not in captured.err
    assert "or-fake-secret-value" not in captured.out
    assert "or-fake-secret-value" not in captured.err


def test_health_check_never_leaks_token_on_failure(monkeypatch, caplog):
    monkeypatch.setenv("SLACK_BOT_TOKEN", SECRET_TOKEN)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    report = run_startup_health_check(_FakeClientFails())

    assert report.bot_token_present is True
    assert report.auth_ok is False
    assert report.model_api_key_present is False
    assert any("auth.test failed" in w for w in report.warnings)

    # The failure warning captures the exception class name only, never the
    # raw exception message (which could carry the secret token).
    for warning in report.warnings:
        assert SECRET_TOKEN not in warning

    for record in caplog.records:
        assert SECRET_TOKEN not in record.getMessage()


def test_health_check_missing_bot_token_warns_but_does_not_raise(monkeypatch):
    monkeypatch.delenv("SLACK_BOT_TOKEN", raising=False)

    report = run_startup_health_check(None)

    assert report.bot_token_present is False
    assert any("SLACK_BOT_TOKEN" in w for w in report.warnings)


def test_health_check_reads_manifest_scopes(monkeypatch, tmp_path):
    manifest = {
        "oauth_config": {
            "scopes": {
                "bot": ["search:read.public", "canvases:read"],
                "user": ["search:read.private"],
            }
        }
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest))

    cwd = os.getcwd()
    os.chdir(tmp_path)
    try:
        report = run_startup_health_check(None)
    finally:
        os.chdir(cwd)

    assert report.rts_user_scope_capable is True
    assert report.rts_action_token_capable is True
    assert report.canvas_scope_present is True


def test_run_startup_health_check_safely_never_raises(monkeypatch):
    class _Boom:
        def auth_test(self):
            raise RuntimeError("boom")

    monkeypatch.setenv("SLACK_BOT_TOKEN", SECRET_TOKEN)
    report = run_startup_health_check_safely(_Boom())
    assert report is not None
    assert report.auth_ok is False
