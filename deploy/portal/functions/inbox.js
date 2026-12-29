import { url, key } from "../config.js";

const reply = (status, result) =>
  Response.json({ result }, { status, headers: { "Cache-Control": "no-store" } });

// No browser-supplied addresses or message content reach the provider.
export async function onRequestPost({ request, env }) {
  if (request.headers.get("Origin") !== new URL(request.url).origin)
    return reply(403, "origin");
  const authorization = request.headers.get("Authorization") || "";
  if (!/^Bearer [\w-]+\.[\w-]+\.[\w-]+$/.test(authorization))
    return reply(401, "login");
  const length = Number(request.headers.get("content-length"));
  if (!(length > 0 && length <= 512)) return reply(413, "size");
  const input = await request.json().catch(() => null);
  if (!input || Object.keys(input).sort().join() !== "action,target" ||
      !["check", "send"].includes(input.action) || typeof input.target !== "string")
    return reply(400, "invalid");
  let user;
  try {
    const response = await fetch(url + "/auth/v1/user", {
      headers: { apikey: key, Authorization: authorization },
      redirect: "error", signal: AbortSignal.timeout(8000),
    });
    if (!response.ok) return reply(401, "login");
    user = await response.json();
    if (!user.id || !user.email_confirmed_at || !/^[^\s<>,;@]+@[^\s<>,;@]+$/.test(user.email))
      return reply(403, "verify");
    // Read the assurance level only after Auth validated this exact bearer.
    if (user.factors?.some(f => f.status === "verified")) {
      const payload = authorization.split(".")[1].replaceAll("-", "+").replaceAll("_", "/");
      if (JSON.parse(atob(payload)).aal !== "aal2") return reply(403, "mfa");
    }
  } catch {
    return reply(503, "auth-unavailable");
  }
  if (input.target !== user.email) return reply(403, "blocked");
  const configured = Boolean(env.RESEND_API_KEY && env.SHIELD_TEST_FROM);
  if (input.action === "check") return reply(200, configured ? "allowed" : "preview-only");
  if (!configured) return reply(503, "disabled");
  try {
    const response = await fetch("https://api.resend.com/emails", {
      method: "POST", redirect: "error", signal: AbortSignal.timeout(10000),
      headers: {
        Authorization: "Bearer " + env.RESEND_API_KEY,
        "Content-Type": "application/json",
        "Idempotency-Key": "shield-test/" + user.id + "/" + Math.floor(Date.now()/3600000),
      },
      body: JSON.stringify({
        from: env.SHIELD_TEST_FROM, to: [user.email],
        subject: "Your AgentShield inbox test",
        text: "AgentShield allowed this test because the destination matches your verified account. No mailbox messages were accessed.",
      }),
    });
    if (response.ok) return reply(200, "accepted");
    return reply(502, "unknown");
  } catch {
    return reply(502, "unknown");
  }
}
