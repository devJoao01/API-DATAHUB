import subprocess
from pathlib import Path


class FilePicker:
    """Select the input files through the desktop file dialog."""

    def select(self, directory: str) -> dict[str, Path] | None:
        files = {}
        for role in ("clientes", "movimentacoes"):
            result = subprocess.run(
                [
                    "zenity", "--file-selection", f"--title=Selecione o CSV de {role}",
                    f"--filename={directory.rstrip('/')}/", "--file-filter=CSV | *.csv *.CSV",
                ],
                capture_output=True, text=True, check=False,
            )
            if result.returncode == 1:
                return None
            if result.returncode != 0:
                raise ValueError("Não foi possível abrir o seletor gráfico. Confira DISPLAY e XAUTHORITY.")
            files[role] = Path(result.stdout.rstrip("\n"))
        return files
