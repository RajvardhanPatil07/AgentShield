# Enterprise delivery service

Deploy one Linux process per tenant and destination on private infrastructure.
The service accepts proposed plain-text messages, applies deterministic checks,
requires independent human approval, and delivers to a configured HTTPS webhook
or Resend account. The review console is served at the origin root. Its static
shell is public to that network. Queue data and decisions require access tokens.
Keep the public website, laptop app, and model outside this service account.
Remove their direct access to provider credentials and provider egress.

## Provision

1. Follow the [systemd installation guide](systemd.md). Install from the extracted
   server bundle, verify its digest against an independently trusted copy, and
   review the unit before enabling it. An adjacent checksum alone cannot prove origin.
2. Use [issuer-managed access tokens](identity.md). Require MFA for human
   operators at the issuer. Give workload identities only the agent role.
   Configure an [independent audit collector](audit-sink.md) with protected
   retention and event ID deduplication. A general logging endpoint needs an
   adapter implementing the acknowledgment contract.
3. Set the following config.json in AGENTSHIELD_SECRETS. Replace every example
   address. Give each tenant a separate OS account, storage volume, secrets,
   origin, API audience and provider credential. Use encrypted disks, a private
   network, ingress rate limits, and outbound allowlists for the exact services.
   Configure provider quotas independently of the daily reservation cap.

```json
{
  "tenant": "example",
  "origin": "https://delivery.example.com:8443",
  "issuer": "https://identity.example.com",
  "jwks_url": "https://identity.example.com/keys",
  "audience": "agentshield-example",
  "audit_url": "https://audit.example.com/events",
  "daily_limit": 25,
  "destination": {"kind": "webhook", "url": "https://hooks.example.com/approved"}
}
```

For Resend use a destination such as
`{"kind":"email","sender":"updates@example.com","recipient":"team@example.com"}`.
Provision provider.token and audit.token as distinct high-entropy bearer values
of at least 16 characters. Generate storage.key once with Fernet.generate_key()
and store the resulting bytes in the secret manager. Never regenerate it at boot.
Drain or revoke proposals before changing configuration. The storage key is bound to the existing ledger and is never automatically rotated. Restore the original key from the secret manager; if unavailable, use the explicit paused offline restore process, which removes encrypted payloads and permits binding a newly provisioned key.
The audit URL is bound to the existing database. Plan any migration with the collector owner.

## Verify and operate

- Check /healthz for process liveness. /readyz requires a successful sweep,
  fewer than 100 outstanding events, an acknowledgment within 60 seconds, and
  an available storage key.
  Startup and roughly 30-second heartbeat events exercise the audit path.
  Readiness does not test the issuer or send a provider message.
- POST /outbox/requests with an agent bearer token, JSON content type and a
  body like `{"id":"434d0bac-242c-4fa4-87fc-5f55866dc577","message":"Meeting moved to Friday"}`.
  Use a fresh UUID for each proposal. A 201 can indicate either blocked or pending.
  Limit requests to 32 KiB and messages to 4,000 characters. The queue accepts
  at most 500 submissions per rolling hour. Pending proposals expire in ten minutes.
- Open the configured origin and enter a short-lived operator access token from
  the issuer. This console uses manual token entry, with a five-minute in-memory
  session. Review the exact message and destination. Approval authorizes a real
  provider call. The same issuer subject cannot review its own request.
- A reservation consumes a UTC daily slot if provider dispatch occurs or its
  outcome is uncertain. Before dispatch, the service drains the collector backlog
  toward the exact approved sending event, up to eight batches of 100 within a
  20-second approval window (individual network operations also have timeouts).
  A confirmed pre-dispatch audit hold consumes the proposal but releases the daily
  slot; it never retries the provider. Resolve the outage, submit a fresh UUID,
  and require a new independent approval. A crash before recording the hold leaves
  an unknown reservation for reconciliation, not a free retry. Provider idempotency
  keys are tenant:UUID. Require webhook receivers to honor them. Acceptance is a
  provider response, not proof of final delivery.
- If the storage key is missing, malformed or does not match the ledger, the metadata-only
  queue, pause and revoke controls still work, but no new proposal or dispatch can
  proceed. Insecure key file permissions or links still prevent startup. No key is
  created or modified in recovery-only mode. Individual corrupt ciphertexts appear as unreadable, with no message
  content. Restore the original private key and restart. An independent operator
  may recover a decryptable, unexpired request for **fresh review**, then separately
  approve it; nothing is sent automatically. Deny or pause to erase quarantined
  ciphertext, or let its original ten-minute expiry erase it. Healthy records remain
  reviewable when only an individual ciphertext is corrupt.
- Monitor GET /outbox/ops with an operator token. Alert on failed sweeps, backlog,
  unknown outcomes, audit holds, unreadable requests, unavailable storage key,
  disk pressure and exhausted quotas. `audit_ready` reports the same diagnostic
  gate as `/readyz`; a healthy backlog above the readiness threshold can still be
  drained during an approved send. Inspect
  /outbox/audit for up to 10,000 local events. The response declares retained
  count, whether additional older pages exist, and the stable export anchor.
  Continue with GET /outbox/audit/page?anchor=...&before=...&limit=1000 using
  the returned next_before. Individual pages include a content SHA-256 checksum
  (not a cryptographic signature). Exports cover retained history only; the
  service trims acknowledged journal history after 90 days except the last sequence. Request IDs, actor
  hashes, status and other request metadata persist for deduplication. Establish
  lifecycle policies for that database, collector and backups before rollout.
- Pause and revoke pending work on incident. Reserved calls may complete. Check
  provider records before reconciling unknown sends after 60 seconds. Resume
  requires resolving all unknown and in-flight requests. Never replay blindly.
  Follow [offline recovery](recovery.md) with AGENTSHIELD_SECRETS set for the
  storage-key separation check. Reconcile events since the snapshot before
  resuming. Restore into a new directory and retain the paused original for rollback.

## Rollout gates

Run a synthetic pilot against the actual issuer, collector and a dedicated test
destination. Confirm wrong-tenant refusal, collector outage behavior, pause,
rotation, backup restore, disk capacity and rollback to the previously verified
release. Require independent security review and representative load tests.
This design uses local SQLite with serialized dispatch. It does not support
active-active replicas, shared network filesystems, seamless SSO login, or
automatic provider reconciliation. Sensitive-data detection covers selected
patterns only. A compromised host or an agent with separate tool credentials
can bypass the controls. Do not claim compliance or high availability from
local tests.
