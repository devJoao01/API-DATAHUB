import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.modules.automations.commands.collect_local import main


@pytest.fixture(autouse=True)
def save_result():
    with patch(
        "app.modules.automations.commands.collect_local.save_validation_result",
        return_value=SimpleNamespace(id=uuid4()),
    ) as save:
        yield save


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


def test_command_validates_selected_clients_across_chunks(tmp_path, monkeypatch, capsys) -> None:
    files = write_inputs(tmp_path)
    original = {role: path.read_bytes() for role, path in files.items()}
    monkeypatch.setattr(sys, "argv", ["collect", "--input-dir", str(tmp_path), "--chunk-size", "1"])
    with patch("app.modules.automations.commands.collect_local.FilePicker.select", return_value=files):
        main()
    output = capsys.readouterr().out
    summary = json.loads(output)
    assert summary["clients"]["total_rows"] == 3
    assert summary["clients"]["valid_rows"] == 0
    assert summary["clients"]["invalid_rows"] == 3
    assert summary["clients"]["issues_by_code"]["duplicate_id"] == 2
    assert summary["clients"]["issues_by_code"]["required_name"] == 1
    assert summary["movements"]["status"] == "not_validated"
    assert summary["persisted"] is False
    assert summary["summary_persisted"] is True
    assert summary["result_url"].endswith(summary["validation_id"])
    assert "ana@example.com" not in output
    assert {role: path.read_bytes() for role, path in files.items()} == original


def test_cancel_does_not_start_validation(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "argv", ["collect", "--input-dir", str(tmp_path)])
    with patch("app.modules.automations.commands.collect_local.FilePicker.select", return_value=None), patch(
        "app.modules.automations.commands.collect_local.ClientImportService.validate_csv"
    ) as validate:
        main()
    validate.assert_not_called()
    assert "cancelada" in capsys.readouterr().out


def test_invalid_headers_fail_without_success_summary(tmp_path, monkeypatch, capsys) -> None:
    files = write_inputs(tmp_path)
    files["clientes"].write_text("unexpected\nvalue\n")
    monkeypatch.setattr(sys, "argv", ["collect", "--input-dir", str(tmp_path)])
    with patch("app.modules.automations.commands.collect_local.FilePicker.select", return_value=files):
        with pytest.raises(SystemExit) as error:
            main()
    assert error.value.code == 1
    output = capsys.readouterr()
    assert not output.out
    assert "Missing client columns" in output.err
