from contextlib import closing
from datetime import date
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from app.modules.clients import ClientService
from app.modules.imports import ClientImportService, CsvReader, ImportService

REFERENCE_DATE = date(2026, 12, 22)
CLIENT = {
    "cliente_id": "001", "tipo_pessoa": "PF", "cpf_cnpj": "00123456789",
    "nome": "Ana", "email": "ana@example.com", "agencia": "0101",
    "data_cadastro": "2024-02-29", "status": "ATIVO", "renda_mensal": "1500,50",
}


def write_clients(tmp_path: Path, records: list[dict]) -> Path:
    path = tmp_path / "clients.csv"
    pd.DataFrame(records, columns=list(CLIENT)).to_csv(
        path, sep=";", encoding="utf-8-sig", index=False
    )
    return path


def test_reader_preserves_text_empty_values_and_global_indexes(tmp_path: Path) -> None:
    path = write_clients(tmp_path, [
        {**CLIENT, "cliente_id": f"00{i}", "nome": name}
        for i, name in enumerate(["NA", "", "NULL", " Ana ", "Ana\nMaria"])
    ])

    with CsvReader(path, chunk_size=2) as reader:
        assert reader.read_headers() == list(CLIENT)
        reader.rewind()
        with closing(reader.iter_chunks()) as chunks:
            batches = list(chunks)

    assert [len(batch) for batch in batches] == [2, 2, 1]
    assert [batch.index.tolist() for batch in batches] == [[0, 1], [2, 3], [4]]
    assert batches[0]["cliente_id"].tolist() == ["000", "001"]
    assert batches[0]["nome"].tolist() == ["NA", ""]
    assert batches[1]["nome"].tolist() == ["NULL", " Ana "]
    assert batches[2]["nome"].tolist() == ["Ana\nMaria"]


@pytest.mark.parametrize("size", [0, -1, True, 1.5, "2"])
def test_invalid_chunk_size_is_rejected(tmp_path: Path, size: object) -> None:
    path = write_clients(tmp_path, [CLIENT])

    with pytest.raises(ValueError, match="positive integer"):
        CsvReader(path, chunk_size=size)
    with pytest.raises(ValueError, match="positive integer"):
        next(ClientImportService().validate_csv(path, chunk_size=size))


@pytest.mark.parametrize("size", [0, -1, True, False, 1.5, "2", None])
def test_import_entry_rejects_invalid_chunk_size_before_io(tmp_path: Path, size: object) -> None:
    database = Mock()
    service = ImportService(database)
    with patch.object(service, "_import_once") as execute:
        with pytest.raises(ValueError, match="positive integer"):
            service.import_csv(tmp_path / "not-opened.csv", chunk_size=size)
    execute.assert_not_called()
    database.session.assert_not_called()


@pytest.mark.parametrize("chunk_size", [1, 2, 3, 20])
def test_chunked_results_match_full_file_including_cross_batch_conflicts(
    tmp_path: Path, chunk_size: int
) -> None:
    records = [
        CLIENT,
        {**CLIENT, "cliente_id": "002", "cpf_cnpj": "00987654321", "nome": "", "status": "SUSPENSO"},
        {**CLIENT, "cliente_id": "003", "cpf_cnpj": "00555555555"},
        {**CLIENT, "cliente_id": "004", "cpf_cnpj": "001.234.567-89"},
        {**CLIENT, "cliente_id": " 001 ", "cpf_cnpj": "00444444444"},
    ]
    path = write_clients(tmp_path, records)
    dataframe = pd.read_csv(path, sep=";", dtype="string", keep_default_na=False)
    service = ClientImportService()
    expected = ClientService().correct_and_validate(dataframe, reference_date=REFERENCE_DATE)
    actual_issues = []
    total_rows = invalid_rows = valid_rows = 0

    for report in service.validate_csv(path, chunk_size=chunk_size, reference_date=REFERENCE_DATE):
        assert report.total_rows <= chunk_size
        total_rows += report.total_rows
        invalid_rows += report.invalid_rows
        valid_rows += report.valid_rows
        actual_issues.extend(issue.model_dump() for issue in report.issues)

    def key(issue):
        return (issue["row_index"], issue["code"])

    assert sorted(actual_issues, key=key) == sorted(
        [issue.model_dump() for issue in expected.issues], key=key
    )
    assert (total_rows, invalid_rows, valid_rows) == (
        expected.total_rows, expected.invalid_rows, expected.valid_rows
    )
    assert {issue["row_index"] for issue in actual_issues if issue["code"] == "duplicate_id"} == {0, 4}
    assert {issue["row_index"] for issue in actual_issues if issue["code"] == "conflicting_document"} == {0, 3}


def test_context_is_not_shared_between_files(tmp_path: Path) -> None:
    service = ClientImportService()
    path = write_clients(tmp_path, [CLIENT, CLIENT])
    assert sum(report.total_issues for report in service.validate_csv(path, chunk_size=1)) == 2
    path = write_clients(tmp_path, [CLIENT])
    assert sum(report.total_issues for report in service.validate_csv(path, chunk_size=1)) == 0


def test_header_only_produces_empty_report_and_checks_required_columns(tmp_path: Path) -> None:
    path = write_clients(tmp_path, [])
    reports = list(ClientImportService().validate_csv(path, chunk_size=2))
    assert len(reports) == 1
    assert reports[0].total_rows == reports[0].total_issues == 0

    path.write_text("cliente_id;nome\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Missing client columns"):
        next(ClientImportService().validate_csv(path))


def test_early_close_releases_reader(tmp_path: Path) -> None:
    path = write_clients(tmp_path, [CLIENT, CLIENT])
    reader = pd.read_csv(path, sep=";", chunksize=1, dtype="string", keep_default_na=False)
    with patch("app.modules.imports.readers.csv_reader.pd.read_csv", return_value=reader):
        with CsvReader(path, chunk_size=1) as csv_reader:
            with closing(csv_reader.iter_chunks()) as chunks:
                next(chunks)
        assert reader.handles.handle.closed


def test_parse_failure_propagates_and_closes_source(tmp_path: Path) -> None:
    path = write_clients(tmp_path, [CLIENT])
    with path.open("a") as source:
        source.write('"unterminated')
    with pytest.raises(pd.errors.ParserError):
        list(ClientImportService().validate_csv(path, chunk_size=1))


def test_uploaded_stream_can_be_reused_after_early_validation_stop(tmp_path: Path) -> None:
    path = write_clients(tmp_path, [CLIENT, CLIENT])
    source = BytesIO(path.read_bytes())
    source.seek(5)
    service = ClientImportService()

    with closing(service.validate_csv(source, chunk_size=1, reference_date=REFERENCE_DATE)) as reports:
        first = next(reports)
        assert first.total_rows == first.invalid_rows == first.total_issues == 1
        assert first.issues[0].code == "duplicate_id"

    assert not source.closed
    source.seek(0)
    assert sum(
        report.total_issues
        for report in service.validate_csv(source, chunk_size=1, reference_date=REFERENCE_DATE)
    ) == 2
    assert not source.closed


def test_empty_ids_in_separate_chunks_are_not_duplicate_clients(tmp_path: Path) -> None:
    path = write_clients(tmp_path, [
        {**CLIENT, "cliente_id": ""},
        {**CLIENT, "cliente_id": " "},
    ])
    codes = [
        issue.code
        for report in ClientImportService().validate_csv(path, chunk_size=1, reference_date=REFERENCE_DATE)
        for issue in report.issues
    ]
    assert codes == ["required_id", "required_id"]
