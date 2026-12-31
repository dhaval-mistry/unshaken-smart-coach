-- The app's own login. It can read and save app data, but not change tables.
-- Run it as the administrator after every database update. It is safe to repeat.
-- Set the password afterwards: ALTER ROLE usc_runtime PASSWORD '...';
SELECT 'CREATE ROLE usc_runtime LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'usc_runtime') \gexec

GRANT CONNECT ON DATABASE :"DBNAME" TO usc_runtime;
GRANT USAGE ON SCHEMA public TO usc_runtime;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO usc_runtime;
GRANT EXECUTE ON FUNCTION public.usc_lock_classifications(integer, integer)
  TO usc_runtime;
GRANT INSERT, UPDATE ON public.users, public.user_identities, public.exercises,
  public.provider_exercises, public.custom_exercises, public.workout_templates,
  public.template_exercises, public.template_sets, public.workout_sessions,
  public.session_exercises, public.session_sets, public.body_entries, public.auth_sessions, public.auth_transactions,
  public.auth_source_windows, public.apple_revocation_credentials,
  public.apple_onboarding_credentials, public.apple_revoked_proofs TO usc_runtime;
-- Deleting a person removes everything they own.
GRANT DELETE ON public.users, public.user_identities, public.exercises, public.workout_templates,
  public.auth_sessions, public.apple_revocation_credentials TO usc_runtime;
GRANT DELETE ON public.template_exercises, public.workout_sessions,
  public.session_exercises, public.session_sets, public.body_entries, public.auth_transactions,
  public.auth_source_windows, public.apple_onboarding_credentials TO usc_runtime;
