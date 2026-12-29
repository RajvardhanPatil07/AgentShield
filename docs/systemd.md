# Enterprise API on systemd

Use a Linux system running systemd 247 or later and CPython 3.12. The unit runs
one Uvicorn worker under a dedicated service account and terminates TLS on
IPv4 port 8443. Configure one DNS hostname, such as `delivery.example.com`, and
set the enterprise configuration's `origin` to the exact URL
`https://delivery.example.com:8443`. Use the same hostname in the certificate
and in API calls. Restrict inbound access to the intended clients with the host
firewall. Use a direct connection so client requests arrive without forwarding
headers.

## Install the application

Create an `agentshield` system user and group without a login shell. Place the
release checkout at `/opt/agentshield` and keep its code, assets, and virtual
environment owned by the deployment administrator. The service account needs
read and traversal permissions there. From that directory, install dependencies
into a fresh virtual environment.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --require-hashes --only-binary=:all: -r deploy/requirements.txt
.venv/bin/python -m pip check
```

## Install TLS and application secrets

The unit creates `/var/lib/agentshield` with mode `0700`, owned by the service
account. Preserve this directory across upgrades so the queue and audit state
survive a restart. The service needs write access to it.

Create `/etc/agentshield/secrets` with mode `0700`, owned by the `agentshield`
user and group. Install these service-owned regular files there with mode
`0400` or `0600`:

- `config.json` holds the enterprise settings. Set its origin to the HTTPS URL
  configured above.
- `storage.key` holds the application storage key. Retain it with backups of
  the matching state.
- `provider.token` holds the delivery provider credential.
- `audit.token` holds the audit sink credential.

Put the trusted certificate chain in `/etc/agentshield/tls/fullchain.pem` and
its private key in `/etc/agentshield/tls/privkey.pem`. Use a directory the
service can traverse, such as `root:agentshield` with mode `0750`. Use mode
`0640` and ownership `root:agentshield` for both TLS files. Replace certificates
through the deployment administrator and restart the unit after renewal. The
service reads secrets from disk and receives only their directory paths via
environment variables.

## Start and verify

```sh
sudo install -m 0644 deploy/agentshield.service /etc/systemd/system/agentshield.service
sudo systemd-analyze verify /etc/systemd/system/agentshield.service
sudo systemctl daemon-reload
sudo systemctl enable --now agentshield.service
sudo systemctl status agentshield.service
sudo journalctl -u agentshield.service -n 50 --no-pager
```

From an authorized client, connect with a TLS-verifying client to the configured
origin. Check both health endpoints and confirm that a protected endpoint
returns HTTP 401 without an enterprise access token.

```sh
curl --fail https://delivery.example.com:8443/healthz
curl --fail https://delivery.example.com:8443/readyz
curl --include https://delivery.example.com:8443/outbox/requests
```

Then use a synthetic proposal and separate agent and operator access tokens to
test approval and audit delivery before enabling real messages.

The unit gives the service a writable state directory while keeping the
application and configuration filesystem read-only. It disables access logging,
forwarded-header parsing, WebSockets, and the server identification header.

[systemd execution environment reference](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html)
