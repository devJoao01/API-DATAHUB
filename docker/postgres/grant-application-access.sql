\set ECHO none

GRANT USAGE ON SCHEMA public TO datahub_api, datahub_collector, datahub_bi;

-- Application and collector roles may write base tables, not views.
DO $grants$
DECLARE
  relation record;
BEGIN
  FOR relation IN
    SELECT class.relkind, namespace.nspname, class.relname
    FROM pg_class AS class
    JOIN pg_namespace AS namespace ON namespace.oid = class.relnamespace
    WHERE namespace.nspname = 'public'
      AND class.relkind IN ('r', 'p', 'v', 'm', 'f')
  LOOP
    IF relation.relkind IN ('r', 'p') THEN
      EXECUTE format(
        'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE %I.%I TO datahub_api, datahub_collector',
        relation.nspname,
        relation.relname
      );
    ELSE
      EXECUTE format(
        'REVOKE ALL PRIVILEGES ON TABLE %I.%I FROM datahub_api, datahub_collector',
        relation.nspname,
        relation.relname
      );
    END IF;
  END LOOP;

  FOR relation IN
    SELECT sequence_ns.nspname, sequence.relname
    FROM pg_class AS sequence
    JOIN pg_namespace AS sequence_ns ON sequence_ns.oid = sequence.relnamespace
    WHERE sequence_ns.nspname = 'public' AND sequence.relkind = 'S'
  LOOP
    EXECUTE format(
      'GRANT USAGE, SELECT, UPDATE ON SEQUENCE %I.%I TO datahub_api, datahub_collector',
      relation.nspname,
      relation.relname
    );
  END LOOP;
END
$grants$;

-- BI gets SELECT on ordinary views only, never the underlying base tables.
REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM datahub_bi;
REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM datahub_bi;
DO $bi_grants$
DECLARE
  view_relation record;
BEGIN
  FOR view_relation IN
    SELECT class.relname
    FROM pg_class AS class
    JOIN pg_namespace AS namespace ON namespace.oid = class.relnamespace
    WHERE namespace.nspname = 'public' AND class.relkind = 'v'
  LOOP
    EXECUTE format(
      'GRANT SELECT ON VIEW public.%I TO datahub_bi',
      view_relation.relname
    );
  END LOOP;
END
$bi_grants$;
