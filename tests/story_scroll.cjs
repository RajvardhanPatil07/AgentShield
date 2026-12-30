const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../deploy/portal/public/system.js"), "utf8");
const start = source.indexOf('(() => {\n  const proof = document.querySelector("#redirect-proof");');
const end = source.indexOf("// Animate groups as they enter the viewport.", start);
assert.ok(start >= 0 && end > start);
class Element {
  constructor() { this.events = {}; this.hidden = false; }
  addEventListener(name, callback) { this.events[name] = callback; }
  setAttribute() {}
  querySelector() { return {textContent:"synthetic story context"}; }
  closest() { return null; }
}
const steps = Array.from({length:3},()=>new Element()), sheets = Array.from({length:3},()=>new Element());
const next = new Element(), context = new Element(), listeners = {};
let top=100, resize, frames=[], seq=0;
const track = {offsetHeight:1000,getBoundingClientRect:()=>({top})};
const layout = {offsetHeight:400,parentElement:track};
const proof = {querySelectorAll:()=>sheets,querySelector:()=>next,before:()=>{},closest:()=>layout};
const ctx = vm.createContext({
  Element,
  document: {querySelector:()=>proof,querySelectorAll:()=>steps,createElement:()=>context},
  window: {addEventListener:(name,fn)=>listeners[name]=fn},
  matchMedia:()=>({matches:false}),
  getComputedStyle:()=>({top:"100px"}),
  ResizeObserver: class { constructor(fn){resize=fn;} observe(){} },
  requestAnimationFrame: fn=>{frames.push(fn);return ++seq;},
});
const flush=()=>{const queued=frames;frames=[];queued.forEach(fn=>fn());};
const current=()=>sheets.findIndex(x=>!x.hidden);
vm.runInContext(source.slice(start,end),ctx);
assert.equal(current(),0);
top=-200;listeners.scroll();flush();
assert.equal(current(),1);
steps[2].events.click();
assert.equal(current(),2);
next.events.click();
assert.equal(current(),0);
// Both focus scroll and a changed layout can trigger callbacks after selection.
listeners.scroll();resize();flush();
assert.equal(current(),0);
listeners.keydown({key:"Enter",target:next,defaultPrevented:false});flush();
assert.equal(current(),0);
listeners.wheel();flush();
assert.equal(current(),1);
console.log("Portal story manual selection survives focus/resize; deliberate scroll resumes");
