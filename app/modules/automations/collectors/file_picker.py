import subprocess
from pathlib import Path

PICKER_TIMEOUT_SECONDS = 120


class FilePicker:
    """Select the input files through the desktop file dialog."""

    def select(self, directory: str, *, include_movements: bool = False) -> dict[str, Path] | None:
        files = {}
        roles = ("clientes", "movimentacoes") if include_movements else ("clientes",)
        for role in roles:
            try:
                result = subprocess.run(
                    [
                        "zenity", "--file-selection", f"--title=Selecione o CSV de {role}",
                        f"--filename={directory.rstrip('/')}/", "--file-filter=CSV | *.csv *.CSV",
                    ],
                    capture_output=True, text=True, check=False, timeout=PICKER_TIMEOUT_SECONDS,
                )
            except FileNotFoundError as error:
                raise ValueError("Zenity não foi encontrado. Instale o Zenity para usar a coleta gráfica.") from error
            except subprocess.TimeoutExpired as error:
                raise ValueError(
                    f"O seletor de arquivos excedeu o limite de espera de {PICKER_TIMEOUT_SECONDS} segundos."
                ) from error
            except OSError as error:
                raise ValueError(f"Não foi possível iniciar o seletor Zenity: {error}") from error
            if result.returncode == 1:
                return None
            if result.returncode != 0:
                detail = (result.stderr or "").strip()
                message = f"Zenity encerrou com código {result.returncode}. Confira o ambiente gráfico."
                if detail:
                    message = f"{message} {detail}"
                raise ValueError(message)
            files[role] = Path(result.stdout.rstrip("\n"))
        return files
