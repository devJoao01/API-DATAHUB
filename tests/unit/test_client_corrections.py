from datetime import date
from io import BytesIO

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal
from pydantic import ValidationError

from app.modules.imports import ClientImportService
from app.modules.imports.processing.client_corrector import ClientCorrector
from app.modules.imports.schemas.validation_result import ClientValidationSummary

VALID = {
    "cliente_id": "001", "tipo_pessoa": "PF", "cpf_cnpj": "00123456789",
    "nome": "Ana", "email": "ana@example.com", "agencia": "0101",
    "data_cadastro": "2024-02-29", "status": "ATIVO", "renda_mensal": "1500,50",
}


def test_corrector_preserves_source_and_tracks_each_changed_cell_once() -> None:
    source = pd.DataFrame([{**VALID,
        "nome": " Ana ", "email": " ana@example.com ", "status": " ativo ",
        "cpf_cnpj": "001.234.567-89", "cidade": "São Paulo",
    }], index=[42])
    original = source.copy(deep=True)
    result = ClientCorrector().correct(source)
    assert_frame_equal(source, original)
    assert result.dataframe.index.tolist() == [42]
    assert result.dataframe.loc[42, "cidade"] == "São Paulo"
    assert result.dataframe.loc[42, "cpf_cnpj"] == "00123456789"
    assert result.dataframe.loc[42, "email"] == "ana@example.com"
    assert result.dataframe.loc[42, "status"] == "ATIVO"
    assert result.corrected_rows == 1
    assert result.corrections_by_field == {"nome": 1, "email": 1, "status": 1, "cpf_cnpj": 1}
    repeated = ClientCorrector().correct(result.dataframe)
    assert repeated.corrected_rows == 0
    assert repeated.corrections_by_field == {}
    assert_frame_equal(repeated.dataframe, result.dataframe)


def test_approved_missing_values_are_explicit_and_originals_preserved() -> None:
    source = pd.DataFrame([{**VALID,
        "nome": "", "email": "email-invalido", "status": "SUSPENSO",
        "renda_mensal": "texto", "data_cadastro": "2026-02-30",
    }])
    original = source.copy(deep=True)
    result = ClientCorrector().correct(source, reference_date=date(2026, 12, 25))
    assert_frame_equal(source, original)
    assert result.dataframe.loc[0, "nome"] == "Não informado"
    for field in ("email", "renda_mensal", "data_cadastro"):
        assert pd.isna(result.dataframe.loc[0, field])
    assert result.dataframe.loc[0, "status"] == "SUSPENSO"
    assert result.dataframe.loc[0, "missing_fields"] == ["nome", "email", "renda_mensal", "data_cadastro"]
    assert result.incomplete_rows == 1
    assert result.missing_by_field == {"nome": 1, "email": 1, "renda_mensal": 1, "data_cadastro": 1}
    report = ClientImportService().correct_and_validate(source, reference_date=date(2026, 12, 25))
    assert report.valid_rows == 1
    assert report.invalid_rows == report.total_issues == 0
    repeated = ClientCorrector().correct(result.dataframe, reference_date=date(2026, 12, 25))
    assert repeated.corrected_rows == 0
    assert repeated.incomplete_rows == 1
    assert_frame_equal(repeated.dataframe, result.dataframe)


def test_corrections_and_conflicts_remain_consistent_across_chunks() -> None:
    source = pd.DataFrame([
        {**VALID, "nome": " Ana ", "email": " ana@example.com "},
        {**VALID, "cliente_id": " 001 ", "nome": "Bia", "cpf_cnpj": "00987654321"},
    ])
    stream = BytesIO(source.to_csv(index=False, sep=";").encode())
    before = stream.getvalue()
    reports = list(ClientImportService().validate_csv(stream, chunk_size=1))
    assert sum(report.corrected_rows for report in reports) == 2
    assert sum(report.corrections_by_field.get("nome", 0) for report in reports) == 1
    assert sum(report.invalid_rows for report in reports) == 2
    assert [issue.code for report in reports for issue in report.issues] == ["duplicate_id", "duplicate_id"]
    assert reports[1].issues[0].value == " 001 "
    assert stream.getvalue() == before
    assert not stream.closed


def test_changed_row_can_remain_rejected() -> None:
    report = ClientImportService().correct_and_validate(pd.DataFrame([{**VALID, "email": " email-invalido ", "cpf_cnpj": "123"}]))
    assert report.corrected_rows == report.invalid_rows == 1
    assert report.issues[0].value == "123"
    assert report.missing_by_field == {"email": 1}


def test_old_summary_has_compatible_default_correction_counts() -> None:
    summary = ClientValidationSummary(
        total_rows=1, valid_rows=1, invalid_rows=0, total_issues=0, issues_by_code={},
    )
    assert summary.corrected_rows == 0
    assert summary.corrections_by_field == {}


@pytest.mark.parametrize("changes", [
    {"corrected_rows": 1, "corrections_by_field": {}},
    {"corrected_rows": 0, "corrections_by_field": {"nome": 1}},
    {"corrected_rows": 2, "corrections_by_field": {"nome": 2}},
])
def test_invalid_correction_counts_are_rejected(changes) -> None:
    with pytest.raises(ValidationError):
        ClientValidationSummary(
            total_rows=1, valid_rows=1, invalid_rows=0, total_issues=0, issues_by_code={},
            **changes,
        )


@pytest.mark.parametrize("status", ["SUSPENSO", " suspenso "])
def test_suspended_status_is_preserved_and_valid(status) -> None:
    report = ClientImportService().correct_and_validate(pd.DataFrame([{**VALID, "status": status}]))
    assert report.valid_rows == 1
    assert report.missing_by_field == {}


def test_unknown_status_and_conflicting_ids_are_still_rejected() -> None:
    source = pd.DataFrame([VALID, {**VALID, "nome": "", "status": "UNKNOWN"}])
    report = ClientImportService().correct_and_validate(source)
    assert report.invalid_rows == 2
    assert {issue.code for issue in report.issues} == {"duplicate_id", "invalid_status"}
    assert report.incomplete_rows == 1
