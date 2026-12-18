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
