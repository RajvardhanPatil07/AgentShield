import {url, key} from "../../config.js";

export async function onRequestPost({request,params}) {
  const reply = (value,status=200) => Response.json(value,{status,headers:{"Cache-Control":"no-store"}});
  if (!["sync","pair"].includes(params.action)) return reply({},404);
  if (!(Number(request.headers.get("content-length")) > 0 &&
        Number(request.headers.get("content-length")) <= 32768)) return reply({},413);
  const body = await request.json().catch(()=>null);
  let input;
  if (params.action === "pair") {
    if (!/^[0-9a-f]{32}$/.test(body?.code) || typeof body?.name!=="string" ||
        !body.name.trim() || body.name.length>48) return reply({},422);
    input={code:body.code,label:body.name};
  } else {
    const auth=request.headers.get("Authorization") || "";
    if (!/^Bearer [0-9a-f-]{72}$/.test(auth)) return reply({},401);
    if (!Array.isArray(body?.events) || body.events.length>100 ||
        body.events.some(e=>!e || !Number.isSafeInteger(e.occurred) ||
        typeof e.status!=="string" || !/^[a-f0-9]{32}$/.test(e.event))) return reply({},422);
    input={credential:auth.slice(7),batch:body.events.map(({event,status,occurred})=>({event,status,occurred}))};
  }
  const result=await fetch(url+"/rest/v1/rpc/shield_"+params.action,{
    method:"POST",headers:{apikey:key,"Content-Type":"application/json"},body:JSON.stringify(input)
  });
  if (!result.ok) return reply({},503);
  const value=await result.json();
  return value ? reply(value) : reply({},401);
}
