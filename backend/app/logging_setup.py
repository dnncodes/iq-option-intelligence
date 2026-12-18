"""Centralised logging with secret redaction.

Every record passes through RedactingFilter, which masks registered secret
values and common credential patterns before any handler writes them.
"""

from __future__ import annotations

import logging
import re
import threading

_REDACTED = "***REDACTED***"

# key=value / "key": "value" style fragments for credential-like fields.
# Bearer tokens are matched first so the generic key/value pattern never
# consumes the word "Bearer" and leaves the token itself behind.
_PATTERNS = [
    re.compile(r"(?i)(bearer\s+)([A-Za-z0-9._\-]+)"),
    re.compile(
        r"(?i)(ssid|password|passwd|secret|token|api[_-]?key|authorization)"
        r"(\"?\s*[:=]\s*\"?)([^\s\"',}&]+)"
    ),
]

_secrets: set[str] = set()
_lock = threading.Lock()


def register_secret(value: str | None) -> None:
    """Register a raw secret value so any occurrence is masked in logs."""
    if value and len(value) >= 6:
        with _lock:
            _secrets.add(value)


def redact(text: str) -> str:
    with _lock:
        known = sorted(_secrets, key=len, reverse=True)
    for secret in known:
        text = text.replace(secret, _REDACTED)
    for pattern in _PATTERNS:
        if pattern.groups == 3:
            text = pattern.sub(lambda m: f"{m.group(1)}{m.group(2)}{_REDACTED}", text)
        else:
            text = pattern.sub(lambda m: f"{m.group(1)}{_REDACTED}", text)
    return text


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        record.msg = redact(message)
        record.args = ()
        return True


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    handler.addFilter(RedactingFilter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
