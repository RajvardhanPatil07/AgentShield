-- The browser never gets access to auth tables or credential columns.
create function shield.verified_session() returns boolean
language sql stable security definer set search_path = '' as $$
 select auth.uid() is not null and (
   auth.jwt()->>'aal' = 'aal2' or not exists (
     select 1 from auth.mfa_factors where user_id = auth.uid() and status = 'verified'
   )
 );
$$;
revoke all on function shield.verified_session() from public,anon;
grant execute on function shield.verified_session() to authenticated;

create policy verified_devices on shield.devices as restrictive to authenticated
 using ((select shield.verified_session())) with check ((select shield.verified_session()));
create policy verified_events on shield.events as restrictive to authenticated
 using ((select shield.verified_session()));
create policy verified_codes on shield.codes as restrictive to authenticated
 using ((select shield.verified_session())) with check ((select shield.verified_session()));

grant update(name) on shield.devices to authenticated;
create function public.shield_rename(device_id uuid, label text) returns boolean
language sql security invoker set search_path='' as $$
 with changed as (
   update shield.devices set name=btrim(label) where id=device_id and owner_id=auth.uid() returning id
 ) select exists(select from changed);
$$;
create function public.shield_history() returns jsonb
language sql stable security invoker set search_path='' as $$
 select coalesce(jsonb_agg(jsonb_build_object('id',d.id,'name',d.name,'seen',extract(epoch from d.seen),
 'events',(select coalesce(jsonb_agg(jsonb_build_object('status',e.status,'occurred',e.occurred)
 order by e.occurred desc,e.seq desc),'[]') from shield.events e where e.device=d.id))
 order by d.seen desc),'[]') from shield.devices d where d.owner_id=auth.uid();
$$;

-- Require a recent sign-in and an exact match to the account's own address.
create function public.shield_delete_account(confirmation text) returns boolean
language plpgsql security definer set search_path='' as $$
begin
 if not coalesce(shield.verified_session(),false) then return false; end if;
 delete from auth.users where id=auth.uid() and email=confirmation
   and last_sign_in_at > now()-interval '5 minutes'
   and exists (select from auth.sessions s where s.user_id=auth.uid()
     and s.id::text=auth.jwt()->>'session_id' and s.created_at > now()-interval '5 minutes');
 return found;
end $$;
revoke all on function public.shield_rename(uuid,text),public.shield_history(),public.shield_delete_account(text) from public,anon;
grant execute on function public.shield_rename(uuid,text),public.shield_history(),public.shield_delete_account(text) to authenticated;
