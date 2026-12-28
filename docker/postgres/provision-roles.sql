\set ECHO none
\getenv api_password DB_API_PASSWORD
\getenv migrations_password DB_MIGRATIONS_PASSWORD
\getenv collector_password DB_COLLECTOR_PASSWORD
\getenv bi_password DB_BI_PASSWORD
\getenv target_database POSTGRES_DB

SELECT format('CREATE ROLE datahub_api LOGIN PASSWORD %L', :'api_password')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'datahub_api')
\gexec
ALTER ROLE datahub_api LOGIN PASSWORD :'api_password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

SELECT format('CREATE ROLE datahub_migrations LOGIN PASSWORD %L', :'migrations_password')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'datahub_migrations')
\gexec
ALTER ROLE datahub_migrations LOGIN PASSWORD :'migrations_password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

SELECT format('CREATE ROLE datahub_collector LOGIN PASSWORD %L', :'collector_password')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'datahub_collector')
\gexec
ALTER ROLE datahub_collector LOGIN PASSWORD :'collector_password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

SELECT format('CREATE ROLE datahub_bi LOGIN PASSWORD %L', :'bi_password')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'datahub_bi')
\gexec
ALTER ROLE datahub_bi LOGIN PASSWORD :'bi_password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

GRANT CONNECT ON DATABASE :"target_database"
  TO datahub_api, datahub_migrations, datahub_collector, datahub_bi;

ALTER SCHEMA public OWNER TO datahub_migrations;
GRANT USAGE ON SCHEMA public TO datahub_api, datahub_collector, datahub_bi;

-- Move existing public relations so the migration login can alter them on
-- databases whose data volume predates this provisioning step.
DO $provision$
DECLARE
  relation record;
  relation_kind text;
BEGIN
  FOR relation IN
    SELECT class.relkind, namespace.nspname, class.relname
    FROM pg_class AS class
    JOIN pg_namespace AS namespace ON namespace.oid = class.relnamespace
    WHERE namespace.nspname = 'public'
      AND class.relkind IN ('r', 'p', 'S', 'v', 'm', 'f')
  LOOP
    relation_kind := CASE relation.relkind
      WHEN 'r' THEN 'TABLE'
      WHEN 'p' THEN 'TABLE'
      WHEN 'S' THEN 'SEQUENCE'
      WHEN 'v' THEN 'VIEW'
      WHEN 'm' THEN 'MATERIALIZED VIEW'
      WHEN 'f' THEN 'FOREIGN TABLE'
    END;
    EXECUTE format(
      'ALTER %s %I.%I OWNER TO datahub_migrations',
      relation_kind,
      relation.nspname,
      relation.relname
    );
  END LOOP;
END
$provision$;

-- PostgreSQL cannot express table-only default ACLs: TABLES also includes
-- views. Default privileges are therefore limited to sequences here; the
-- grants script handles base tables and views separately after migrations.
ALTER DEFAULT PRIVILEGES FOR ROLE datahub_migrations IN SCHEMA public
  GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO datahub_api, datahub_collector;
