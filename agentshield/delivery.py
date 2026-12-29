"""Send an approved message to an operator-configured destination."""

from urllib.parse import urlsplit

import httpx

_RESEND_URL = "https://api.resend.com/emails"
_TIMEOUT = httpx.Timeout(5.0, connect=3.0)
_EMAIL_SUBJECT = "AgentShield approved message"


def _header_value(value: object) -> bool:
    return isinstance(value, str) and bool(value) and all("!" <= ch <= "~" for ch in value)


def _email_address(value: object) -> bool:
    if not _header_value(value) or not isinstance(value, str):
        return False
    parts = value.split("@")
    return len(parts) == 2 and all(parts) and not any(ch in value for ch in ",;<>\\")


def validate(config: dict) -> None:
    """Validate a delivery destination without exposing values in errors."""
    if not isinstance(config, dict):
        raise ValueError("Invalid delivery configuration.")

    kind = config.get("kind")
    token = config.get("token")
    if token is not None and not _header_value(token):
        raise ValueError("Invalid delivery token.")

    if kind == "email":
        if not token or not all(
            _email_address(config.get(field)) for field in ("sender", "recipient")
        ):
            raise ValueError("Email delivery requires a token and two email addresses.")
        return

    if kind != "webhook":
        raise ValueError("Unsupported delivery provider.")

    url = config.get("url")
    if not isinstance(url, str) or "\\" in url or any(ch.isspace() or ord(ch) < 32 for ch in url):
        raise ValueError("Invalid webhook URL.")
    try:
        parts = urlsplit(url)
        host = parts.hostname
        port = parts.port
    except ValueError:
        raise ValueError("Invalid webhook URL.") from None
    if not host or port == 0 or parts.username is not None or "?" in url or "#" in url:
        raise ValueError("Invalid webhook URL.")
    if parts.scheme == "https":
        return
    if parts.scheme != "http" or host != "127.0.0.1":
        raise ValueError("Webhooks require HTTPS or the literal HTTP loopback address.")


def send(config: dict, request_id: str, message: str) -> str:
    """Return the provider's disposition, without reading the response body."""
    try:
        validate(config)
    except ValueError:
        return "rejected"
    if not _header_value(request_id) or len(request_id) > 256 or not isinstance(message, str):
        return "rejected"

    headers = {"Idempotency-Key": request_id}
    if token := config.get("token"):
        headers["Authorization"] = f"Bearer {token}"

    if config["kind"] == "email":
        url = _RESEND_URL
        payload = {
            "from": config["sender"],
            "to": [config["recipient"]],
            "subject": _EMAIL_SUBJECT,
            "text": message,
        }
    else:
        url = config["url"]
        payload = {"request_id": request_id, "message": message}

    try:
        with httpx.Client(timeout=_TIMEOUT, trust_env=False, follow_redirects=False) as client:
            with client.stream("POST", url, headers=headers, json=payload) as response:
                status = response.status_code
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError):
        return "unknown"

    if 200 <= status < 300:
        return "accepted"
    if 400 <= status < 500 and status not in {408, 409, 429}:
        return "rejected"
    return "unknown"
