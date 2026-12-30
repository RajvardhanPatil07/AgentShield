// Exercise the real dashboard connection script with isolated, deterministic DOM/network doubles.
// No external origin is contacted: redirects and API requests are captured for assertions.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const script = fs.readFileSync(path.join(__dirname, '../agentshield/dashboard/connection.js'), 'utf8');
const idle = () => new Promise(resolve => setImmediate(resolve));

async function device(url, overrides = {}) {
  const elements = new Map();
  const element = (id) => {
    if (!elements.has(id)) elements.set(id, {
      setAttribute() {}, removeAttribute() {}, reset() {}, textContent: '', hidden: false
    });
    return elements.get(id);
  };
  const modeButtons = ['local', 'cloud', 'hybrid'].map(mode => ({...element('mode-' + mode), dataset:{mode}}));
  const redirects = [];
  const context = {
    document: { getElementById: element, querySelector: element, querySelectorAll: () => modeButtons },
    window: {addEventListener() {}},
    location: {assign: href => redirects.push(href)},
    AbortController, setTimeout, clearTimeout, setInterval() {},
    fetch: async (request, options) => ({
      ok: true, status: 200,
      json: async () => options.method === 'POST' ? {mode: 'cloud'} : {
        host:'device', url, paired:true, matches:true, name:'Laptop', mode:'hybrid', synced:100,
        pending:8, queue_limit:10, omitted:3, problem:'offline', ...overrides
      }
    })
  };
  vm.runInNewContext(script, context, {filename:'connection.js'});
  await idle();
  return {element, modeButtons, redirects};
}

(async () => {
  const hosted = await device('https://getagentshield.pages.dev');
  assert.equal(hosted.element('cloud-link').href, 'https://getagentshield.pages.dev/account');
  const status = hosted.element('connection-state').textContent;
  assert.match(status, /Last successful sync/);
  assert.match(status, /8 \/ 10 queued/);
  assert.match(status, /queue nearly full/);
  assert.match(status, /3 decision update\(s\) omitted/);
  assert.equal(hosted.element('sync-label').textContent, 'Sync gaps');
  hosted.modeButtons[1].onclick();
  hosted.element('use-cloud').onclick();
  await idle();
  assert.deepEqual(hosted.redirects, ['https://getagentshield.pages.dev/account']);

  const selfHosted = await device('https://cloud.example');
  assert.equal(selfHosted.element('cloud-link').href, 'https://cloud.example/#connection');
  selfHosted.modeButtons[1].onclick();
  selfHosted.element('use-cloud').onclick();
  await idle();
  assert.deepEqual(selfHosted.redirects, ['https://cloud.example/']);

  const invalid = await device('https://getagentshield.pages.dev', {mode:'local', paired:false, problem:'invalid_pairing'});
  invalid.modeButtons[2].onclick();
  assert.equal(invalid.element('forget-device').hidden, false);
  assert.equal(invalid.element('authorize-device').hidden, true);
  assert.equal(invalid.element('pair-form').hidden, true);
  assert.match(invalid.element('connection-state').textContent, /Invalid pairing acknowledgement/);
})().catch(error => { console.error(error); process.exitCode = 1; });
