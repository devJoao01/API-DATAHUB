from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

import pytest

from app.modules.automations.collectors.file_picker import FilePicker


def test_picker_associates_files_with_the_selected_role() -> None:
    results = [CompletedProcess([], 0, "/input/a.csv\n"), CompletedProcess([], 0, "/input/b.csv\n")]
    with patch("app.modules.automations.collectors.file_picker.subprocess.run", side_effect=results):
        assert FilePicker().select("/input") == {
            "clientes": Path("/input/a.csv"),
            "movimentacoes": Path("/input/b.csv"),
        }


def test_cancel_second_dialog_discards_partial_selection() -> None:
    results = [CompletedProcess([], 0, "/input/a.csv\n"), CompletedProcess([], 1, "")]
    with patch("app.modules.automations.collectors.file_picker.subprocess.run", side_effect=results):
        assert FilePicker().select("/input") is None


def test_display_failure_is_reported() -> None:
    with patch(
        "app.modules.automations.collectors.file_picker.subprocess.run",
        return_value=CompletedProcess([], 2, ""),
    ), pytest.raises(ValueError, match="DISPLAY"):
        FilePicker().select("/input")
