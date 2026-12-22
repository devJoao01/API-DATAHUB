import argparse
import json

from app.modules.automations.collectors.file_picker import FilePicker
from app.modules.automations.collectors.local_files import LocalFileCollector


def main() -> None:
    parser = argparse.ArgumentParser(description="Select both CSV inputs without importing records.")
    parser.add_argument("--input-dir", required=True, help="Directory containing the two CSV files.")
    arguments = parser.parse_args()
    try:
        selected = FilePicker().select(arguments.input_dir)
        if selected is None:
            print("Seleção cancelada. Nenhum arquivo foi coletado.")
            return
        files = LocalFileCollector(arguments.input_dir).collect(selected)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Collection failed: {error}\n")
    print(json.dumps({name: str(path) for name, path in files.items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
