from datetime import UTC, datetime
from uuid import UUID

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.clients.models.client import Client
from app.modules.clients.models.pending_client import PendingClient
from app.modules.clients.processing.client_mapper import ClientPersistenceMapper
from app.modules.clients.repositories.clients import ClientRepository
from app.modules.clients.schemas.pending_client import PendingResolution
from app.modules.clients.services.client_service import ClientService


class PendingResolutionError(ValueError):
    def __init__(self, status_code: int, message: str) -> None:
        self.status_code = status_code
        super().__init__(message)


class PendingResolutionService:
    """Resolve a rejected row atomically; the caller owns the transaction."""

    def resolve(self, session: Session, identifier: UUID, request: PendingResolution) -> PendingClient:
        repository = ClientRepository(session)
        repository.lock_writes()
        pending = session.scalar(select(PendingClient).where(
            PendingClient.id == identifier,
        ).with_for_update())
        if pending is None:
            raise PendingResolutionError(404, "Pending client not found.")
        payload = request.model_dump(mode="json")
        payload["clear_fields"] = sorted(payload["clear_fields"])
        if pending.status == "RESOLVED":
            if pending.resolution_request != payload:
                raise PendingResolutionError(409, "Pending client already resolved with a different correction.")
            return pending
        if any(issue["code"] == "duplicate_id" for issue in pending.issues):
            replacement = request.corrections.get("cliente_id", "").strip()
            if not replacement or replacement == (pending.source_data.get("cliente_id") or "").strip():
                raise PendingResolutionError(422, "Duplicate IDs require an explicit replacement client ID.")
            if session.get(Client, replacement) is not None:
                raise PendingResolutionError(409, "Replacement client ID is already in use.")
        values = {**pending.source_data, **request.corrections}
        for field in request.clear_fields:
            values[field] = ""
        source = pd.DataFrame([values])
        service = ClientService()
        batch = service.prepare_batch(source)
        service.validate_against_database(batch, source, session)
        if batch.report.invalid_rows:
            codes = sorted({issue.code for issue in batch.report.issues})
            raise PendingResolutionError(422, "Correction still violates client rules: " + ", ".join(codes))
        missing = batch.dataframe.iloc[0]["missing_fields"]
        if any(field in missing for field in request.corrections):
            raise PendingResolutionError(422, "Corrected fields must contain valid values; use clear_fields to remove optional data.")
        rows = ClientPersistenceMapper().map(batch.dataframe, pending.import_id)
        rows[0]["_clear_fields"] = request.clear_fields
        repository.upsert(rows)
        pending.corrected_data = {
            str(column): None if pd.isna(value) else str(value)
            for column, value in batch.dataframe.iloc[0].items() if column != "missing_fields"
        }
        pending.resolution_request = payload
        pending.status = "RESOLVED"
        pending.resolved_at = datetime.now(UTC)
        pending.resolved_client_id = rows[0]["cliente_id"]
        session.flush()
        return pending
