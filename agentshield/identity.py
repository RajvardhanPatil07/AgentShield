"""Verify enterprise access tokens against a configured issuer and key source."""

import hashlib
import json
import threading
import time
from urllib.parse import urlsplit

import httpx
import jwt

_CACHE_TTL = 300
_MIN_REFRESH_INTERVAL = 10
_MAX_JWKS_BYTES = 64 * 1024
_MAX_KEYS = 32
_MAX_TOKEN_LENGTH = 16 * 1024
_MAX_TOKEN_AGE = 3600
_REQUIRED_CLAIMS = ["iss", "aud", "exp", "iat", "sub", "tenant_id", "agentshield_role"]


class Identity:
    def __init__(self, issuer: str, audience: str, jwks_url: str, tenant: str):
        if not all(
            isinstance(value, str) and value and len(value) <= 2048
            for value in (issuer, audience, jwks_url, tenant)
        ):
            raise ValueError("Invalid identity configuration.")
        for value in (issuer, jwks_url):
            try:
                url = urlsplit(value)
                parsed = httpx.URL(value)
                if (
                    url.scheme != "https"
                    or not url.hostname
                    or url.username is not None
                    or url.port == 0
                    or "#" in value
                    or "\\" in value
                    or any(ord(ch) <= 32 or ord(ch) == 127 for ch in value)
                    or parsed.scheme != "https"
                ):
                    raise ValueError
            except (ValueError, httpx.InvalidURL):
                raise ValueError("Invalid identity issuer or key source.") from None
        self.issuer = issuer
        self.audience = audience
        self.jwks_url = jwks_url
        self.tenant = tenant
        self._lock = threading.Lock()
        self._keys = {}
        self._expires = 0.0
        self._next_refresh = 0.0

    def _fetch_keys(self):
        deadline = time.monotonic() + 8
        with (
            httpx.Client(
                timeout=httpx.Timeout(3.0),
                trust_env=False,
                follow_redirects=False,
            ) as client,
            client.stream(
                "GET",
                self.jwks_url,
                headers={"Accept": "application/json", "Accept-Encoding": "identity"},
            ) as response,
        ):
            response.raise_for_status()
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise ValueError
            body = bytearray()
            for chunk in response.iter_bytes():
                if time.monotonic() > deadline or len(body) + len(chunk) > _MAX_JWKS_BYTES:
                    raise ValueError
                body.extend(chunk)

        document = json.loads(body)
        if not isinstance(document, dict):
            raise ValueError
        entries = document.get("keys")
        if not isinstance(entries, list) or not 1 <= len(entries) <= _MAX_KEYS:
            raise ValueError
        keys = {}
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError
            if (
                entry.get("kty") != "RSA"
                or entry.get("alg", "RS256") != "RS256"
                or entry.get("use", "sig") != "sig"
                or ("key_ops" in entry and entry["key_ops"] != ["verify"])
            ):
                continue
            kid = entry.get("kid")
            if not isinstance(kid, str) or not 1 <= len(kid) <= 256 or kid in keys:
                raise ValueError
            # Load only public key components, even if the endpoint supplied private members.
            key = jwt.algorithms.RSAAlgorithm.from_jwk(
                {part: entry[part] for part in ("kty", "n", "e")}
            )
            if not 2048 <= key.key_size <= 4096:
                raise ValueError
            keys[kid] = key
        if not keys:
            raise ValueError
        return keys

    def _key(self, kid):
        with self._lock:
            now = time.monotonic()
            if now < self._expires and kid in self._keys:
                return self._keys[kid]
            if now < self._next_refresh:
                raise ValueError
            self._next_refresh = now + _MIN_REFRESH_INTERVAL
            self._keys = self._fetch_keys()
            self._expires = time.monotonic() + _CACHE_TTL
            return self._keys[kid]

    def verify(self, token: str) -> tuple[str, str]:
        """Return an opaque issuer-scoped actor and its authorized role."""
        try:
            if not isinstance(token, str) or not 1 <= len(token) <= _MAX_TOKEN_LENGTH:
                raise ValueError
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")
            if (
                header.get("alg") != "RS256"
                or header.get("typ") not in ("at+jwt", "application/at+jwt")
                or "crit" in header
                or not isinstance(kid, str)
                or not 1 <= len(kid) <= 256
            ):
                raise ValueError
            claims = jwt.decode(
                token,
                self._key(kid),
                algorithms=["RS256"],
                issuer=self.issuer,
                audience=self.audience,
                options={"require": _REQUIRED_CLAIMS},
            )
            role = claims["agentshield_role"]
            subject = claims["sub"]
            if (
                type(claims["exp"]) is not int
                or type(claims["iat"]) is not int
                or not 0 < claims["exp"] - claims["iat"] <= _MAX_TOKEN_AGE
                or not isinstance(subject, str)
                or not 1 <= len(subject) <= 512
                or claims["tenant_id"] != self.tenant
                or role not in ("agent", "operator")
            ):
                raise ValueError
            actor = hashlib.sha256(
                json.dumps([self.issuer, subject], separators=(",", ":")).encode("ascii")
            ).hexdigest()
            return actor, role
        except (
            ValueError,
            TypeError,
            KeyError,
            OverflowError,
            RecursionError,
            jwt.PyJWTError,
            httpx.HTTPError,
            httpx.InvalidURL,
        ):
            raise ValueError("Invalid enterprise credential.") from None
