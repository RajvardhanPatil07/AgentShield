# Enterprise API identity

Configure one trusted HTTPS OAuth issuer, API audience, tenant ID, and HTTPS JWKS URL
per verifier. The verifier requests keys only from that URL, verifies TLS, and
disables environment proxies and redirects. Publish public RSA signing keys
between 2048 and 4096 bits, with distinct key IDs.

Configure the issuer to mint RS256 **access tokens** with a `kid` header, a `typ` of `at+jwt` or `application/at+jwt`, and the
following claims. Keep the API audience dedicated to this API and ensure only
the issuer's authorization policy can assign the tenant and role claims.

| Claim | Required value |
| --- | --- |
| `iss` | Configured issuer, matched exactly |
| `aud` | Configured API audience |
| `sub` | Stable, nonempty issuer-assigned subject |
| `exp`, `iat` | Integer timestamps with issuance before expiry and a lifetime at most one hour |
| `tenant_id` | Configured tenant, matched exactly |
| `agentshield_role` | `agent` or `operator` |

The verifier returns the role and a stable SHA-256 identifier derived from
issuer and subject. The identifier omits the raw subject and is pseudonymous.
Refusals return the same error text regardless of the credential failure.

Keys stay cached for up to five minutes per verifier process. A missing key ID
can trigger an earlier refresh, with attempts spaced at least ten seconds
apart. Rotate with a new key ID, publish it before switching signers, and keep
the old public key published while its access tokens are still valid. Removed
keys may remain usable until the cache refreshes or expires. An expired cache
requires a successful refresh before authentication can continue.
