const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../agentshield/site/reports.js"), "utf8");
// Execute the production helper including its real scenario cache. Stub only
// the network and clock; no remote server or credentials are used.
const helper = source.slice(source.indexOf("async function get(path)"), source.indexOf("function save(data, name)"));
const timers = new Map(), calls = [];
let count = 0, mode = "hang-headers";
const ctx = vm.createContext({
  AbortController,
  setTimeout(callback, duration) {
    assert.equal(duration, 12000);
    const id = ++count;
    timers.set(id, callback);
    return id;
  },
  clearTimeout(id) { timers.delete(id); },
  fetch(url, opts) {
    assert.ok(opts.signal);
    assert.equal(opts.cache, "no-store");
    calls.push(url);
    const hang = () => new Promise((resolve, reject) => {
      opts.signal.addEventListener("abort", () => reject(new Error("aborted")), {once:true});
    });
    if (mode === "hang-headers") return hang();
    if (mode === "hang-body") return Promise.resolve({ok:true,json:hang});
    return Promise.resolve({ok:true,json:async()=>[{id:"recovered"}]});
  },
});
vm.runInContext(helper+"\nthis.get=get;this.loadScenarios=loadScenarios;", ctx);
async function run() {
  const first = ctx.loadScenarios(), same = ctx.loadScenarios();
  assert.equal(first, same);
  assert.equal(calls.length, 1);
  const rejection = assert.rejects(first, /timed out/i);
  [...timers.values()][0]();
  await rejection;
  assert.equal(timers.size,0);
  mode = "success";
  const recovered = await ctx.loadScenarios();
  assert.equal(recovered[0].id, "recovered");
  assert.equal(calls.length, 2);
  assert.equal(timers.size,0);
  mode = "hang-body";
  const stuck = ctx.get("/workspace/preview");
  const bodyRejection = assert.rejects(stuck, /timed out/i);
  // Let the fetch promise resolve and begin the response.json() call.
  await new Promise(resolve => setImmediate(resolve));
  [...timers.values()][0]();
  await bodyRejection;
  assert.equal(timers.size,0);
  console.log("Shared fetch: header stall, body stall, cached scenario recovery passed");
}
const watchdog = setTimeout(() => { console.error('Fetch test did not finish'); process.exit(1); }, 3000);
run().catch(e => { console.error(e); process.exitCode=1; }).finally(() => clearTimeout(watchdog));
