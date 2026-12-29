# Approved message delivery

The operator configures the transport and its destination. The approved message
is sent as text to that destination using one HTTPS POST. Use synthetic
messages until the destination and the approval flow have been verified.

- A webhook receives JSON with `request_id` and `message`. It can require an
  optional bearer token. Plain HTTP is accepted only for the literal
  `127.0.0.1` address so a test receiver can run on the same machine.
- Email uses Resend at `https://api.resend.com/emails`. Configure a verified
  sender address, one recipient address, and a Resend API token. The message
  is plain text with the subject “AgentShield approved message.”

Store tokens as operator secrets and provide them through the token field.
Avoid credentials in webhook URLs. Both transports send the approval request ID
in the `Idempotency-Key` header. A webhook must implement its own deduplication
if it processes that header.

An HTTP 2xx response means the endpoint accepted the request. Email acceptance
occurs before final delivery. Most HTTP 4xx responses indicate rejection. A
timeout, disconnect, HTTP 408, 409, 429, or other response outside those groups
leaves the outcome unknown. Check the provider or webhook records before
attempting another delivery. The transport does not retry, follow redirects,
read response bodies, or use environment-configured proxies.
