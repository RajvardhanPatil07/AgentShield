// Run the actual integration UI with deterministic local network/DOM doubles.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const script = fs.readFileSync(path.join(__dirname, '../agentshield/review/app.js'), 'utf8');
const initial = {
  google: true, slack: 'C12345678', accounts: {gmail:'owner@example.test'}, subject:'Synthetic', busy:false,
  report:{events:[{time:1,service:'preview',outcome:'CHECKED',rule:'no_delivery'}],retained_events:1,total_events:41,omitted_events:40},
  pending:{ticket:'single-use-ticket',receipt_id:'opaque-receipt',target:'owner@example.test',body:'Synthetic draft',service:'gmail'},
  delivery:{id:'opaque-receipt',service:'gmail',status:'PENDING',time:1},
};
const idle = () => new Promise(resolve => setImmediate(resolve));

async function harness(mode) {
  const elements = new Map();
  const node = () => ({textContent:'', value:'', hidden:false, disabled:false, open:false, dataset:{},
    append(){},replaceChildren(){},showModal(){this.open=true;},close(){this.open=false;}});
  const element = id => { if(!elements.has(id)) elements.set(id,node()); return elements.get(id); };
  const calls = [];
  let current = initial, reads = 0, failRead = mode === 'body';
  const context = vm.createContext({
    document:{getElementById:element,createElement:node}, AbortController, confirm:()=>true,
    location:{assign(){},replace(){}}, Blob, URL,
    setTimeout(fn, ms){
      // Deadline is accelerated; polling is invoked manually to make the test deterministic.
      return ms === 2000 ? {poll:true} : setTimeout(fn,ms === 10000 ? 5 : ms);
    }, clearTimeout(id){ if (!id?.poll) clearTimeout(id); },
    fetch:async (url,options)=>{
      if(options.method==='POST') {
        const body=JSON.parse(options.body); calls.push(body);
        if(body.action==='approve') {
          if(mode==='headers') {
            current={...initial,pending:null,busy:true,delivery:{...initial.delivery,status:'SENDING'}};
            return new Promise(()=>{});
          }
          current={...initial,pending:null,busy:false,delivery:{...initial.delivery,status:'UNKNOWN'}};
          return {ok:true,status:200,json:()=>new Promise(()=>{})};
        }
        if(body.action==='acknowledge') {
          current={...current,delivery:{...current.delivery,status:'ACKNOWLEDGED_UNKNOWN'}};
          return {ok:true,status:200,json:async()=>current};
        }
        throw Error('Unexpected write');
      }
      reads++;
      if(reads>1 && failRead) throw Error('Recovery read unavailable');
      return {ok:true,status:200,json:async()=>current};
    },
  });
  vm.runInContext(script,context,{filename:'review/app.js'});
  await idle();
  return {element,calls,context,update(next){current=next;failRead=false;}};
}

(async()=>{
  const h=await harness('headers');
  assert.equal(h.element('approve').disabled,false);
  assert.match(h.element('summary').textContent,/40 earlier decisions omitted/);
  await vm.runInContext('act("approve",{ticket:"single-use-ticket"})',h.context);
  assert.equal(h.element('approval').open,false);
  assert.match(h.element('delivery-receipt').textContent,/opaque-receipt.*SENDING/);
  assert.equal(h.element('review').disabled,true);
  assert.deepEqual(h.calls.map(c=>c.action),['approve']);
  await vm.runInContext('act("approve",{ticket:"single-use-ticket"})',h.context);
  assert.equal(h.calls.length,1);
  h.update({...initial,pending:null,busy:false,delivery:{...initial.delivery,status:'ACCEPTED'}});
  await vm.runInContext('act()',h.context);
  assert.match(h.element('delivery-receipt').textContent,/not proof of delivery/);
  assert.equal(h.element('review').disabled,false);

  const b=await harness('body');
  await vm.runInContext('act("approve",{ticket:"single-use-ticket"})',b.context);
  assert.equal(b.element('approval').open,true);
  assert.equal(b.element('approve').disabled,true);
  assert.equal(b.element('deny').disabled,true);
  assert.equal(b.element('refresh-review').disabled,false);
  assert.match(b.element('error').textContent,/locked until a fresh status/);
  assert.equal(b.calls.length,1);
  b.update({...initial,pending:null,busy:false,delivery:{...initial.delivery,status:'UNKNOWN'}});
  await vm.runInContext('act()',b.context);
  assert.equal(b.element('approval').open,false);
  assert.equal(b.element('review').disabled,true);
  assert.equal(b.element('slack').disabled,true);
  assert.equal(b.element('preview').disabled,false);
  assert.equal(b.element('acknowledge-delivery').hidden,false);
  await vm.runInContext('act("acknowledge",{receipt:"opaque-receipt"})',b.context);
  assert.match(b.element('delivery-receipt').textContent,/has not confirmed delivery/);
  assert.deepEqual(b.calls.map(c=>c.action),['approve','acknowledge']);
  assert.equal(b.element('review').disabled,false);
})().catch(error=>{console.error(error);process.exitCode=1;});
