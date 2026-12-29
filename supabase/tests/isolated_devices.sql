begin;
insert into auth.users(id) values('00000000-0000-4000-8000-000000000001'),('00000000-0000-4000-8000-000000000002');
set local role authenticated;
set local test.uid='00000000-0000-4000-8000-000000000001';
select set_config('request.jwt.claim.sub',current_setting('test.uid'),true);
select set_config('test.pair',public.shield_issue(),true);
set local role anon;
select set_config('test.device',public.shield_pair(current_setting('test.pair'),'Laptop')->>'token',true);
do $$
declare b jsonb:='[{"event":"11111111111111111111111111111111","occurred":1,"status":"pending"}]';
begin
 assert public.shield_pair(current_setting('test.pair'),'Again') is null;
 assert public.shield_sync('invalid',b) is null;
 assert public.shield_sync(current_setting('test.device'),b)='{"accepted":1}'::jsonb;
 perform public.shield_sync(current_setting('test.device'),b);
end $$;
set local role authenticated;
do $$ begin assert jsonb_array_length(public.shield_list()->0->'events')=1; end $$;
select set_config('test.id',public.shield_list()->0->>'id',true);
set local test.uid='00000000-0000-4000-8000-000000000002';
select set_config('request.jwt.claim.sub',current_setting('test.uid'),true);
do $$ begin
 assert public.shield_list()='[]'::jsonb;
 assert not exists(select from shield.events);
 perform public.shield_revoke(current_setting('test.id')::uuid);
end $$;
set local test.uid='00000000-0000-4000-8000-000000000001';
select set_config('request.jwt.claim.sub',current_setting('test.uid'),true);
do $$ begin
 assert jsonb_array_length(public.shield_list())=1;
 perform public.shield_revoke(current_setting('test.id')::uuid);
 assert public.shield_list()='[]'::jsonb;
end $$;
rollback;
