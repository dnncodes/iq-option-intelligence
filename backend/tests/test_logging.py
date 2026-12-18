import logging

from app.logging_setup import RedactingFilter, redact, register_secret


def test_registered_secret_is_masked():
    register_secret("abc-session-123456")
    assert "abc-session-123456" not in redact("connected with abc-session-123456 ok")


def test_key_value_credentials_are_masked():
    out = redact('login ssid=ddaba37e768ed0a4 password: "pw12345" done')
    assert "ddaba37e768ed0a4" not in out
    assert "pw12345" not in out


def test_bearer_token_is_masked():
    assert "tok123xyz" not in redact("Authorization: Bearer tok123xyz")


def test_filter_redacts_formatted_record(caplog):
    register_secret("format-secret-98765")
    logger = logging.getLogger("test.redaction")
    logger.addFilter(RedactingFilter())
    with caplog.at_level(logging.INFO, logger="test.redaction"):
        logger.info("value=%s", "format-secret-98765")
    assert "format-secret-98765" not in caplog.text
