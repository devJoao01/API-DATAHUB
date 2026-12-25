from uuid import UUID

import pandas as pd

from app.modules.clients.schemas.client_validation import ClientValidationReport


class PendingClientMapper:
    """Keep one original source row and every validation issue for each rejection."""

    def map(
        self,
        source_df: pd.DataFrame,
        report: ClientValidationReport,
        import_id: UUID,
    ) -> list[dict]:
        issues_by_row: dict[int | str, list[dict]] = {}
        for issue in report.issues:
            issues_by_row.setdefault(issue.row_index, []).append(issue.model_dump(mode="json"))

        pending = []
        for row_index, issues in issues_by_row.items():
            source = source_df.loc[row_index]
            pending.append({
                "import_id": import_id,
                "row_index": str(row_index),
                "source_data": {
                    str(column): None if pd.isna(value) else str(value)
                    for column, value in source.items()
                },
                "issues": issues,
            })
        return pending
