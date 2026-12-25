from datetime import date
from uuid import uuid4

import pandas as pd
from pandas.testing import assert_frame_equal

from app.modules.clients import ClientService
from app.modules.clients.processing.pending_client_mapper import PendingClientMapper


def test_pending_mapping_preserves_source_nulls_and_groups_issues():
    source = pd.DataFrame([{
        "cliente_id": "0001", "tipo_pessoa": "PF", "cpf_cnpj": "000123",
        "nome": "  Nome original  ", "email": pd.NA, "agencia": "1",
        "data_cadastro": "2024-02-29", "status": "ATIVO", "renda_mensal": "0,00",
        "extra": None,
    }], index=["source-009"])
    original = source.copy(deep=True)
    report = ClientService().correct_and_validate(source, reference_date=date(2026, 12, 25))
    import_id = uuid4()
    records = PendingClientMapper().map(source, report, import_id)
    assert len(records) == 1
    record = records[0]
    assert record["import_id"] == import_id
    assert record["row_index"] == "source-009"
    assert record["source_data"]["cliente_id"] == "0001"
    assert record["source_data"]["cpf_cnpj"] == "000123"
    assert record["source_data"]["nome"] == "  Nome original  "
    assert record["source_data"]["email"] is None
    assert record["source_data"]["extra"] is None
    assert {issue["code"] for issue in record["issues"]} == {"invalid_document", "invalid_agency"}
    assert_frame_equal(source, original)
