from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.clients.schemas.client_persistence import ClientPersistence
from app.modules.imports.constants import RULES_VERSION
from app.modules.imports.models.records import ImportExecution
from app.modules.imports.schemas.import_record import ImportRecord


def client_data() -> dict:
    return dict(
        cliente_id="0001", tipo_pessoa="PF", cpf_cnpj="00000000001",
        nome="Cliente", agencia="0001", data_cadastro=date(2026, 1, 1),
        status="ATIVO", renda_mensal=Decimal("1234.56"),
    )


def import_data() -> dict:
    return dict(
        id=uuid4(), source_name="cadastro.csv", content_sha256="a" * 64,
        status="PROCESSING", started_at=datetime.now(UTC), total_rows=10,
    )


def test_client_keeps_identifiers_and_exact_money() -> None:
    client = ClientPersistence(**client_data())
    assert client.agencia == "0001"
    assert client.renda_mensal == Decimal("1234.56")
    assert client.email is None


def test_client_persistence_uses_emailstr() -> None:
    client = ClientPersistence(**(client_data() | {"email": "ana@example.com"}))

    assert str(client.email) == "ana@example.com"


@pytest.mark.parametrize("changes", [{"nome": " "}, {"renda_mensal": Decimal("-1")}, {"agencia": 1}])
def test_client_rejects_invalid_persistence_values(changes: dict) -> None:
    with pytest.raises(ValidationError):
        ClientPersistence(**(client_data() | changes))


def test_failed_record_accepts_saved_row_count() -> None:
    data = import_data()
    record = ImportRecord(**(data | dict(status="FAILED", saved_rows=5, finished_at=datetime.now(UTC))))
    assert record.saved_rows == 5


def test_import_defaults_to_current_rules_version() -> None:
    record = ImportRecord(**import_data() | dict(status="PROCESSING"))

    assert record.rules_version == RULES_VERSION
    assert ImportExecution.__table__.c.rules_version.server_default.arg == RULES_VERSION


def test_partial_import_accounts_for_all_rows() -> None:
    data = import_data()
    record = ImportRecord(**(data | dict(
        status="PARTIAL", saved_rows=8, rejected_rows=2, finished_at=datetime.now(UTC),
    )))
    assert record.saved_rows + record.rejected_rows == record.total_rows


@pytest.mark.parametrize("changes", [
    {"saved_rows": 11},
    {"content_sha256": "invalid"},
    {"started_at": datetime(2026, 1, 1)},
    {"status": "COMPLETED"},
    {"status": "PARTIAL", "finished_at": datetime.now(UTC)},
])
def test_import_rejects_inconsistent_tracking(changes: dict) -> None:
    with pytest.raises(ValidationError):
        ImportRecord(**(import_data() | changes))


def test_finish_cannot_precede_start() -> None:
    data = import_data()
    with pytest.raises(ValidationError):
        ImportRecord(**(data | dict(
            status="FAILED", finished_at=data["started_at"] - timedelta(seconds=1),
        )))


def test_client_accepts_explicit_missing_fields_and_suspended_status() -> None:
    client = ClientPersistence(**(client_data() | {
        "nome": "Não informado", "email": None, "renda_mensal": None,
        "data_cadastro": None, "status": "SUSPENSO",
        "missing_fields": ["nome", "email", "renda_mensal", "data_cadastro"],
    }))
    assert client.renda_mensal is None
    assert client.data_cadastro is None
    assert len(client.missing_fields) == 4
