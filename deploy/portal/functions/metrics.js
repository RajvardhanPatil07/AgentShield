// Only a fixed vocabulary reaches the analytics binding. No user IDs or free text.
const events = new Set([
  "page",
  "error",
  "unhandled",
  "download",
  "slow-load",
  "pair",
  "sync-error",
]);
export async function onRequestPost({ request, env }) {
  if (request.headers.get("Origin") !== new URL(request.url).origin)
    return new Response(null, { status: 403 });
  const length = Number(request.headers.get("content-length"));
  if (!length || length > 24) return new Response(null, { status: 413 });
  const event = await request.text();
  if (!events.has(event)) return new Response(null, { status: 400 });
  env.PORTAL_METRICS?.writeDataPoint({ blobs: [event], doubles: [1] });
  return new Response(null, { status: 204 });
}
