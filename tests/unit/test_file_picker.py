import subprocess
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

import pytest

from app.modules.automations.collectors.file_picker import (
    PICKER_TIMEOUT_SECONDS,
    FilePicker,
)


def test_picker_associates_files_with_the_selected_role() -> None:
    results = [CompletedProcess([], 0, "/input/a.csv\n"), CompletedProcess([], 0, "/input/b.csv\n")]
    with patch("app.modules.automations.collectors.file_picker.subprocess.run", side_effect=results):
        assert FilePicker().select("/input", include_movements=True) == {
            "clientes": Path("/input/a.csv"),
            "movimentacoes": Path("/input/b.csv"),
        }


def test_cancel_second_dialog_discards_partial_selection() -> None:
    results = [CompletedProcess([], 0, "/input/a.csv\n"), CompletedProcess([], 1, "")]
    with patch("app.modules.automations.collectors.file_picker.subprocess.run", side_effect=results):
        assert FilePicker().select("/input", include_movements=True) is None


def test_display_failure_is_reported() -> None:
    with patch(
        "app.modules.automations.collectors.file_picker.subprocess.run",
        return_value=CompletedProcess([], 2, ""),
    ), pytest.raises(ValueError, match="código 2"):
        FilePicker().select("/input")


def test_missing_zenity_has_a_specific_error() -> None:
    with patch(
        "app.modules.automations.collectors.file_picker.subprocess.run",
        side_effect=FileNotFoundError,
    ), pytest.raises(ValueError, match="Zenity não foi encontrado"):
        FilePicker().select("/input")


def test_picker_timeout_has_a_specific_error() -> None:
    with patch(
        "app.modules.automations.collectors.file_picker.subprocess.run",
        side_effect=subprocess.TimeoutExpired("zenity", PICKER_TIMEOUT_SECONDS),
    ) as run, pytest.raises(ValueError, match="limite de espera"):
        FilePicker().select("/input")
    assert run.call_args.kwargs["timeout"] == PICKER_TIMEOUT_SECONDS


def test_picker_selects_only_clients_by_default() -> None:
    with patch(
        "app.modules.automations.collectors.file_picker.subprocess.run",
        return_value=CompletedProcess([], 0, "/input/clients.csv\n"),
    ) as dialog:
        assert FilePicker().select("/input") == {"clientes": Path("/input/clients.csv")}
    dialog.assert_called_once()


def test_cancel_first_dialog_does_not_open_another() -> None:
    with patch(
        "app.modules.automations.collectors.file_picker.subprocess.run",
        return_value=CompletedProcess([], 1, ""),
    ) as dialog:
        assert FilePicker().select("/input", include_movements=True) is None
    dialog.assert_called_once()
