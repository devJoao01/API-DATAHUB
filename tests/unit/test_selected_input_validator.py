from pathlib import Path

import pytest

from app.modules.automations.collectors.selected_input_validator import (
    SelectedInputValidator,
)


def test_validates_pair_without_modifying_input(tmp_path: Path) -> None:
    expected = {}
    for name in ("clientes.csv", "movimentacoes.csv"):
        path = tmp_path / name
        path.write_bytes(b"id;value\n001;example\n")
        expected[name.removesuffix(".csv")] = path
    before = {name: path.read_bytes() for name, path in expected.items()}

    assert SelectedInputValidator(tmp_path).validate(expected) == expected
    assert {name: path.read_bytes() for name, path in expected.items()} == before


def test_missing_file_rejects_incomplete_pair(tmp_path: Path) -> None:
    (tmp_path / "clientes.csv").write_text("id\n001\n")
    with pytest.raises(FileNotFoundError):
        SelectedInputValidator(tmp_path).validate({"clientes": tmp_path / "clientes.csv", "movimentacoes": tmp_path / "movimentacoes.csv"})


def test_empty_file_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "clientes.csv").touch()
    with pytest.raises(ValueError, match="empty"):
        SelectedInputValidator(tmp_path).validate({"clientes": tmp_path / "clientes.csv", "movimentacoes": tmp_path / "movimentacoes.csv"})


def test_directory_is_not_accepted_as_csv(tmp_path: Path) -> None:
    (tmp_path / "clientes.csv").mkdir()
    with pytest.raises(ValueError, match="regular file"):
        SelectedInputValidator(tmp_path).validate({"clientes": tmp_path / "clientes.csv", "movimentacoes": tmp_path / "movimentacoes.csv"})


def test_symlink_outside_input_directory_is_rejected(tmp_path: Path) -> None:
    directory = tmp_path / "input"
    directory.mkdir()
    outside = tmp_path / "outside.csv"
    outside.write_text("id\n001\n")
    (directory / "clientes.csv").symlink_to(outside)
    with pytest.raises(ValueError, match="inside"):
        SelectedInputValidator(directory).validate({"clientes": directory / "clientes.csv", "movimentacoes": directory / "movimentacoes.csv"})


def test_selected_files_can_have_other_names(tmp_path: Path) -> None:
    selected = {}
    for role, filename in (("clientes", "cadastro.csv"), ("movimentacoes", "extrato.csv")):
        path = tmp_path / filename
        path.write_text("id\n001\n")
        selected[role] = path
    assert SelectedInputValidator(tmp_path).validate(selected) == selected


def test_same_file_cannot_fill_both_roles(tmp_path: Path) -> None:
    path = tmp_path / "dados.csv"
    path.write_text("id\n001\n")
    with pytest.raises(ValueError, match="different"):
        SelectedInputValidator(tmp_path).validate({"clientes": path, "movimentacoes": path})


def test_clients_only_selection_is_accepted(tmp_path: Path) -> None:
    path = tmp_path / "customers.CSV"
    path.write_text("id\n001\n")
    assert SelectedInputValidator(tmp_path).validate({"clientes": path}) == {"clientes": path}


@pytest.mark.parametrize("roles", [(), ("movimentacoes",), ("clientes", "products")])
def test_missing_clients_or_unknown_roles_are_rejected(tmp_path: Path, roles) -> None:
    path = tmp_path / "data.csv"
    path.write_text("id\n001\n")
    with pytest.raises(ValueError, match="clientes"):
        SelectedInputValidator(tmp_path).validate({role: path for role in roles})


def test_non_csv_client_selection_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "document.pdf"
    path.write_bytes(b"pdf")
    with pytest.raises(ValueError, match="CSV"):
        SelectedInputValidator(tmp_path).validate({"clientes": path})
