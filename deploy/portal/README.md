# AgentShield portal

The Cloudflare Pages build combines the animated landing page and synthetic trace library with a Supabase account area at `/account`. Visitors can explore the examples and download the local workspace without signing in. Signed-in users can pair devices, monitor their last ten remote decisions per device and revoke access. The database retains up to 1,000 events per device.

## Authentication

Google OAuth uses the external AgentShield Web client in the dedicated Google project `agentshield-incursion-auth`. The production origin is `https://agentshield-incursion.pages.dev`. The registered Google callback is `https://qxhwgpzdqmvqqvojquma.supabase.co/auth/v1/callback`. Manage the client secret in the hosted Supabase Auth provider settings. Never put it in the site bundle or the repository.

The browser uses PKCE and returns to `/account`. The allowlist includes the exact production path and the local Wrangler URL on port 18791. Google is the public registration path. Existing email users can sign in with a password. Email confirmations are required. Configure custom SMTP before relying on public email confirmations or password resets. Keep the Google project unlinked from a billing account.

Run `.venv/bin/python deploy/portal/check.py http://127.0.0.1:18791` against Wrangler Pages dev on port 18791. This uses simulated OAuth responses, never real credentials.

The ZIP includes the Python sandbox and platform launch scripts. It requires Python and an initial dependency download. The native Rust competition app and the separate FastAPI cloud inbox are independent. The hosted portal cannot approve local actions or run agents.

## Pairing

Launch the downloaded app and choose Connections → Hybrid. Enter the device name, choose Connect with AgentShield, sign in and confirm the local origin. For browsers blocking popups, use Pair device in the hosted portal and manually enter the code. Pairing grants upload access for this device only. Device synchronization runs while the local service runs. Local mode pauses it. Revoke a device in the portal to erase its remote events. Disconnect locally to remove the saved device token and queue.

## Build and release

Use the repository root, the existing Python development environment, Node and a Cloudflare account with access to the Pages project. The portal uses a Supabase publishable key. Never put a service or secret key in the portal or installer.

```sh
npm ci
npm ci --prefix deploy/portal
.venv/bin/python -m pytest -q
PATH="$PWD/.venv/bin:$PATH" sh deploy/portal/build.sh
.venv/bin/python -m scripts.release smoke --output deploy/portal/public
cd deploy/portal
../../node_modules/.bin/wrangler pages deploy dist --project-name agentshield-incursion --branch main
```

The deployment must use the generated dist folder. Check the ZIP and SHA-256 linked by the main page together. Roll back a bad release through Pages deployment history. A Pages rollback does not change the database. Review migrations separately. Run the isolation SQL in a disposable database or a transaction that rolls back. The two test users must never be committed. Keep the schema private, and expose only the five explicitly granted RPCs. The anonymous pair and sync RPCs require their own one-use code or device token.

For a new deployment, update the Supabase endpoint and publishable key in config.js, the CSP in public/_headers, the Auth site URL in supabase/config.toml, and the portal origin in the local launcher and dashboard connection script. Check the project reference before applying changes. Do not enable public signup until email delivery, abuse controls, retention and recovery have been reviewed.
