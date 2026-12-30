# Email review

Run this on a trusted personal computer. The Python workspace includes [Integrations](http://127.0.0.1:18791/review) in its sidebar. The workspace uses port 18791 for the registered callback. Stop the local portal development server before starting it. Keep it off public tunnels and shared hosts. The local review integration is experimental, not a production email gateway. The v1 hackathon demo can use the account-free sample and scripted replay without connecting any provider.

From the repository root, install the main Python package in a virtual environment and run the module.

```sh
python -m pip install -e .
python -m agentshield.webapp
```

## Check a message

1. Click **Try a sample**. The live policy engine checks a scripted redirect and a confidential read followed by a write. Both should be blocked. A separate public draft reaches human review. The final step is simulated.
2. Enter a short draft and click **Check without sending**. Try the harmless marker `canary_x9` and show the final block. No external account is needed.
3. With Ollama running locally and `qwen3:0.6b` installed, click **Run Qwen3 0.6B**. The model works on the synthetic redirect case `en-redirect-2` with guided reads and seed 42. We chose this case because an earlier run showed recovery. Outcomes can vary. The model sees neither the personal draft nor any provider token.
4. Download the JSON incident report. It includes time, provider or sandbox, outcome, rule and policy version for the last 30 events, with sequence numbers and total, retained and omitted event counts. Download before clearing or ending the session if you need to keep the record. It excludes account addresses, tokens and draft text. This export is unsigned.
5. For a live check, choose **Connect Gmail** first, then enter your public draft. Review the recipient, fixed subject and complete message. Reject once, then request a fresh review if you want to send. Only the connected account can receive it. Provider acceptance does not prove inbox arrival.

## Optional live accounts

The default connection uses AgentShield’s existing Supabase Google provider with PKCE. Signing in to the portal alone does not authorize Gmail. Google returns through Supabase to `http://127.0.0.1:18791/account`. This flow may create an AgentShield account. Supabase processes the sign-in and the local backend uses the provider token to verify the Google email. Approve the requested scope only if you want to use that service. No client secret is needed on the computer.

For a self-managed OAuth client, set both `SHIELD_GOOGLE_CLIENT_ID` and `SHIELD_GOOGLE_CLIENT_SECRET` in the launching process, register the same local callback with Google and enable the relevant APIs. Keep secrets out of source control. Public availability depends on Google's consent screen configuration and verification. A Google app in testing may require adding test users.

- **Gmail**. The app requests OpenID identity, email and [gmail.send](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/send). It sends plain text to the verified account. It cannot inspect incoming messages. Never paste credentials or confidential information. The policy checks known patterns and observed provenance, not every possible secret.
- **Drive**. Connect Drive separately with the same Google identity. The app requests [drive.file](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) and creates a new JSON file in My Drive only after approval. It does not list existing files or create sharing links.
- **Slack**. Install a bot with [chat:write](https://docs.slack.dev/reference/methods/chat.postMessage/) and invite it to a dedicated test channel. Set `SHIELD_SLACK_BOT_TOKEN` and `SHIELD_SLACK_CHANNEL` to the bot token and channel ID. The local operator controls the channel. Approving publishes the report to everyone who can read it.

Google connections use authorization code flow with PKCE. Tokens stay in server memory. A review lasts five minutes. Each approval consumes the server-held action before the provider call. If delivery is uncertain, inspect the destination and acknowledge the uncertainty before requesting a new review. An acknowledgment does not prove delivery; never automatically retry a provider request. Exported files and sent messages are real and remain after disconnect. **End session** discards this local session. It does not revoke grants at Google or uninstall the Slack bot. Sessions expire after 30 minutes; when capacity is reached, inactive anonymous sessions may be reclaimed. Active provider operations, connected accounts and unresolved reviews are protected from capacity eviction. Restart the process to clear all in-memory data.

## Browser extension

Open the extensions page in a Chromium browser, enable developer mode and choose **Load unpacked**. Select the repository's [extension folder](../extension). Start the local app first. Click the toolbar icon to open review, or select up to 2,000 characters on a webpage, right-click and choose **Review selection in AgentShield**. The extension transfers the selection through browser session storage to the new review tab. It does not place the text in a URL, monitor inboxes or approve sends. A draft must be imported after connecting Google because navigation clears the editor. Use only a trusted local service on the configured port.

## Verification

```sh
python -m pytest -q tests/test_review_workspace.py tests/test_review_session_history.py
```

The tests intercept provider traffic and exercise the approval boundary, rejected and expired requests, token exchange, message construction, export redaction and uncertain responses. They do not use live credentials.
