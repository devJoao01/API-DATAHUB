from pathlib import Path


class SelectedInputValidator:
    """Check selected CSV paths without reading or processing their contents."""

    def __init__(self, input_directory: str | Path) -> None:
        self._input_directory = Path(input_directory)

    def validate(self, selected: dict[str, Path]) -> dict[str, Path]:
        directory = self._input_directory.resolve(strict=True)
        if not directory.is_dir():
            raise NotADirectoryError("The configured CSV input must be a directory.")

        if "clientes" not in selected or set(selected) - {"clientes", "movimentacoes"}:
            raise ValueError("Select a clientes CSV and optionally a movimentacoes CSV.")

        files = {}
        for name, path in selected.items():
            resolved = path.resolve(strict=True)
            if not resolved.is_relative_to(directory):
                raise ValueError(f"Input file must remain inside the configured directory: {name}")
            if resolved.suffix.lower() != ".csv":
                raise ValueError(f"Expected a CSV file: {name}")
            if not resolved.is_file():
                raise ValueError(f"Expected a regular file: {name}")
            with resolved.open("rb") as source:
                if not source.read(1):
                    raise ValueError(f"Input file is empty: {name}")
            files[name] = resolved
        if len(set(files.values())) != len(files):
            raise ValueError("Select a different file for each input.")
        return files
