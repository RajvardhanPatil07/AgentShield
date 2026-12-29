import assert from "node:assert/strict";
import test from "node:test";
import { onRequestPost } from "./functions/inbox.js";

const email = "tester@example.test";
const env = { RESEND_API_KEY: "fake", SHIELD_TEST_FROM: "demo@example.test" };
const origin = "https://portal.example.test";
function post(input, settings = env, aal = "aal1", source = origin) {
  const body = JSON.stringify(input);
  const claims = Buffer.from(JSON.stringify({ aal })).toString("base64url");
  const request = new Request(origin + "/inbox", {
    method: "POST", body, headers: {
      Origin: source,
      "Content-Length": String(body.length),
      Authorization: "Bearer header." + claims + ".signature",
    },
  });
  return onRequestPost({ request, env: settings });
}

test("only the verified account can request the fixed receipt", async t => {
  let user = { id: "test", email };
  const sent = [];
  t.mock.method(globalThis, "fetch", async (url, opts) => {
    if (url.endsWith("/auth/v1/user")) return user ? Response.json(user) : new Response(null,{status:401});
    assert.equal(url, "https://api.resend.com/emails");
    sent.push(opts);
    return Response.json({id:"simulated"});
  });
  const input = { action:"send", target:email };
  assert.equal((await post(input)).status,403);
  user.email_confirmed_at = "2026-12-01";
  assert.equal((await post(input,env,"aal1","https://other.example.test")).status,403);
  assert.equal((await post({...input,body:"custom"})).status,400);
  assert.equal((await post({...input,target:"other@example.test"})).status,403);
  assert.equal((await post(input,{})).status,503);
  assert.deepEqual(await (await post({...input,action:"check"},{})).json(),{result:"preview-only"});
  assert.equal((await post({...input,action:"check"})).status,200);
  user.factors = [{status:"verified"}];
  assert.equal((await post(input)).status,403);
  assert.equal(sent.length,0);
  assert.equal((await post(input,env,"aal2")).status,200);
  assert.deepEqual(JSON.parse(sent[0].body).to,[email]);
  assert.match(sent[0].headers["Idempotency-Key"],/^shield-test\/test\/\d+$/);
  user=null;
  assert.equal((await post(input)).status,401);
  assert.equal(sent.length,1);
});
