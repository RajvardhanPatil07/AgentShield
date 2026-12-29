# AgentShield Google OAuth review

Use the project owner account for [AgentShield](https://console.cloud.google.com/auth/verification?project=agentshield-incursion-auth). The project has one web client, AgentShield Web. The audience is external and the publishing status is In production.

The production portal has moved to https://getagentshield.pages.dev/. Verify this property separately and update the Google consent screen links before requesting review. The Supabase callback stays the same.

Search Console verified https://agentshield-incursion.pages.dev/ on 29 December 2026 at 12:36 IST. Keep the verification tag in the hosted homepage build. Google requested a 24-hour delay before retrying the branding check. From 30 December at 12:37 IST, open Branding → View issues → I have fixed the issues → Proceed. Check for new issues and publish verified branding when Google offers that action.

## Recording checklist

Use the [local setup](live-review.md) and a dedicated test account. Keep the consent screen in English. Record the browser and local workspace without unrelated tabs, credentials, callback codes or private mail. Use a harmless message. Get the account owner's permission before sending or uploading.

1. Show the public homepage and privacy link. Explain how local policy checks prevent an agent from sending confidential content.
2. Open Integrations and choose Connect Gmail. Show the project’s unverified warning and the full Google consent screen with the app name, client ID in the authorization request and send permission. The account owner should sign in privately and decide whether to grant access.
3. Check a blocked draft containing canary_x9, then check a public draft. Show the verified self-recipient, subject and body. Reject it and show that no message was sent.
4. Request a fresh review. Approve the harmless self-send and show the provider result. Show only that test message if demonstrating receipt.
5. Show End session. Explain that the user can revoke Google access in their Google Account connections.

Upload the recording as an unlisted YouTube video accessible to Google reviewers. Add the URL in Data Access, retain the saved gmail.send justification and confirm no restricted scopes are listed. After publishing verified branding, use Verification Center → Prepare for verification. Confirm the live callback, scope list, policy and contact details before submitting. Monitor the developer contact inbox for follow-up. Check with a fresh Google account after approval.

[Google sensitive scope verification guide](https://developers.google.com/identity/protocols/oauth2/production-readiness/sensitive-scope-verification)
