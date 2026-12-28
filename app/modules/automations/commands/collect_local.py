import argparse
import json

from sqlalchemy.exc import SQLAlchemyError

from app.modules.automations.collectors.file_picker import FilePicker
from app.modules.automations.collectors.local_files import LocalFileCollector
from app.modules.imports import persist_clients_csv
from app.modules.imports.constants import DEFAULT_IMPORT_CHUNK_SIZE


def main() -> None:
    parser = argparse.ArgumentParser(description="Select CSV inputs, validate and persist accepted clients.")
    parser.add_argument("--input-dir", required=True, help="Directory containing the CSV files.")
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=DEFAULT_IMPORT_CHUNK_SIZE,
        help="Client rows per validation batch.",
    )
    parser.add_argument("--include-movements", action="store_true", help="Also select the movements CSV.")
    parser.add_argument("--reprocess", action="store_true", help="Process previously imported contents again using current rules.")
    arguments = parser.parse_args()
    if arguments.chunk_size <= 0:
        parser.error("--chunk-size must be a positive integer.")
    try:
        picker = FilePicker()
        selected = (
            picker.select(arguments.input_dir, include_movements=True)
            if arguments.include_movements else picker.select(arguments.input_dir)
        )
        if selected is None:
            print("Seleção cancelada. Nenhum arquivo foi coletado.")
            return
        files = LocalFileCollector(arguments.input_dir).collect(selected)
        options = {"reprocess": True} if arguments.reprocess else {}
        outcome = persist_clients_csv(files["clientes"], chunk_size=arguments.chunk_size, **options)
        result = outcome.validation
    except SQLAlchemyError:
        parser.exit(1, "Não foi possível confirmar a importação no banco. Execute novamente para consultar ou concluir a carga com segurança.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"Coleta ou validação falhou: {error}\n")
    print(json.dumps({
        "validation_id": str(result.id),
        "result_url": f"/imports/validations/{result.id}",
        "summary_persisted": True,
        "files": {name: str(path) for name, path in files.items()},
        "clients": result.clients.model_dump(),
        "movements": {"status": "not_validated"},
        "persisted": result.clients_persisted,
        "import_id": str(result.import_id),
        "reused": outcome.reused,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
