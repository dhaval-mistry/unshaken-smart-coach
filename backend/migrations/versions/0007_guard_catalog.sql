
WITH anchor AS (SELECT relowner FROM pg_catalog.pg_class WHERE oid='public.workout_sessions'::pg_catalog.regclass),
f AS (
SELECT p.proname AS name, pg_catalog.pg_get_function_identity_arguments(p.oid) AS args,
jsonb_build_object('name',p.proname,'args',pg_catalog.pg_get_function_identity_arguments(p.oid),
'result',pg_catalog.pg_get_function_result(p.oid),'language',l.lanname,'kind',p.prokind,
'volatile',p.provolatile,'strict',p.proisstrict,'security_definer',p.prosecdef,
'leakproof',p.proleakproof,'parallel',p.proparallel,'returns_set',p.proretset,
'config',p.proconfig,'body',p.prosrc,'owner_matches_foundation',p.proowner=(SELECT relowner FROM anchor)) AS item
FROM pg_catalog.pg_proc p JOIN pg_catalog.pg_namespace n ON n.oid=p.pronamespace
JOIN pg_catalog.pg_language l ON l.oid=p.prolang WHERE n.nspname='public' AND p.proname LIKE 'usc_%'
),
t AS (
SELECT c.relname AS relation,t.tgname AS name,
jsonb_build_object('table',c.relname,'name',t.tgname,'enabled',t.tgenabled,
'deferrable',t.tgdeferrable,'initially_deferred',t.tginitdeferred,
'constraint',t.tgconstraint<>0,'definition',pg_catalog.pg_get_triggerdef(t.oid,false),
'function_owner_matches_table',p.proowner=c.relowner,
'table_owner_matches_foundation',c.relowner=(SELECT relowner FROM anchor)) AS item
FROM pg_catalog.pg_trigger t JOIN pg_catalog.pg_class c ON c.oid=t.tgrelid
JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace JOIN pg_catalog.pg_proc p ON p.oid=t.tgfoid
WHERE n.nspname='public' AND NOT t.tgisinternal
),
k AS (
SELECT c.relname AS relation,k.conname AS name,
jsonb_build_object('table',c.relname,'name',k.conname,'type',k.contype,
'validated',k.convalidated,'deferrable',k.condeferrable,'initially_deferred',k.condeferred,
'no_inherit',k.connoinherit,'definition',pg_catalog.pg_get_constraintdef(k.oid,false),
'table_owner_matches_foundation',c.relowner=(SELECT relowner FROM anchor)) AS item
FROM pg_catalog.pg_constraint k JOIN pg_catalog.pg_class c ON c.oid=k.conrelid
JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public'
),
groups AS (
SELECT 'functions' AS category,count(*) AS count,jsonb_agg(item ORDER BY name COLLATE "C",args COLLATE "C") AS payload FROM f
UNION ALL
SELECT 'functions_except_guards',count(*),jsonb_agg(item ORDER BY name COLLATE "C",args COLLATE "C") FROM f WHERE name NOT IN ('usc_write_guard','usc_validate_database')
UNION ALL
SELECT 'guard_properties',count(*),jsonb_agg(item - 'body' - 'config' ORDER BY name COLLATE "C",args COLLATE "C") FROM f WHERE name IN ('usc_write_guard','usc_validate_database')
UNION ALL
SELECT 'triggers',count(*),jsonb_agg(item ORDER BY relation COLLATE "C",name COLLATE "C") FROM t
UNION ALL
SELECT 'constraints',count(*),jsonb_agg(item ORDER BY relation COLLATE "C",name COLLATE "C") FROM k
)
SELECT category,count,pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(payload::text,'UTF8')),'hex') AS digest
FROM groups ORDER BY category COLLATE "C"
