import "./controls.tsx";
import { createClient } from "@supabase/supabase-js";
import {url,key} from "./config.js";

const client=createClient(url,key,{auth:{flowType:"pkce"}});
const redirectTo=location.origin+"/account";
const byId=id=>document.getElementById(id);
const form=byId("credentials");
const status=byId("status");
const stamp=value=>new Date(value*1000).toLocaleString();
const query=new URLSearchParams(location.search);
const pairingKey="agentshield-pairing";
const pending=JSON.parse(sessionStorage.getItem(pairingKey)||"null");
sessionStorage.removeItem(pairingKey);
const pairing=query.has("origin") ? {
  origin:query.get("origin"),nonce:query.get("nonce"),name:query.get("name"),time:Date.now()
} : pending;
const {origin,nonce,name:deviceName}=pairing||{};
if(window.opener && /^http:\/\/127\.0\.0\.1:[0-9]{1,5}$/.test(origin) &&
   /^[a-f0-9-]{36}$/.test(nonce) && deviceName?.length<=48 &&
   Date.now()-pairing.time<600000){
  byId("source").textContent=deviceName+" · "+origin;
  byId("authorize").hidden=false;
  if(query.has("origin"))history.replaceState(null,"","/account");
}
byId("cancel").onclick=()=>window.close();
byId("approve").onclick=()=>run(byId("approve"),async()=>{
  if(!window.opener || window.opener.closed) throw new Error("Return to the local app and retry.");
  const {data,error}=await client.rpc("shield_issue");
  if(error)throw error;
  window.opener.postMessage({nonce,code:data},origin);
  window.close();
});
let mode="login", account, expiry, generation=0, revokeId;
let signupEnabled=false;
fetch(url+"/auth/v1/settings",{headers:{apikey:key}})
  .then(response=>response.json()).then(settings=>{
    signupEnabled=settings.disable_signup===false && settings.external?.email===true && !settings.external?.google;
    byId("signup").hidden=mode!=="login"||!signupEnabled;
    byId("google").hidden=byId("divider").hidden=!settings.external?.google;
    if(!signupEnabled && !settings.external?.google && !account)
      byId("notice").textContent="Sign in with an existing account. You can explore cases and run the local app without an account.";
  }).catch(()=>{status.textContent="Could not load sign-in options. Refresh to try again."});
byId("google").onclick=()=>run(byId("google"),async()=>{
  if(!byId("authorize").hidden)sessionStorage.setItem(pairingKey,JSON.stringify(pairing));
  const {error}=await client.auth.signInWithOAuth({
    provider:"google",options:{redirectTo,queryParams:{prompt:"select_account"}}
  });
  if(error)throw error;
});
byId("google").disabled=false;
byId("signup").onclick=()=>show("signup");
const titles={signup:"Create your account",login:"Sign in to AgentShield",reset:"Reset your password",update:"Choose a new password"};
function show(next){
  mode=next;
  status.textContent="";
  byId("heading").textContent=titles[mode];
  byId("submit").textContent={signup:"Create account",login:"Sign in",reset:"Send reset link",update:"Save password"}[mode];
  form.password.disabled=mode==="reset";
  form.password.parentElement.hidden=form.password.disabled;
  byId("credentials").querySelector(".password-row").hidden=form.password.disabled;
  form.password.autocomplete=mode==="login"?"current-password":"new-password";
  form.password.minLength=mode==="login"?1:10;
  form.email.disabled=mode==="update";
  form.email.parentElement.hidden=form.email.disabled;
  byId("social").hidden=mode!=="login";
  byId("signup").hidden=mode!=="login"||!signupEnabled;
  form.password.value="";
  byId("switch").hidden=mode==="login";
  byId("forgot").hidden=mode!=="login";
  byId("intro").textContent=mode==="signup"?"Enter your email and a password with at least 10 characters. Confirm your email before signing in.":mode==="login"?"Review activity on your paired devices.":mode==="reset"?"Enter your account email to receive a reset link.":"Use at least 10 characters for your password.";
}
byId("switch").onclick=()=>show("login");
byId("forgot").onclick=()=>show("reset");
async function run(button,action){
  button.disabled=true;
  status.textContent="";
  try{await action()}catch(e){status.textContent=e.message||"Unable to connect. Try again."}
  finally{button.disabled=false}
}
form.onsubmit=e=>{
  e.preventDefault();
  run(byId("submit"),async()=>{
    const email=form.email.value.trim(),password=form.password.value;
    const action=mode;
    const {error}=await (action==="reset"?client.auth.resetPasswordForEmail(email,{redirectTo}):
      action==="signup"?client.auth.signUp({email,password,options:{emailRedirectTo:redirectTo}}):
      action==="update"?client.auth.updateUser({password}):
      client.auth.signInWithPassword({email,password}));
    if(error)throw error;
    form.reset();
    if(action==="update"){show("login");display((await client.auth.getSession()).data.session)}
    if(action==="reset"||action==="signup"){
      show("login");status.textContent="Check your email for a link to continue.";
    }
  });
};
function node(tag,text,cls=""){
  const el=document.createElement(tag);el.className=cls;el.textContent=text;return el;
}
async function refresh(){
  if(!account||document.hidden)return;
  const ticket=++generation;
  const {data,error}=await client.rpc("shield_list");
  if(ticket!==generation)return;
  if(error){status.textContent="Device list unavailable. Retrying…";return}
  if(status.textContent.startsWith("Device list unavailable"))status.textContent="";
  const list=byId("devices");
  if(list.contains(document.activeElement))return;
  list.replaceChildren();
  if(!data.length)list.append(node("p","No devices paired. Start the local app, then select Pair device."));
  for(const d of data){
    const panel=node("article",""),head=node("div","","line");
    const online=Date.now()/1000-d.seen<40;
    head.append(node("h2",d.name),node("span",online?"Online":"Inactive",online?"online":""));
    panel.append(head,node("p","Last contact "+stamp(d.seen)));
    for(const e of d.events){
      const row=node("div","","line row");
      row.append(node("span",e.status,e.status),node("time",stamp(e.occurred)));
      panel.append(row);
    }
    if(!d.events.length)panel.append(node("p","Waiting for a decision from this device."));
    const btn=node("button","Revoke device","link danger");
    btn.onclick=()=>{revokeId=d.id;byId("confirm").showModal()};
    panel.append(btn);list.append(panel);
  }
}
byId("confirm").onclose=async()=>{
  if(byId("confirm").returnValue!=="revoke")return;
  byId("confirm").returnValue="";
  const {error}=await client.rpc("shield_revoke",{device_id:revokeId});
  if(error)status.textContent="Unable to revoke this device.";
  else {document.activeElement.blur();await refresh()}
};
function hideCode(){byId("code").textContent="";byId("pair").hidden=true;clearTimeout(expiry)}
byId("issue").onclick=()=>run(byId("issue"),async()=>{
  hideCode();
  const {data,error}=await client.rpc("shield_issue");
  if(error)throw error;
  byId("pair").hidden=false;
  byId("code").textContent=data;
  byId("copy").textContent="Copy code";
  expiry=setTimeout(hideCode,300000)
});
byId("copy").onclick=()=>run(byId("copy"),async()=>{
  await navigator.clipboard.writeText(byId("code").textContent);
  byId("copy").textContent="Copied";
});
byId("logout").onclick=()=>run(byId("logout"),async()=>{
  const {error}=await client.auth.signOut({scope:"local"});
  if(error)throw error;
});
function display(session){
  generation++;
  hideCode();
  byId("devices").replaceChildren();
  if(byId("confirm").open)byId("confirm").close();
  account=session?.user;
  if(account)status.textContent="";
  byId("account").textContent=account?.email||"";
  byId("notice").hidden=!!account;
  document.title=account && mode!=="update" ? "Devices · AgentShield" : titles[mode];
  byId("workspace").hidden=!account||mode==="update";
  byId("logout").hidden=!account;
  byId("auth").hidden=!byId("workspace").hidden;
  if(account&&mode!=="update") setTimeout(refresh,0);
}
client.auth.onAuthStateChange((event,session)=>{
  if(event==="PASSWORD_RECOVERY")show("update");
  if(event==="SIGNED_OUT"){form.reset();show("login")}
  if(event==="SIGNED_IN"&&session?.user.id===account?.id)return;
  if(event!=="TOKEN_REFRESHED")display(session);
});
document.addEventListener("visibilitychange",refresh);
setInterval(refresh,15000);

if(query.has("error") || location.hash.startsWith("#error=")){
  history.replaceState(null,"","/account");
  status.textContent="Sign-in was cancelled or expired. Please try again.";
}

const clip=byId("rocket");
const motion=byId("motion");
const reduced=matchMedia("(prefers-reduced-motion: reduce)");
let animate=!reduced.matches && !navigator.connection?.saveData;
function syncMotion(){
  if(!animate || document.hidden || byId("auth").hidden){
    clip.pause();
    return;
  }
  if(!clip.src)clip.src=clip.dataset.src;
  clip.muted=true;
  clip.play().catch(()=>{});
}
function updateControl(){
  motion.setAttribute("aria-label",clip.paused?"Play animation":"Pause animation");
  motion.classList.toggle("playing",!clip.paused);
}
clip.addEventListener("play",updateControl);
clip.addEventListener("pause",updateControl);
clip.addEventListener("error",()=>{
  if(clip.getAttribute("src")!==clip.dataset.fallback){
    clip.src=clip.dataset.fallback;
    syncMotion();
  }else{
    motion.hidden=true;
    clip.removeAttribute("src");
  }
});
motion.hidden=false;
motion.onclick=()=>{
  animate=clip.paused;
  syncMotion();
};
reduced.addEventListener("change",()=>{
  animate=!reduced.matches;
  syncMotion();
});
document.addEventListener("visibilitychange",syncMotion);
new MutationObserver(syncMotion).observe(byId("auth"),{attributes:true,attributeFilter:["hidden"]});
syncMotion();
