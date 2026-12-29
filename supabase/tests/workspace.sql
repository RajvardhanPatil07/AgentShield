begin;
insert into auth.users(id,email,last_sign_in_at) values('00000000-0000-4000-8000-000000000001','demo@example.test',now());
insert into auth.sessions(id,user_id,created_at) values(gen_random_uuid(),'00000000-0000-4000-8000-000000000001',now());
select set_config('test.session',(select id::text from auth.sessions where user_id='00000000-0000-4000-8000-000000000001' limit 1),true);
insert into shield.devices(owner_id,name,token_hash) values('00000000-0000-4000-8000-000000000001','Laptop','dummy');
select set_config('test.id',(select id::text from shield.devices where name='Laptop' and owner_id='00000000-0000-4000-8000-000000000001'),true);
set local role authenticated;
set local "request.jwt.claim.sub"='00000000-0000-4000-8000-000000000002';
do $$ begin
 assert not public.shield_rename(current_setting('test.id')::uuid,'Other');
 assert public.shield_history()='[]'::jsonb;
end $$;
reset role;
insert into auth.mfa_factors(user_id,status) values('00000000-0000-4000-8000-000000000001','verified');
set local role authenticated;
set local "request.jwt.claim.sub"='00000000-0000-4000-8000-000000000001';
do $$ begin
 assert public.shield_history()='[]'::jsonb;
 assert not public.shield_delete_account('demo@example.test');
 perform set_config('request.jwt.claims',jsonb_build_object('aal','aal2','session_id',current_setting('test.session'))::text,true);
 assert public.shield_rename(current_setting('test.id')::uuid,'Desk');
 assert public.shield_history()->0->>'name'='Desk';
 assert not public.shield_delete_account('wrong@example.test');
 assert public.shield_delete_account('demo@example.test');
end $$;
reset role;
do $$ begin assert not exists(select from shield.devices where id=current_setting('test.id')::uuid); end $$;
rollback;
