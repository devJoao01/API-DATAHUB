import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from playwright.sync_api import APIRequestContext
from sqlalchemy import delete, select

from app.database import create_database
from app.modules.automations.commands.collect_local import main
from app.modules.clients.models.client import Client
from app.modules.clients.models.pending_client import PendingClient
from app.modules.imports.models.records import ImportExecution
from app.modules.imports.models.validation_result import ValidationResultRecord


@pytest.fixture
def bearer_headers() -> dict[str, str]:
    token = os.getenv("API_ACCESS_TOKEN", "")
    if not token:
        pytest.skip("API_ACCESS_TOKEN must match the running API for authenticated tests.")
    return {"Authorization": f"Bearer {token}"}


@contextmanager
def _collected_result(tmp_path, monkeypatch, capsys) -> Iterator[UUID]:
    """Exercise the real command, CSV parser, rules and storage; replace only GUI input."""
    clients = tmp_path / "cadastro.csv"
    prefix = uuid4().hex
    clients.write_text(
        "cliente_id;tipo_pessoa;cpf_cnpj;nome;email;agencia;data_cadastro;status;renda_mensal\n"
        f"{prefix}-001;PF;00123456789;Ana;ana@example.com;0101;2024-02-29;ATIVO;1500,50\n"
        f"{prefix}-002;PF;00987654321;Bia;bia@example.com;0101;2024-02-29;ATIVO;2000,00\n"
        f"{prefix}-003;PF;00345678901;;invalid;0101;2024-02-29;ATIVO;1000,00\n"
        f"{prefix}-004;PF;invalid;Pendente;pending@example.com;0101;2024-02-29;ATIVO;1000,00\n"
    )
    movements = tmp_path / "extrato.csv"
    movements.write_text("id\n1\n")
    before = clients.read_bytes()
    monkeypatch.setattr(sys, "argv", [
        "collect", "--input-dir", str(tmp_path), "--chunk-size", "1",
    ])
    content_sha256 = sha256(before).hexdigest()
    database = create_database()
    try:
        with patch(
            "app.modules.automations.commands.collect_local.FilePicker.select",
            return_value={"clientes": clients, "movimentacoes": movements},
        ):
            main()
        output = json.loads(capsys.readouterr().out)
        result_id = UUID(output["validation_id"])
        assert output["summary_persisted"] is True
        assert UUID(output["import_id"])
        assert output["persisted"] is True
        assert clients.read_bytes() == before
        yield result_id
    finally:
        try:
            # The command may commit before its output can be parsed or asserted.
            # Find only this fixture's unique content, independently of stdout.
            with database.session() as session:
                import_id = session.scalar(
                    select(ImportExecution.id).where(ImportExecution.content_sha256 == content_sha256)
                )
                if import_id is not None:
                    session.execute(delete(ValidationResultRecord).where(ValidationResultRecord.import_id == import_id))
                    session.execute(delete(PendingClient).where(PendingClient.import_id == import_id))
                    session.execute(delete(Client).where(Client.import_id == import_id))
                    session.execute(delete(ImportExecution).where(ImportExecution.id == import_id))
                    session.commit()
        finally:
            database.close()


@pytest.fixture
def saved_result(tmp_path, monkeypatch, capsys) -> Iterator[UUID]:
    with _collected_result(tmp_path, monkeypatch, capsys) as result_id:
        yield result_id


@pytest.mark.parametrize("failure", ["invalid_json", "failed_assertion"])
def test_collected_result_cleans_up_after_output_failure(tmp_path, monkeypatch, capsys, failure) -> None:
    database = create_database()
    committed_ids = {}
    collect = main

    def collect_then_corrupt_output() -> None:
        collect()
        output = json.loads(capsys.readouterr().out)
        import_id = UUID(output["import_id"])
        committed_ids["import_id"] = import_id
        with database.session() as session:
            assert session.get(ImportExecution, import_id) is not None
            assert session.scalar(select(Client.cliente_id).where(Client.import_id == import_id)) is not None
            assert session.scalar(select(PendingClient.id).where(PendingClient.import_id == import_id)) is not None
            assert session.scalar(
                select(ValidationResultRecord.id).where(ValidationResultRecord.import_id == import_id)
            ) is not None
        if failure == "invalid_json":
            print("invalid command output")
        else:
            output["summary_persisted"] = False
            print(json.dumps(output))

    expected_error = json.JSONDecodeError if failure == "invalid_json" else AssertionError
    try:
        with patch(f"{__name__}.main", side_effect=collect_then_corrupt_output):
            with pytest.raises(expected_error):
                with _collected_result(tmp_path, monkeypatch, capsys):
                    pytest.fail("The corrupted output should prevent the fixture from yielding.")
        import_id = committed_ids["import_id"]
        with database.session() as session:
            assert session.get(ImportExecution, import_id) is None
            for model in (Client, PendingClient, ValidationResultRecord):
                assert session.scalar(select(model.import_id).where(model.import_id == import_id)) is None
    finally:
        database.close()


@pytest.mark.parametrize("authorization", [None, "Basic example", "Bearer", "Bearer incorrect-token"])
def test_validation_rejects_missing_or_invalid_token(api_request: APIRequestContext, authorization) -> None:
    headers = {} if authorization is None else {"Authorization": authorization}
    response = api_request.get(f"/imports/validations/{uuid4()}", headers=headers)
    assert response.status == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {"detail": "Invalid or missing access token."}


def test_saved_validation_requires_authentication(api_request, bearer_headers, saved_result) -> None:
    path = f"/imports/validations/{saved_result}"
    assert api_request.get(path).status == 401
    response = api_request.get(path, headers=bearer_headers)
    assert response.status == 200
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert set(body) == {"id", "created_at", "clients", "movements_status", "clients_persisted", "import_id"}
    assert body["id"] == str(saved_result)
    assert body["clients"] == {
        "total_rows": 4, "valid_rows": 3, "invalid_rows": 1, "total_issues": 1,
        "issues_by_code": {"invalid_document": 1},
        "corrected_rows": 1, "corrections_by_field": {"nome": 1, "email": 1},
        "incomplete_rows": 1, "missing_by_field": {"nome": 1, "email": 1},
    }
    assert body["movements_status"] == "not_validated"
    assert body["clients_persisted"] is True
    assert UUID(body["import_id"])
    assert "files" not in body


def test_unknown_validation_returns_404(api_request, bearer_headers) -> None:
    response = api_request.get(f"/imports/validations/{uuid4()}", headers=bearer_headers)
    assert response.status == 404
    assert response.json() == {"detail": "Validation result not found."}


def test_invalid_uuid_returns_422_after_authentication(api_request, bearer_headers) -> None:
    path = "/imports/validations/not-a-uuid"
    assert api_request.get(path).status == 401
    response = api_request.get(path, headers=bearer_headers)
    assert response.status == 422
    assert response.json()["detail"][0]["loc"] == ["path", "result_id"]


def test_swagger_declares_bearer_security(api_request) -> None:
    response = api_request.get("/openapi.json")
    assert response.status == 200
    schema = response.json()
    operation = schema["paths"]["/imports/validations/{result_id}"]["get"]
    assert operation["security"] == [{"AccessToken": []}]
    assert schema["components"]["securitySchemes"]["AccessToken"]["scheme"] == "bearer"


def test_pending_api_filters_resolves_and_preserves_original(api_request, bearer_headers, saved_result):
    summary = api_request.get(f"/imports/validations/{saved_result}", headers=bearer_headers).json()
    parameters = {"import_id": summary["import_id"], "reason": "invalid_document", "status": "PENDING"}
    assert api_request.get("/clients/pending", params=parameters).status == 401
    page = api_request.get("/clients/pending", params=parameters, headers=bearer_headers)
    assert page.status == 200
    assert page.json()["total"] == 1
    pending = page.json()["items"][0]
    path = f"/clients/pending/{pending['id']}/resolve"
    document = str(uuid4().int % (10 ** 11)).zfill(11)
    correction = {"corrections": {"cpf_cnpj": document}, "clear_fields": []}
    assert api_request.patch(path, data=correction).status == 401
    invalid = api_request.patch(path, data={"corrections": {"cpf_cnpj": "invalid"}}, headers=bearer_headers)
    assert invalid.status == 422
    resolved = api_request.patch(path, data=correction, headers=bearer_headers)
    assert resolved.status == 200
    body = resolved.json()
    assert body["status"] == "RESOLVED"
    assert body["source_data"]["cpf_cnpj"] == "invalid"
    assert body["corrected_data"]["cpf_cnpj"] == document
    assert api_request.patch(path, data=correction, headers=bearer_headers).json() == body
    changed = {"corrections": {"nome": "Different correction"}}
    assert api_request.patch(path, data=changed, headers=bearer_headers).status == 409
    parameters["status"] = "RESOLVED"
    assert api_request.get("/clients/pending", params=parameters, headers=bearer_headers).json()["total"] == 1


def test_attempts_api_is_protected_and_reports_committed_import(api_request, bearer_headers, saved_result):
    summary = api_request.get(f"/imports/validations/{saved_result}", headers=bearer_headers).json()
    assert api_request.get("/imports/attempts").status == 401
    response = api_request.get("/imports/attempts", params={"import_id": summary["import_id"]}, headers=bearer_headers)
    assert response.status == 200
    assert len(response.json()) == 1
    attempt = response.json()[0]
    assert attempt["status"] == "SUCCEEDED"
    assert attempt["finished_at"] is not None
    assert "source_data" not in attempt and "error_message" not in attempt
    assert api_request.get("/imports/attempts?limit=101", headers=bearer_headers).status == 422
