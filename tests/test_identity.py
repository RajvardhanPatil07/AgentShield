import json
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from agentshield import identity

ISSUER = "https://issuer.example.test"
JWKS = "https://keys.example.test/jwks"
AUDIENCE = "agentshield-api"


@pytest.fixture(scope="module")
def signing_keys():
    return [rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2)]


def jwk(private, kid):
    return {
        **json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key())),
        "kid": kid,
        "use": "sig",
        "alg": "RS256",
    }


def token(private, kid="initial", token_type="at+jwt", **changes):
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": "account@example.test",
        "tenant_id": "tenant-one",
        "agentshield_role": "agent",
        "iat": now - 10,
        "exp": now + 120,
    }
    for name, value in changes.items():
        if value is None:
            del claims[name]
        else:
            claims[name] = value
    return jwt.encode(claims, private, algorithm="RS256", headers={"kid": kid, "typ": token_type})


@pytest.fixture
def provider(monkeypatch, signing_keys):
    original = httpx.Client
    state = {"requests": 0, "response": {"keys": [jwk(signing_keys[0], "initial")]}}

    def handle(request):
        assert request.method == "GET"
        assert str(request.url) == JWKS
        assert "Authorization" not in request.headers
        state["requests"] += 1
        response = state["response"]
        if isinstance(response, httpx.Response):
            return response
        return httpx.Response(200, json=response)

    def mock_client(**kwargs):
        assert not kwargs["trust_env"]
        assert not kwargs["follow_redirects"]
        return original(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(identity.httpx, "Client", mock_client)
    return state


def credentials():
    return identity.Identity(ISSUER, AUDIENCE, JWKS, "tenant-one")


def test_stable_issuer_scoped_actor_with_authorized_roles(provider, signing_keys):
    verifier = credentials()
    actor, role = verifier.verify(token(signing_keys[0]))
    assert len(actor) == 64 and "account" not in actor
    assert role == "agent"
    assert verifier.verify(token(signing_keys[0], agentshield_role="operator")) == (
        actor,
        "operator",
    )
    assert provider["requests"] == 1
    another = identity.Identity("https://other.example.test", AUDIENCE, JWKS, "tenant-one")
    assert another.verify(token(signing_keys[0], iss=another.issuer))[0] != actor


@pytest.mark.parametrize(
    "changes",
    [
        {"iss": "https://another.example.test"},
        {"aud": "other-api"},
        {"exp": 1},
        {"exp": None},
        {"iat": None},
        {"iat": 4_000_000_000},
        {"iat": "100"},
        {"exp": 4_000_000_000},
        {"sub": None},
        {"tenant_id": "tenant-two"},
        {"tenant_id": None},
        {"agentshield_role": "admin"},
        {"agentshield_role": None},
    ],
)
def test_claim_mismatches_refuse(provider, signing_keys, changes):
    access_token = token(signing_keys[0], **changes)
    with pytest.raises(ValueError, match="^Invalid enterprise credential\\.$") as error:
        credentials().verify(access_token)
    assert access_token not in str(error.value)


def test_invalid_signatures_and_algorithm_refuse(provider, signing_keys):
    verifier = credentials()
    with pytest.raises(ValueError):
        verifier.verify(
            jwt.encode(
                {"sub": "test"}, "synthetic-test-key-for-hs256-only", headers={"kid": "initial"}
            )
        )
    assert provider["requests"] == 0
    with pytest.raises(ValueError):
        verifier.verify(token(signing_keys[1]))


def test_key_rotation_and_bounded_miss_requests(provider, signing_keys):
    verifier = credentials()
    old_token = token(signing_keys[0])
    new_token = token(signing_keys[1], kid="rotated")
    verifier.verify(old_token)
    provider["response"] = {"keys": [jwk(signing_keys[1], "rotated")]}
    with pytest.raises(ValueError):
        verifier.verify(new_token)
    assert provider["requests"] == 1
    verifier._next_refresh = 0
    verifier.verify(new_token)
    for kid in ("unknown", "initial", "another"):
        with pytest.raises(ValueError):
            verifier.verify(token(signing_keys[0], kid=kid))
    assert provider["requests"] == 2


def test_expired_cache_refuses_on_failed_refresh(provider, signing_keys):
    verifier = credentials()
    access_token = token(signing_keys[0])
    verifier.verify(access_token)
    verifier._expires = verifier._next_refresh = 0
    provider["response"] = httpx.Response(302, headers={"Location": "https://other.example.test"})
    with pytest.raises(ValueError):
        verifier.verify(access_token)
    assert provider["requests"] == 2


def test_document_limit_and_unpinned_url(provider, signing_keys):
    with pytest.raises(ValueError):
        identity.Identity(ISSUER, AUDIENCE, "http://127.0.0.1/jwks", "tenant-one")
    with pytest.raises(ValueError):
        identity.Identity(ISSUER, AUDIENCE, "https://token@keys.example.test/jwks", "tenant-one")
    provider["response"] = httpx.Response(200, content=b"a" * (1024 * 65))
    with pytest.raises(ValueError):
        credentials().verify(token(signing_keys[0]))


@pytest.mark.parametrize("token_type", [None, "JWT", "id+jwt"])
def test_rejects_tokens_without_access_token_type(provider, signing_keys, token_type):
    with pytest.raises(ValueError):
        credentials().verify(token(signing_keys[0], token_type=token_type))
    assert provider["requests"] == 0


def test_accepts_application_access_token_type(provider, signing_keys):
    assert (
        credentials().verify(token(signing_keys[0], token_type="application/at+jwt"))[1] == "agent"
    )
