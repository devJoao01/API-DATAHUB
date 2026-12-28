\set ECHO none
BEGIN;

DO $grant_guard$
BEGIN
  IF current_user <> 'datahub_migrations' THEN
    RAISE EXCEPTION 'Run application grants as datahub_migrations';
  END IF;
END
$grant_guard$;

GRANT USAGE ON SCHEMA public TO datahub_api, datahub_collector, datahub_bi;

-- Only touch non-extension relations owned by the migration role. Revoke
-- first so rerunning this script removes any older, broader grants.
DO $grants$
DECLARE
  relation record;
BEGIN
  FOR relation IN
    SELECT class.oid, class.relkind, namespace.nspname, class.relname
    FROM pg_class AS class
    JOIN pg_namespace AS namespace ON namespace.oid = class.relnamespace
    WHERE namespace.nspname = 'public'
      AND class.relkind IN ('r', 'p', 'v', 'm', 'f')
      AND class.relowner = (SELECT oid FROM pg_roles WHERE rolname = current_user)
      AND NOT EXISTS (
        SELECT FROM pg_depend AS dependency
        WHERE dependency.classid = 'pg_class'::regclass
          AND dependency.objid = class.oid
          AND dependency.deptype = 'e'
      )
  LOOP
    IF relation.relkind IN ('r', 'p') THEN
      EXECUTE format(
        'REVOKE ALL PRIVILEGES ON TABLE %I.%I FROM datahub_api, datahub_collector, datahub_bi',
        relation.nspname,
        relation.relname
      );
      IF relation.relname = 'alembic_version' THEN
        EXECUTE format(
          'GRANT SELECT ON TABLE %I.%I TO datahub_api, datahub_collector',
          relation.nspname,
          relation.relname
        );
      ELSE
        EXECUTE format(
          'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE %I.%I TO datahub_api, datahub_collector',
          relation.nspname,
          relation.relname
        );
      END IF;
    ELSIF relation.relkind = 'v' THEN
      EXECUTE format(
        'REVOKE ALL PRIVILEGES ON TABLE %I.%I FROM datahub_api, datahub_collector, datahub_bi',
        relation.nspname,
        relation.relname
      );
      EXECUTE format(
        'GRANT SELECT ON TABLE %I.%I TO datahub_bi',
        relation.nspname,
        relation.relname
      );
    ELSE
      EXECUTE format(
        'REVOKE ALL PRIVILEGES ON TABLE %I.%I FROM datahub_api, datahub_collector, datahub_bi',
        relation.nspname,
        relation.relname
      );
    END IF;
  END LOOP;

  FOR relation IN
    SELECT sequence.relname, sequence_ns.nspname
    FROM pg_class AS sequence
    JOIN pg_namespace AS sequence_ns ON sequence_ns.oid = sequence.relnamespace
    WHERE sequence_ns.nspname = 'public'
      AND sequence.relkind = 'S'
      AND sequence.relowner = (SELECT oid FROM pg_roles WHERE rolname = current_user)
      AND NOT EXISTS (
        SELECT FROM pg_depend AS dependency
        WHERE dependency.classid = 'pg_class'::regclass
          AND dependency.objid = sequence.oid
          AND dependency.deptype = 'e'
      )
  LOOP
    EXECUTE format(
      'REVOKE ALL PRIVILEGES ON SEQUENCE %I.%I FROM datahub_api, datahub_collector, datahub_bi',
      relation.nspname,
      relation.relname
    );
    EXECUTE format(
      'GRANT USAGE, SELECT, UPDATE ON SEQUENCE %I.%I TO datahub_api, datahub_collector',
      relation.nspname,
      relation.relname
    );
  END LOOP;
END
$grants$;

COMMIT;
