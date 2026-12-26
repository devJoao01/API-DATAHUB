"""Expose current client quality, pending state and import history for BI.

Revision ID: 8d3e4f5a6b70
Revises: 7c2d3e4f5a60
"""
from alembic import op

revision = "8d3e4f5a6b70"
down_revision = "7c2d3e4f5a60"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE VIEW bi_clients AS
        SELECT cliente_id, tipo_pessoa, nome, agencia, data_cadastro, status,
               renda_mensal, missing_fields, import_id,
               jsonb_array_length(missing_fields) AS missing_field_count,
               jsonb_array_length(missing_fields) = 0 AS is_complete
        FROM clients
    """)
    op.execute("""
        CREATE VIEW bi_incomplete_clients AS
        SELECT * FROM bi_clients WHERE NOT is_complete
    """)
    op.execute("""
        CREATE VIEW bi_pending_clients AS
        SELECT id AS pending_id, import_id, row_index, status, created_at,
               resolved_at, resolved_client_id, jsonb_array_length(issues) AS issue_count
        FROM client_pending
    """)
    op.execute("""
        CREATE VIEW bi_pending_reasons AS
        SELECT pending.id AS pending_id, pending.import_id, pending.status,
               issue->>'code' AS reason, issue->>'field' AS field
        FROM client_pending AS pending
        CROSS JOIN LATERAL jsonb_array_elements(pending.issues) AS issue
    """)
    op.execute("""
        CREATE VIEW bi_import_history AS
        SELECT execution.id AS import_id, execution.source_name, execution.status,
               execution.started_at, execution.finished_at, execution.total_rows,
               execution.saved_rows, execution.rejected_rows, execution.rules_version,
               execution.generation, execution.reprocess_of,
               COALESCE(attempts.attempt_count, 0) AS linked_attempt_count
        FROM import_records AS execution
        LEFT JOIN (
            SELECT import_id, count(*) AS attempt_count FROM import_attempts
            WHERE import_id IS NOT NULL GROUP BY import_id
        ) AS attempts ON attempts.import_id = execution.id
    """)
    op.execute("""
        CREATE VIEW bi_import_attempts AS
        SELECT id AS attempt_id, import_id, source_name, rules_version,
               attempt_number, status, stage, error_code, started_at, finished_at
        FROM import_attempts
    """)


def downgrade() -> None:
    for view in (
        "bi_import_attempts", "bi_import_history", "bi_pending_reasons",
        "bi_pending_clients", "bi_incomplete_clients", "bi_clients",
    ):
        op.execute(f"DROP VIEW {view}")
