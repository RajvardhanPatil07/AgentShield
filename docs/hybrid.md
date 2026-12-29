# Local, Cloud and Hybrid workspaces

Open **Connections** in the workspace dashboard. The offline Rust competition lab is independent. Its evidence and simulations are never uploaded.

| Mode | Where requests run | What crosses the network |
| --- | --- | --- |
| Local (default) | Local sandbox | No device synchronization. Any queue from a previous pairing stays paused. |
| Cloud | Separate authenticated server sandbox | Requests submitted in that browser workspace are processed and stored on the server. Device sync pauses. |
| Hybrid | Local sandbox | A device name at pairing, then heartbeats and new request status changes with a timestamp and random event ID. |

The cloud inbox is separate from device monitoring. Switching modes does not migrate requests, grants or credentials. A cloud operator cannot approve a local request or execute commands on a device. Sync excludes messages, targets, tool inputs, the live delivery outbox and prior history. Use synthetic examples.

## Hosted team portal

The [team portal](https://agentshield-incursion.pages.dev/) is a monitoring service. The downloadable launcher connects to it when the user authorizes Hybrid mode. The Cloud option for this URL opens monitoring only. The separate hosted sandbox inbox described above is available with the FastAPI service below. See the [portal release guide](../deploy/portal/README.md) for details.

## Run both services on a Mac

In the repository with dependencies installed, run each command in its own terminal.

```sh
.venv/bin/python -m scripts.cloud_preview
```

```sh
AGENTSHIELD_CLOUD_URL=http://127.0.0.1:8049 .venv/bin/python -m uvicorn agentshield.local:app --host 127.0.0.1 --port 8048 --no-proxy-headers
```

1. Open [Cloud preview](http://127.0.0.1:8049/). Sign in with the contents of `~/.agentshield/cloud-preview/operator.key`. The preview generates this private file and a separate read-only `viewer.key` on first start. Keep both private. The preview is for a trusted single-user machine only.
2. Choose **Connections → Create pairing code**. A code expires after five minutes and works once. Generating a new one invalidates the old code.
3. Open [device connections](http://127.0.0.1:8048/#connection), choose **Hybrid**, enter the device name and code, and select **Pair and enable Hybrid**.
4. Create a request under **Samples** on the device. Cloud **Connections** shows the last ten changes per device. The sender and monitor each refresh every ten seconds. After 35 seconds without contact, the monitor marks the device inactive.
5. Stop the preview and create another local request. Restart the preview and sign in again. The pending count falls as events are acknowledged. Reopening the device dashboard is unnecessary while its server runs.

**Use Local** pauses synchronization. **Disconnect device** removes the local token and queued events. **Revoke device** on the server deletes its remote history and rejects further uploads. A revoked device switches back to Local on its next sync. Disconnect before pairing again.

## Host a private workspace

Run a single service process per workspace behind an HTTPS reverse proxy. Set the following environment variables in the service's secret manager.

- `AGENTSHIELD_AUTH=on`
- `AGENTSHIELD_AUTH_ORIGIN` set to the exact public HTTPS origin without a trailing slash
- `AGENTSHIELD_OPERATOR_KEY` and `AGENTSHIELD_VIEWER_KEY` set to distinct randomly generated secrets of at least 32 ASCII characters
- `AGENTSHIELD_CLOUD_DATA` set to a persistent private directory for the cloud inbox and device database

Leave `AGENTSHIELD_LOOPBACK_PREVIEW` unset. Preserve the original Host header and forward the HTTPS scheme only from the trusted proxy. For a proxy on the same host, run the following command.

```sh
python -m uvicorn agentshield.cloud:create_app --factory --host 127.0.0.1 --port 8049 --proxy-headers --forwarded-allow-ips=127.0.0.1
```

Set `AGENTSHIELD_CLOUD_URL` to that same HTTPS origin when starting the local service. Local mode works without a cloud address. Disconnect before changing origins. The device keeps a bearer credential in its private workspace SQLite file. Protect the data directories and backups. Server sessions are in memory and expire on restart. This implementation uses shared operator and viewer roles for a single workspace, not individual tenant accounts. Event records persist until revocation. Plan storage and retention before opening access to other people.

Run `python -m pytest tests/test_hybrid.py` for the authentication, queue recovery, privacy and revocation tests.
