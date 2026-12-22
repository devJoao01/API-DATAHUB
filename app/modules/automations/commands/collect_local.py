import argparse
import json
from collections import Counter
from contextlib import closing

from sqlalchemy.exc import SQLAlchemyError

from app.modules.automations.collectors.file_picker import FilePicker
from app.modules.automations.collectors.local_files import LocalFileCollector
from app.modules.imports import (
    ClientImportService,
    ClientValidationSummary,
    save_validation_result,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Select CSV inputs and validate clients without persisting records.")
    parser.add_argument("--input-dir", required=True, help="Directory containing the two CSV files.")
    parser.add_argument("--chunk-size", type=int, default=50_000, help="Client rows per validation batch.")
    arguments = parser.parse_args()
    if arguments.chunk_size <= 0:
        parser.error("--chunk-size must be a positive integer.")
    try:
        selected = FilePicker().select(arguments.input_dir)
        if selected is None:
            print("Seleção cancelada. Nenhum arquivo foi coletado.")
            return
        files = LocalFileCollector(arguments.input_dir).collect(selected)
        totals = {"total_rows": 0, "valid_rows": 0, "invalid_rows": 0, "total_issues": 0}
        issues_by_code = Counter()
        with closing(ClientImportService().validate_csv(
            files["clientes"], chunk_size=arguments.chunk_size,
        )) as reports:
            for report in reports:
                for field in totals:
                    totals[field] += getattr(report, field)
                issues_by_code.update(issue.code for issue in report.issues)
        result = save_validation_result(ClientValidationSummary(
            **totals, issues_by_code=dict(sorted(issues_by_code.items())),
        ))
    except SQLAlchemyError:
        parser.exit(1, "Não foi possível salvar o resumo da validação no banco.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"Coleta ou validação falhou: {error}\n")
    print(json.dumps({
        "validation_id": str(result.id),
        "result_url": f"/imports/validations/{result.id}",
        "summary_persisted": True,
        "files": {name: str(path) for name, path in files.items()},
        "clients": {**totals, "issues_by_code": dict(sorted(issues_by_code.items()))},
        "movements": {"status": "not_validated"},
        "persisted": False,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
