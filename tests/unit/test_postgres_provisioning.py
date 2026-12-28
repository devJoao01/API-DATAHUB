import os
import subprocess
from pathlib import Path

import pytest


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PROVISIONING_SCRIPT = REPOSITORY_ROOT / "docker/postgres/provision-roles.sh"


@pytest.mark.parametrize(
    ("mode", "expected_sql"),
    [
        ("provision", "provision-roles.sql"),
        ("grants", "grant-application-access.sql"),
    ],
)
def test_runner_selects_sql_without_passing_secrets_as_arguments(
    tmp_path: Path, mode: str, expected_sql: str
) -> None:
    capture = tmp_path / "psql-args"
    fake_psql = tmp_path / "psql"
    fake_psql.write_text(
        "#!/usr/bin/env bash\n"
        "printf '%s\\n' \"$@\" > \"$PSQL_ARGS_CAPTURE\"\n"
        "printf '%s' \"${DB_API_PASSWORD:-}\" > \"$PSQL_ROLE_SECRET_CAPTURE\"\n"
        "printf '%s' \"${PGPASSWORD:-}\" > \"$PSQL_BOOTSTRAP_SECRET_CAPTURE\"\n"
    )
    fake_psql.chmod(0o755)

    secret = "test-only-role-secret"
    environment = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "PSQL_ARGS_CAPTURE": str(capture),
        "PSQL_ROLE_SECRET_CAPTURE": str(tmp_path / "role-secret"),
        "PSQL_BOOTSTRAP_SECRET_CAPTURE": str(tmp_path / "bootstrap-secret"),
        "POSTGRES_DB": "datahub_test",
        "POSTGRES_USER": "bootstrap_test",
        "POSTGRES_PASSWORD": "test-only-bootstrap-secret",
        "DB_API_PASSWORD": secret,
        "DB_MIGRATIONS_PASSWORD": "migration-secret",
        "DB_COLLECTOR_PASSWORD": "collector-secret",
        "DB_BI_PASSWORD": "bi-secret",
    }

    result = subprocess.run(
        [str(PROVISIONING_SCRIPT), mode],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    arguments = capture.read_text().splitlines()
    assert "--file" in arguments
    assert arguments[arguments.index("--file") + 1].endswith(expected_sql)
    assert secret not in arguments
    assert (tmp_path / "role-secret").read_text() == secret
    assert (tmp_path / "bootstrap-secret").read_text() == "test-only-bootstrap-secret"
    assert secret not in result.stdout + result.stderr


def test_grant_script_limits_dml_to_base_tables_and_bi_to_views() -> None:
    provisioning_sql = (REPOSITORY_ROOT / "docker/postgres/provision-roles.sql").read_text()
    grant_sql = (REPOSITORY_ROOT / "docker/postgres/grant-application-access.sql").read_text()

    assert "ALTER DEFAULT PRIVILEGES" in provisioning_sql
    assert "ON SEQUENCES TO datahub_api, datahub_collector" in provisioning_sql
    assert "ON TABLES TO datahub_api" not in provisioning_sql
    assert "IF relation.relkind IN ('r', 'p') THEN" in grant_sql
    assert "SELECT, INSERT, UPDATE, DELETE ON TABLE" in grant_sql
    assert "REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM datahub_bi" in grant_sql
    assert "GRANT SELECT ON VIEW public.%I TO datahub_bi" in grant_sql
