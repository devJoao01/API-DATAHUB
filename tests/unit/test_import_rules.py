from datetime import date

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from app.modules.clients import ClientService
from app.modules.clients.processing.client_normalizer import ClientNormalizer
from app.modules.clients.rules.client_rules import ClientRules


def validate_clients(dataframe: pd.DataFrame, *, reference_date: date) -> pd.DataFrame:
    report = ClientService().validate(dataframe, reference_date=reference_date)
    return pd.DataFrame(
        [issue.model_dump() for issue in report.issues],
        columns=["row_index", "field", "code", "value", "message"],
    )


def test_missing_names_are_reported_without_changing_original_data() -> None:
    dataframe = pd.DataFrame(
        {
            "cliente_id": ["001", "002", "003", "004", "005"],
            "nome": ["Ana", "", None, " \t ", " Bruno "],
        },
        index=[10, 20, 30, 40, 50],
    )
    dataframe = dataframe.assign(**{
        field: value for field, value in VALID_CLIENT.items() if field not in dataframe
    })
    original = dataframe.copy(deep=True)

    prepared = ClientNormalizer().normalize(dataframe)
    mask = ClientRules(prepared).missing_name()
    assert mask.tolist() == [False, True, True, True, False]
    inconsistencies = dataframe.loc[mask].copy()

    assert_frame_equal(inconsistencies, original.loc[[20, 30, 40]])
    assert_frame_equal(dataframe, original)
    inconsistencies.loc[20, "nome"] = "Edited report"
    assert_frame_equal(dataframe, original)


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


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("cliente_id", None, "required_id"),
        ("cliente_id", " ", "required_id"),
        ("tipo_pessoa", "EMPRESA", "invalid_person_type"),
        ("tipo_pessoa", None, "invalid_person_type"),
        ("cpf_cnpj", None, "invalid_document"),
        ("cpf_cnpj", "123", "invalid_document"),
        ("cpf_cnpj", "0012345678A", "invalid_document"),
        ("nome", "", "required_name"),
        ("nome", None, "required_name"),
        ("email", "ana@@example.com", "invalid_email"),
        ("email", "ana@example", "invalid_email"),
        ("email", "ana..silva@example.com", "invalid_email"),
        ("agencia", "101", "invalid_agency"),
        ("agencia", "01A1", "invalid_agency"),
        ("agencia", None, "invalid_agency"),
        ("data_cadastro", "2025-02-29", "invalid_registration_date"),
        ("data_cadastro", "2024-2-29", "invalid_registration_date"),
        ("data_cadastro", "29/02/2024", "invalid_registration_date"),
        ("data_cadastro", "2021-12-31", "invalid_registration_date"),
        ("data_cadastro", "2026-12-23", "invalid_registration_date"),
        ("data_cadastro", None, "invalid_registration_date"),
        ("status", "DESCONHECIDO", "invalid_status"),
        ("status", None, "invalid_status"),
        ("renda_mensal", None, "invalid_income"),
        ("renda_mensal", "-0,01", "invalid_income"),
        ("renda_mensal", "NaN", "invalid_income"),
        ("renda_mensal", "Infinity", "invalid_income"),
        ("renda_mensal", "1.500,50", "invalid_income"),
        ("renda_mensal", "1500.50", "invalid_income"),
        ("renda_mensal", "10,123", "invalid_income"),
    ],
)
def test_reports_invalid_field_and_preserves_input(field: str, value: object, code: str) -> None:
    dataframe = pd.DataFrame([{**VALID_CLIENT, field: value}], index=[42])
    original = dataframe.copy(deep=True)

    issues = validate_clients(dataframe, reference_date=REFERENCE_DATE)

    assert issues[["row_index", "field", "code"]].to_dict("records") == [
        {"row_index": 42, "field": field, "code": code}
    ]
    assert_frame_equal(dataframe, original)


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"tipo_pessoa": " pj ", "cpf_cnpj": "00.123.456/0001-99"},
        {"cpf_cnpj": "001.234.567-89"},
        {"nome": " Ana ", "status": " ativo ", "tipo_pessoa": " pf "},
        {"data_cadastro": "2022-01-01"},
        {"data_cadastro": "2026-12-22"},
        {"renda_mensal": "0"},
        {"renda_mensal": "0,00"},
        {"renda_mensal": "999999999999999999999,99"},
        {"email": ""},
        {"email": "Ana Silva <ana@example.com>"},
        {"status": "SUSPENSO"},
    ],
)
def test_accepts_valid_values_and_normalized_comparisons(changes: dict[str, str]) -> None:
    dataframe = pd.DataFrame([{**VALID_CLIENT, **changes}])
    original = dataframe.copy(deep=True)

    assert validate_clients(dataframe, reference_date=REFERENCE_DATE).empty
    assert_frame_equal(dataframe, original)


def test_emailstr_normalizes_display_name_for_client_persistence() -> None:
    dataframe = pd.DataFrame([{**VALID_CLIENT, "email": "Ana Silva <ana@example.com>"}])

    batch = ClientService().prepare_batch(dataframe, reference_date=REFERENCE_DATE)

    assert batch.dataframe.loc[0, "email"] == "ana@example.com"
    assert batch.report.corrections_by_field == {"email": 1}
    assert batch.report.issues == []


def test_duplicate_ids_report_all_rows_but_do_not_merge_them() -> None:
    dataframe = pd.DataFrame([
        VALID_CLIENT,
        {**VALID_CLIENT, "cliente_id": " 001 ", "cpf_cnpj": "00987654321"},
    ], index=[5, 9])

    issues = validate_clients(dataframe, reference_date=REFERENCE_DATE)

    assert issues[["row_index", "code"]].to_dict("records") == [
        {"row_index": 5, "code": "duplicate_id"},
        {"row_index": 9, "code": "duplicate_id"},
    ]
    assert issues["value"].tolist() == ["001", " 001 "]


def test_document_conflicts_are_detected_across_formats_and_different_ids() -> None:
    dataframe = pd.DataFrame([
        VALID_CLIENT,
        {**VALID_CLIENT, "cliente_id": "002", "cpf_cnpj": "001.234.567-89"},
    ], index=[12, 24])

    issues = validate_clients(dataframe, reference_date=REFERENCE_DATE)

    assert issues["code"].tolist() == ["conflicting_document", "conflicting_document"]
    assert issues["row_index"].tolist() == [12, 24]
    assert issues["value"].tolist() == ["00123456789", "001.234.567-89"]


def test_exact_duplicate_rows_only_report_duplicate_ids() -> None:
    dataframe = pd.DataFrame([VALID_CLIENT, VALID_CLIENT])

    issues = validate_clients(dataframe, reference_date=REFERENCE_DATE)

    assert issues["code"].tolist() == ["duplicate_id", "duplicate_id"]


def test_multiple_problems_on_same_row_are_preserved() -> None:
    dataframe = pd.DataFrame([{**VALID_CLIENT, "nome": " ", "status": "DESCONHECIDO"}], index=[7])

    issues = validate_clients(dataframe, reference_date=REFERENCE_DATE)

    assert set(issues["code"]) == {"required_name", "invalid_status"}
    assert issues["row_index"].tolist() == [7, 7]
    assert issues["value"].tolist() == [" ", "DESCONHECIDO"]


def test_empty_input_has_consistent_report_columns() -> None:
    dataframe = pd.DataFrame(columns=list(VALID_CLIENT))

    issues = validate_clients(dataframe, reference_date=REFERENCE_DATE)

    assert issues.empty
    assert issues.columns.tolist() == ["row_index", "field", "code", "value", "message"]


def test_missing_columns_have_explicit_error_without_values() -> None:
    dataframe = pd.DataFrame([VALID_CLIENT]).drop(columns=["nome", "status"])

    with pytest.raises(ValueError, match="Missing client columns: nome, status") as validation_error:
        validate_clients(dataframe, reference_date=REFERENCE_DATE)
    with pytest.raises(ValueError) as header_error:
        ClientService().require_columns(list(dataframe.columns))

    assert str(header_error.value) == str(validation_error.value)
