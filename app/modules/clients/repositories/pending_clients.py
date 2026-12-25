from sqlalchemy import insert
from sqlalchemy.orm import Session

from app.modules.clients.models.pending_client import PendingClient


class PendingClientRepository:
    """Persist rejected batches in the transaction owned by the caller."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add_many(self, rows: list[dict]) -> None:
        if rows:
            self._session.execute(insert(PendingClient), rows)
