"""Provider adapters for the local workspace. No refresh tokens or automatic retries."""

import base64
import hashlib
import json
import os
import re
import secrets
from dataclasses import dataclass
from email.message import EmailMessage
from email.policy import SMTP
from urllib.parse import urlencode

import httpx

ORIGIN = "http://127.0.0.1:18791"
CALLBACK = ORIGIN + "/account"
# Public settings shared with deploy/portal/config.js. Supabase owns the OAuth secret.
AUTH_URL = "https://qxhwgpzdqmvqqvojquma.supabase.co/auth/v1"
PUBLISHABLE_KEY = "sb_publishable_Qclis3T9DEbd_BmW71RvTg_Apxmi4py"
SCOPES = {
    "gmail": "https://www.googleapis.com/auth/gmail.send",
    "drive": "https://www.googleapis.com/auth/drive.file",
}
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
DRIVE = "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart"
SLACK = "https://slack.com/api/chat.postMessage"
SUBJECT = "AgentShield · Approved message"


@dataclass(frozen=True)
class Account:
    email: str
    subject: str
    token: str
    lifetime: int


def encode(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _response_object(response):
    """A provider's HTTP success is not sufficient evidence of a valid acknowledgement."""
    response.raise_for_status()
    try:
        if len(response.content) > 65536:
            raise ValueError
        value = response.json()
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError("Invalid provider response") from None
    if not isinstance(value, dict) or "error" in value:
        raise ValueError("Invalid provider response")
    return value


def _visible_string(value, limit):
    return (
        isinstance(value, str)
        and 1 <= len(value) <= limit
        and all(33 <= ord(c) <= 126 for c in value)
    )


class Providers:
    def __init__(self, transport=None):
        self.client_id = os.getenv("SHIELD_GOOGLE_CLIENT_ID")
        self.secret = os.getenv("SHIELD_GOOGLE_CLIENT_SECRET")
        self.slack_token = os.getenv("SHIELD_SLACK_BOT_TOKEN")
        self.channel = os.getenv("SHIELD_SLACK_CHANNEL", "")
        self.http = httpx.AsyncClient(transport=transport, trust_env=False, timeout=12)

    @property
    def google_ready(self):
        return bool(self.client_id) == bool(self.secret)

    @property
    def slack_ready(self):
        return bool(self.slack_token and re.fullmatch(r"[CGD][A-Z0-9]{8,20}", self.channel))

    def authorize(self, service, state, verifier):
        if not self.client_id:
            return (
                AUTH_URL
                + "/authorize?"
                + urlencode(
                    {
                        "provider": "google",
                        "redirect_to": CALLBACK,
                        "scopes": "openid " + SCOPES[service],
                        "prompt": "select_account consent",
                        "code_challenge_method": "s256",
                        "code_challenge": encode(hashlib.sha256(verifier.encode()).digest()),
                    }
                )
            )
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(
            {
                "client_id": self.client_id,
                "response_type": "code",
                "redirect_uri": CALLBACK,
                "scope": "openid email " + SCOPES[service],
                "access_type": "online",
                "state": state,
                "prompt": "select_account consent",
                "code_challenge_method": "S256",
                "code_challenge": encode(hashlib.sha256(verifier.encode()).digest()),
            }
        )

    async def connect(self, service, code, verifier):
        if service not in SCOPES:
            raise ValueError("Unknown Google scope")
        if self.client_id:
            response = await self.http.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "grant_type": "authorization_code",
                    "client_id": self.client_id,
                    "client_secret": self.secret,
                    "redirect_uri": CALLBACK,
                    "code_verifier": verifier,
                },
            )
            result = _response_object(response)
            scope = result.get("scope")
            if not isinstance(scope, str) or SCOPES[service] not in scope.split():
                raise ValueError("Missing grant")
            token = result.get("access_token")
        else:
            response = await self.http.post(
                AUTH_URL + "/token?grant_type=pkce",
                headers={"apikey": PUBLISHABLE_KEY},
                json={"auth_code": code, "code_verifier": verifier},
            )
            result = _response_object(response)
            token = result.get("provider_token")
        lifetime = result.get("expires_in")
        if (
            not _visible_string(token, 8192)
            or type(lifetime) is not int
            or not 30 < lifetime <= 604800
        ):
            raise ValueError("Invalid Google access credentials")
        identity = _response_object(
            await self.http.get(
                "https://openidconnect.googleapis.com/v1/userinfo",
                headers={"Authorization": "Bearer " + token},
            )
        )
        email, subject = identity.get("email"), identity.get("sub")
        if (
            identity.get("email_verified") is not True
            or not _visible_string(email, 254)
            or not re.fullmatch(r"[A-Za-z0-9._+%-]+@[A-Za-z0-9.-]+", email)
            or not _visible_string(subject, 255)
        ):
            raise ValueError("Verified account required")
        return Account(email, subject, token, lifetime)

    async def deliver(self, service, account, body):
        if service == "slack":
            if not self.slack_ready:
                raise ValueError("No Slack destination")
            response = await self.http.post(
                SLACK,
                headers={"Authorization": "Bearer " + self.slack_token},
                json={
                    "channel": self.channel,
                    "text": body,
                    "mrkdwn": False,
                    "unfurl_links": False,
                    "unfurl_media": False,
                },
            )
            data = _response_object(response)
            timestamp = data.get("ts")
            return (
                data.get("ok") is True
                and data.get("channel") == self.channel
                and isinstance(timestamp, str)
                and len(timestamp) <= 64
                and re.fullmatch(r"[0-9]+\.[0-9]+", timestamp) is not None
            )
        headers = {"Authorization": "Bearer " + account.token}
        if service == "gmail":
            message = EmailMessage(policy=SMTP)
            message["To"] = message["From"] = account.email
            message["Subject"] = SUBJECT
            message.set_content(body)
            response = await self.http.post(
                GMAIL, headers=headers, json={"raw": encode(message.as_bytes())}
            )
        elif service == "drive":
            boundary = secrets.token_hex(20)
            headers["Content-Type"] = "multipart/related; boundary=" + boundary
            meta = json.dumps(
                {"name": "AgentShield-" + boundary[:8] + ".json", "mimeType": "application/json"}
            )
            content = f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{meta}\r\n--{boundary}\r\nContent-Type: application/json\r\n\r\n{body}\r\n--{boundary}--\r\n"
            response = await self.http.post(DRIVE, headers=headers, content=content)
        else:
            raise ValueError("Unknown provider")
        return _visible_string(_response_object(response).get("id"), 512)
