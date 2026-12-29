create schema shield;
revoke all on schema shield from public;
grant usage on schema shield to anon, authenticated;

create table shield.codes (
 owner_id uuid primary key references auth.users on delete cascade,
 hash bytea unique not null, expires timestamptz not null
);
create table shield.devices (
 id uuid primary key default gen_random_uuid(),
 owner_id uuid not null references auth.users on delete cascade,
 name text not null check (length(name) between 1 and 48),
 token_hash bytea not null unique,
 seen timestamptz not null default now()
);
create index on shield.devices(owner_id);
create table shield.events (
 device uuid not null references shield.devices on delete cascade,
 event text not null check (event ~ '^[0-9a-f]{32}$'),
 status text not null check(status in ('allowed','blocked','denied','approved','pending','expired','revision','revoked')),
 occurred bigint not null check(occurred between 0 and 253402300799),
 seq bigint generated always as identity,
 primary key(device,event)
);
create index on shield.events(device,seq desc);
alter table shield.codes enable row level security;
alter table shield.devices enable row level security;
alter table shield.events enable row level security;
create policy own_codes on shield.codes for all to authenticated
 using (owner_id=(select auth.uid())) with check (owner_id=(select auth.uid()));
create policy own_devices on shield.devices for all to authenticated
 using (owner_id=(select auth.uid())) with check (owner_id=(select auth.uid()));
create policy own_events on shield.events for select to authenticated
 using (exists(select 1 from shield.devices d where d.id=device));
grant select,insert,update on shield.codes to authenticated;
grant select(id,name,seen,owner_id),delete on shield.devices to authenticated;
grant select on shield.events to authenticated;

create function public.shield_issue() returns text language plpgsql security invoker set search_path='' as $$
declare code text := replace(gen_random_uuid()::text,'-','');
begin
 insert into shield.codes values(auth.uid(),sha256(convert_to(code,'UTF8')),now()+interval '5 minutes')
 on conflict(owner_id) do update set hash=excluded.hash,expires=excluded.expires;
 return code;
end $$;

create function public.shield_list() returns jsonb language sql stable security invoker set search_path='' as $$
 select coalesce(jsonb_agg(jsonb_build_object('id',d.id,'name',d.name,'seen',extract(epoch from d.seen),
 'events', (select coalesce(jsonb_agg(to_jsonb(t)),'[]') from
 (select status,occurred from shield.events where device=d.id order by seq desc limit 10) t)) order by d.seen desc),'[]')
 from shield.devices d;
$$;
create function public.shield_revoke(device_id uuid) returns void language sql security invoker set search_path='' as $$
 delete from shield.devices where id=device_id;
$$;

create function shield.pair(code text, label text) returns jsonb language plpgsql security definer set search_path='' as $$
declare owner uuid; token text:=gen_random_uuid()::text||gen_random_uuid()::text;
begin
 delete from shield.codes where hash=sha256(convert_to(code,'UTF8')) and expires>now() returning owner_id into owner;
 if owner is null then return null; end if;
 insert into shield.devices(owner_id,name,token_hash) values(owner,trim(label),sha256(convert_to(token,'UTF8')));
 return jsonb_build_object('token',token);
end $$;
create function shield.sync(credential text, batch jsonb) returns jsonb language plpgsql security definer set search_path='' as $$
declare target uuid;
begin
 if jsonb_typeof(batch) is distinct from 'array' or jsonb_array_length(batch)>100 then raise exception 'Invalid batch'; end if;
 update shield.devices set seen=now() where token_hash=sha256(convert_to(credential,'UTF8')) returning id into target;
 if target is null then return null; end if;
 insert into shield.events(device,event,status,occurred)
 select target,x.event,x.status,x.occurred from jsonb_to_recordset(batch) x(event text,status text,occurred bigint)
 on conflict do nothing;
 delete from shield.events where device=target and seq <=
 (select seq from shield.events where device=target order by seq desc offset 1000 limit 1);
 return jsonb_build_object('accepted',jsonb_array_length(batch));
end $$;
create function public.shield_pair(code text,label text) returns jsonb language sql security invoker set search_path='' as $$
 select shield.pair(code,label);
$$;
create function public.shield_sync(credential text,batch jsonb) returns jsonb language sql security invoker set search_path='' as $$
 select shield.sync(credential,batch);
$$;
revoke execute on function public.shield_issue(),public.shield_list(),public.shield_revoke(uuid) from public,anon;
grant execute on function public.shield_issue(),public.shield_list(),public.shield_revoke(uuid) to authenticated;
revoke execute on function shield.pair(text,text),shield.sync(text,jsonb),public.shield_pair(text,text),public.shield_sync(text,jsonb) from public,authenticated;
grant execute on function shield.pair(text,text),shield.sync(text,jsonb),public.shield_pair(text,text),public.shield_sync(text,jsonb) to anon;
