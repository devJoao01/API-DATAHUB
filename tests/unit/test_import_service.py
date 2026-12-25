from datetime import date

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal
from pydantic import ValidationError

from app.modules.imports import (
    ClientImportService,
    ClientValidationIssue,
    ClientValidationReport,
)

REFERENCE_DATE = date(2026, 12, 22)
VALID_CLIENT = {
    "cliente_id": "001",
    "tipo_pessoa": "PF",
    "cpf_cnpj": "00123456789",
    "nome": "Ana",
    "email": "ana@example.com",
    "agencia": "0101",
    "data_cadastro": "2024-02-29",
    "status": "ATIVO",
    "renda_mensal": "1500,50",
}


def test_service_returns_serializable_report_and_counts_rows_once() -> None:
    dataframe = pd.DataFrame([
        VALID_CLIENT,
        {**VALID_CLIENT, "cliente_id": "002", "cpf_cnpj": "00987654321", "nome": " ", "status": "DESCONHECIDO"},
    ], index=[10, 42])
    original = dataframe.copy(deep=True)

    report = ClientImportService().validate(dataframe, reference_date=REFERENCE_DATE)

    assert isinstance(report, ClientValidationReport)
    assert report.total_rows == 2
    assert report.valid_rows == 1
    assert report.invalid_rows == 1
    assert report.total_issues == 2
    assert all(isinstance(issue, ClientValidationIssue) for issue in report.issues)
    assert [issue.row_index for issue in report.issues] == [42, 42]
    assert [issue.value for issue in report.issues] == [" ", "DESCONHECIDO"]
    assert ClientValidationReport.model_validate_json(report.model_dump_json()) == report
    assert_frame_equal(dataframe, original)


@pytest.mark.parametrize("missing", [None, pd.NA, float("nan")])
def test_missing_source_values_are_serialized_as_null(missing: object) -> None:
    dataframe = pd.DataFrame([{**VALID_CLIENT, "nome": missing}])

    report = ClientImportService().validate(dataframe, reference_date=REFERENCE_DATE)

    assert report.invalid_rows == 1
    assert report.issues[0].value is None
    assert '"value":null' in report.model_dump_json()


def test_string_indexes_are_preserved() -> None:
    dataframe = pd.DataFrame([{**VALID_CLIENT, "nome": ""}], index=["source-001"])

    report = ClientImportService().validate(dataframe, reference_date=REFERENCE_DATE)

    assert report.issues[0].row_index == "source-001"


@pytest.mark.parametrize("empty", [False, True])
def test_valid_and_empty_inputs_have_no_issues(empty: bool) -> None:
    dataframe = pd.DataFrame(columns=list(VALID_CLIENT)) if empty else pd.DataFrame([VALID_CLIENT])

    report = ClientImportService().validate(dataframe, reference_date=REFERENCE_DATE)

    assert report.total_rows == (0 if empty else 1)
    assert report.valid_rows == report.total_rows
    assert report.invalid_rows == report.total_issues == 0
    assert report.issues == []


def test_duplicate_index_labels_fail_without_silently_miscounting_records() -> None:
    dataframe = pd.DataFrame([VALID_CLIENT, VALID_CLIENT], index=[1, 1])

    with pytest.raises(ValueError, match="unique DataFrame index"):
        ClientImportService().validate(dataframe, reference_date=REFERENCE_DATE)


@pytest.mark.parametrize(
    "changes",
    [
        {"total_rows": -1},
        {"valid_rows": -1},
        {"invalid_rows": -1},
        {"total_issues": -1},
        {"total_rows": "1"},
        {"total_rows": True},
        {"total_rows": 1, "valid_rows": 0, "invalid_rows": 0},
        {"total_issues": 1},
        {"total_rows": 1, "valid_rows": 0, "invalid_rows": 1},
        {"unexpected": "field"},
    ],
)
def test_report_rejects_inconsistent_or_invalid_counts(changes: dict[str, object]) -> None:
    values = {"total_rows": 0, "valid_rows": 0, "invalid_rows": 0, "total_issues": 0, "issues": []}

    with pytest.raises(ValidationError):
        ClientValidationReport.model_validate({**values, **changes})


def test_issue_contract_preserves_leading_zeros_and_rejects_unknown_fields() -> None:
    values = {
        "row_index": 0, "field": "cpf_cnpj", "code": "invalid_document",
        "value": "000123", "message": "Unexpected digit count.",
    }
    issue = ClientValidationIssue.model_validate(values)
    assert issue.value == "000123"

    with pytest.raises(ValidationError):
        ClientValidationIssue.model_validate({**values, "unexpected": "field"})
