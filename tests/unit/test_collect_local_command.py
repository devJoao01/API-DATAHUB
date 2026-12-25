import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.modules.automations.commands.collect_local import main
from app.modules.imports.schemas.validation_result import (
    ClientValidationSummary,
    ValidationResult,
)
from app.modules.imports.services.client_persistence import ClientPersistenceResult


@pytest.fixture(autouse=True)
def persist_result():
    summary = ClientValidationSummary(
        total_rows=3, valid_rows=1, invalid_rows=2, total_issues=2,
        issues_by_code={"duplicate_id": 2}, corrected_rows=1,
        corrections_by_field={"nome": 1, "email": 1},
        incomplete_rows=1, missing_by_field={"nome": 1, "email": 1},
    )
    result = ValidationResult(
        id=uuid4(), created_at=datetime.now(timezone.utc), clients=summary,
        import_id=uuid4(), clients_persisted=True,
    )
    with patch(
        "app.modules.automations.commands.collect_local.persist_clients_csv",
        return_value=ClientPersistenceResult(result, reused=False),
    ) as persist:
        yield persist


def write_inputs(directory: Path) -> dict[str, Path]:
    clients = directory / "cadastro.csv"
    clients.write_text(
        "cliente_id;tipo_pessoa;cpf_cnpj;nome;email;agencia;data_cadastro;status;renda_mensal\n"
        "001;PF;00123456789;Ana;ana@example.com;0101;2024-02-29;ATIVO;1500,50\n"
        "002;PF;00987654321;;;0101;2024-02-29;ATIVO;1500,50\n"
        "001;PF;00123456789;Ana;ana@example.com;0101;2024-02-29;ATIVO;1500,50\n"
    )
    movements = directory / "extrato.csv"
    movements.write_text("id\n1\n")
    return {"clientes": clients, "movimentacoes": movements}


def test_command_persists_selected_clients(tmp_path, monkeypatch, capsys, persist_result) -> None:
    files = write_inputs(tmp_path)
    original = {role: path.read_bytes() for role, path in files.items()}
    monkeypatch.setattr(sys, "argv", ["collect", "--input-dir", str(tmp_path), "--chunk-size", "1"])
    with patch("app.modules.automations.commands.collect_local.FilePicker.select", return_value=files):
        main()
    output = capsys.readouterr().out
    summary = json.loads(output)
    assert summary["clients"]["total_rows"] == 3
    assert summary["clients"]["valid_rows"] == 1
    assert summary["clients"]["invalid_rows"] == 2
    assert summary["clients"]["issues_by_code"]["duplicate_id"] == 2
    assert "required_name" not in summary["clients"]["issues_by_code"]
    assert summary["clients"]["incomplete_rows"] == 1
    assert summary["clients"]["missing_by_field"] == {"nome": 1, "email": 1}
    assert summary["movements"]["status"] == "not_validated"
    assert summary["persisted"] is True
    assert summary["reused"] is False
    persist_result.assert_called_once_with(files["clientes"], chunk_size=1)
    assert summary["summary_persisted"] is True
    assert summary["result_url"].endswith(summary["validation_id"])
    assert "ana@example.com" not in output
    assert {role: path.read_bytes() for role, path in files.items()} == original


def test_cancel_does_not_start_validation(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "argv", ["collect", "--input-dir", str(tmp_path)])
    with patch("app.modules.automations.commands.collect_local.FilePicker.select", return_value=None), patch(
        "app.modules.automations.commands.collect_local.persist_clients_csv"
    ) as validate:
        main()
    validate.assert_not_called()
    assert "cancelada" in capsys.readouterr().out


def test_processing_failure_has_no_success_summary(tmp_path, monkeypatch, capsys, persist_result) -> None:
    files = write_inputs(tmp_path)
    persist_result.side_effect = ValueError("Missing client columns")
    monkeypatch.setattr(sys, "argv", ["collect", "--input-dir", str(tmp_path)])
    with patch("app.modules.automations.commands.collect_local.FilePicker.select", return_value=files):
        with pytest.raises(SystemExit) as error:
            main()
    assert error.value.code == 1
    output = capsys.readouterr()
    assert not output.out
    assert "Missing client columns" in output.err
