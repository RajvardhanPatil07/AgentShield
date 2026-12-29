#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
db=$(docker run -d --rm --network none -e POSTGRES_HOST_AUTH_METHOD=trust postgres:17-alpine)
trap 'docker rm -f "$db" >/dev/null' EXIT
for i in $(seq 1 40); do
  if docker exec "$db" pg_isready -h 127.0.0.1 -U postgres >/dev/null; then break; fi
  sleep 1
done
sql() { docker exec -i "$db" psql -X -q -U postgres -v ON_ERROR_STOP=1 >/dev/null; }
sql <<'SQL'
create schema auth;
create role authenticated;
create role anon;
create table auth.users(id uuid primary key,email text,last_sign_in_at timestamptz);
create table auth.sessions(id uuid,user_id uuid references auth.users on delete cascade,created_at timestamptz);
create table auth.mfa_factors(user_id uuid references auth.users on delete cascade,status text);
create function auth.uid() returns uuid language sql stable as $$ select current_setting('request.jwt.claim.sub',true)::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select coalesce(current_setting('request.jwt.claims',true),'{}')::jsonb $$;
grant usage on schema auth to anon, authenticated;
SQL
for file in supabase/migrations/*.sql supabase/tests/*.sql; do
  sql < "$file"
  echo "$file passed"
done
# A restore drill uses only the temporary instance and synthetic identities.
sql <<'SQL'
insert into auth.users(id,email) values ('00000000-0000-4000-8000-000000000003','restore@example.test');
insert into shield.devices(owner_id,name,token_hash) values('00000000-0000-4000-8000-000000000003','Restore check','sample');
insert into shield.events(device,event,status,occurred) select id,repeat('b',32),'allowed',1 from shield.devices;
SQL
docker exec "$db" pg_dump -U postgres -Fc -f /tmp/check.dump postgres
docker exec "$db" createdb -U postgres restored
docker exec "$db" pg_restore -U postgres --exit-on-error -d restored /tmp/check.dump
docker exec -i "$db" psql -X -q -U postgres -v ON_ERROR_STOP=1 -d restored <<'SQL'
begin;
set local role authenticated;
set local "request.jwt.claim.sub"='00000000-0000-4000-8000-000000000003';
do $$ begin assert public.shield_history()->0->'events'->0->>'status'='allowed'; end $$;
set local "request.jwt.claim.sub"='00000000-0000-4000-8000-000000000004';
do $$ begin assert public.shield_history()='[]'::jsonb; end $$;
rollback;
SQL
echo "Isolated restore and ownership checks passed"
