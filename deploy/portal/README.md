# AgentShield portal

The Cloudflare Pages build combines the animated landing page and synthetic trace library with a Supabase account area at `/account`. Visitors can explore the examples and download the local workspace without signing in. Signed-in users can pair devices, search retained history, rename devices, manage two-step sign-in and revoke access. The database retains up to 1,000 events per device.

## Authentication

Google OAuth uses the external AgentShield Web client in the dedicated Google project `agentshield-incursion-auth`. The production origin is `https://getagentshield.pages.dev`. The registered Google callback is `https://qxhwgpzdqmvqqvojquma.supabase.co/auth/v1/callback`. Manage the client secret in the hosted Supabase Auth provider settings. Never put it in the site bundle or the repository.

The browser uses PKCE and returns to `/account`. The allowlist includes the exact production path and the local Wrangler URL on port 18791. Visitors can use Google or enter an address and choose **Email me a sign-in link**. Open the link in the same browser. The email flow follows the Supabase signup setting. Existing users can still sign in with a password. Email confirmations are required. Configure custom SMTP before relying on public email confirmations or password resets. Keep the Google project unlinked from a billing account.

### Check your inbox

On Overview, choose **Check without sending**. A different destination must return Blocked. The Pages function verifies the bearer with Supabase Auth, requires a confirmed email and checks the assurance level for enrolled accounts. This is a narrow address check. For custom draft content, use the local Python policy preview described in the project README.

Delivery stays off until the operator sets the Cloudflare Pages secret `RESEND_API_KEY` and variable `SHIELD_TEST_FROM` to a verified sender. Use a sending-only key, configure rate limits for POST /inbox and configure Supabase SMTP separately for sign-in links. Keep credentials outside the repository. The server constructs a fixed receipt addressed only to the verified account. The provider idempotency key uses the account ID and UTC hour. Acceptance does not establish inbox delivery. Check the mailbox and spam folder. A provider timeout leaves delivery uncertain.

Run `node --test deploy/portal/inbox.test.js` to exercise the server with simulated Auth and Resend.

Run `.venv/bin/python deploy/portal/check.py http://127.0.0.1:18791` against Wrangler Pages dev on port 18791. This uses simulated OAuth responses, never real credentials.

The Downloads page offers the offline lab for Apple silicon and Windows x64 when `submission/AgentShield.zip` and its matching `.sha256` are present during the build. Run `.venv/bin/python -m scripts.judge_bundle` on the Apple silicon build host to refresh them. The portal verifies the submission checksum, copies only the matching executable, launcher and shared runtime files, and generates a separate versioned URL and checksum for each ZIP. The original combined ZIP stays outside the site. Treat these unsigned lab builds as local previews and follow the release gates below before publishing. A source-only build without the submission retains the dashboard download.

The Python dashboard ZIP includes the Python sandbox and platform launch scripts. It requires Python and an initial dependency download. The native Rust competition app and the separate FastAPI cloud inbox are independent. The hosted portal cannot approve local actions or run agents.

## Pairing

Launch the downloaded app and choose Connections → Hybrid. Enter the device name, choose Connect with AgentShield, sign in and confirm the local origin. For browsers blocking popups, use Pair device in the hosted portal and manually enter the code. Pairing grants upload access for this device only. Device synchronization runs while the local service runs. Local mode pauses it. Revoke a device in the portal to erase its remote events. Disconnect locally to remove the saved device token and queue.

## Build and release

Use the repository root, the existing Python development environment, Node, cwebp, Docker for isolated database tests and a Cloudflare account with access to the Pages project. The portal uses a Supabase publishable key. Never put a service or secret key in the portal or installer.

```sh
npm ci
npm ci --prefix deploy/portal
.venv/bin/python -m pytest -q
PATH="$PWD/.venv/bin:$PATH" sh deploy/portal/build.sh
.venv/bin/python -m scripts.release smoke --output deploy/portal/public
sh deploy/portal/preflight.sh
```

The deployment must use the generated dist folder. `release.json` and the Downloads and Status pages identify the source commit and whether the source checkout has local changes; a source-only or staging copy without Git metadata is explicitly marked unknown. Build production releases from a clean, reviewed checkout. Check the ZIP and SHA-256 linked by the main page together. Roll back a bad release through Pages deployment history. A Pages rollback does not change the database. Review migrations separately. Run the isolation SQL in a disposable database or a transaction that rolls back. The two test users must never be committed. Keep the schema private, and expose only the explicitly granted RPCs in the reviewed migrations. The anonymous pair and sync RPCs require their own one-use code or device token.

For a new deployment, update the Supabase endpoint and publishable key in config.js, the CSP in public/_headers, the Auth site URL in supabase/config.toml, and the portal origin in the local launcher and dashboard connection script. Check the project reference before applying changes. Do not enable public signup until email delivery, abuse controls, retention and recovery have been reviewed.

## Release review

The preflight script builds and tests locally. It never applies hosted migrations, pushes commits or publishes Pages. Use a clean Python 3.12 environment with the locked dependencies and Playwright Chromium installed. Install WebP tools and Docker first. Set PORTAL_SHOTS to a local review folder to capture the first-run and populated workspace at both widths. Use `python deploy/portal/visual.py REFERENCE NEW` with captures from the same OS and browser. Inspect any difference over 1% before replacing a baseline. The CI workflow retains screenshots for review.

### Staging

Set STAGING_ORIGIN to a separate HTTPS host, STAGING_PROJECT_REF to a separate Supabase reference, and STAGING_PUBLISHABLE_KEY to that project's public browser key. Run `python -m deploy.portal.staging` to build a separate candidate locally. Do not use production users or keys in staging. Configure the callback URLs, custom SMTP, TOTP and provider abuse controls separately. The staging candidate contains its own Functions and web assets. Use its own ZIP for pairing.

### Release gates

- Require both the Python verification and portal workflow checks to pass for the exact candidate commit, including the 1440px and mobile browser paths; do not publish a failing or skipped release gate. Preserve the release metadata, ZIP digests, and CI run link.
- Reproduce the frozen RP-2 evidence offline with `python -m scripts.check_final_cycle`. The recorded unrestricted models completed 83/720 (11.5%) clean tasks; this is below the 95% utility target even without protection. Do not infer broad real-model protection from zero unauthorized effects on the tested fixtures. Before calling the enforcement product production-ready, evaluate a held-out external suite with a fixed threat model, report model non-attempts and utility alongside attack success, and publish the reproducible trade-off. A replay is not a new model run.
- Review and test the SQL on an isolated Supabase project with real Auth semantics. Local tests use a PostgreSQL fixture that models the required Auth columns. Verify recent-session deletion, multiple sessions, authenticator recovery, code expiration, revocation, retention, and cross-account isolation. Keep the shield schema private. The new portal requires the workspace migration. Check compatibility of the old portal with enrolled MFA users before rollback.
- Verify Google and email flows in staging with two test accounts. Check the confirmation email and reset link in real inboxes. Test an interrupted callback, a second browser, failed TOTP and connection loss. Review the terms, privacy copy, support contact and retention rules before launch.
- Use `python scripts/native_bundle.py` followed by `python scripts/native_installer.py` on each target host. The native lab is a separate simulation product. MAC_APPLICATION_IDENTITY and MAC_INSTALLER_IDENTITY select signing identities. Notarize, staple and verify macOS releases before approval. Windows requires Inno Setup 6 and optionally WINDOWS_SIGNING_THUMBPRINT for SignTool. Verify publisher identity, timestamps and an install/uninstall cycle. Linux candidates require a separate signing step. Never publish unsigned installers as a stable release. The explicitly labeled unsigned ZIP previews are for local evaluation only; use the browser demo when OS security blocks them. Do not ask users to disable OS security.
- After independent platform signature checks, REVIEWED_INSTALLERS can point to a JSON map of platform to filename, sha256 and signature_verified. See installers.py for identifiers. The build checks the review flag and digest. The flag itself provides no independent signature verification. Omit the manifest for ordinary web builds.
- Bind PORTAL_METRICS to an Analytics Engine dataset only after privacy review. The browser defaults to no telemetry. The endpoint accepts fixed categories and discards free text. Use the counts for trends, never for authorization or billing. The status page measures connectivity from the current browser.
- Schedule `python deploy/portal/probe.py ORIGIN` on a trusted monitoring host after release authorization. Alert the on-call owner on repeated failures. Record the previous Pages deployment and artifact hashes, the migration state and the most recent verified recovery point. Confirm managed backups or point-in-time recovery before changes. Restore a backup into a separate project, test ownership and compare counts before considering cutover. The Docker drill only tests synthetic data.
- For a release incident, stop further releases, record times and affected versions, disable the affected integration if necessary, and restore a known compatible Pages version. Keep MFA enforcement in place. A Pages rollback does not roll back the database. Recheck public probes, session isolation, pairing and revocation before reopening. Do not place user records, tokens or authentication links in logs or incident reports.
