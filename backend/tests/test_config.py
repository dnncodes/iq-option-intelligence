import pytest
from pydantic import ValidationError

from app.config import Settings


def test_defaults_keep_market_data_disabled(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    settings = Settings(_env_file=None)
    assert settings.market_data_enabled is False
    assert settings.min_strategy_convergence == 5
    assert settings.data_buffer_size == 100


def test_secrets_are_not_shown_in_repr(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("IQ_SSID", "super-secret-session-value")
    monkeypatch.setenv("IQ_PASSWORD", "hunter2-password")
    settings = Settings(_env_file=None)
    text = repr(settings)
    assert "super-secret-session-value" not in text
    assert "hunter2-password" not in text
    assert settings.iq_ssid is not None
    assert settings.iq_ssid.get_secret_value() == "super-secret-session-value"


def test_endpoint_must_be_wss(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("IQ_WS_ENDPOINT", "ws://insecure.example/echo")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_convergence_bounded_to_seven(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MIN_STRATEGY_CONVERGENCE", "8")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_env_example_holds_no_secret_values_and_keeps_live_features_off():
    """The tracked example file must never carry real credentials or switch anything on.

    Something outside the repository has twice saved a filled-in .env over it. This fails
    loudly, locally and in CI, before such a file can be committed.
    """
    from pathlib import Path

    text = (Path(__file__).resolve().parents[2] / ".env.example").read_text(encoding="utf-8")
    values = {
        line.split("=", 1)[0].strip(): line.split("=", 1)[1].strip()
        for line in text.splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    }
    secrets = ("IQ_SSID", "IQ_EMAIL", "IQ_PASSWORD", "TELEGRAM_BOT_TOKEN",
               "TELEGRAM_CHAT_ID", "APP_SECRET_KEY")
    filled = [name for name in secrets if values.get(name)]
    assert filled == [], f".env.example has values for: {filled}. Restore it with git restore."
    assert values.get("MARKET_DATA_ENABLED") == "false"
    assert values.get("TELEGRAM_ENABLED") == "false"
