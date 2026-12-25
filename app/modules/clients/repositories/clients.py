from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.modules.clients.models.client import Client


class ClientRepository:
    """Persist client batches using the transaction owned by the caller."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert(self, clients: list[dict]) -> None:
        if not clients:
            return
        statement = insert(Client)
        statement = statement.on_conflict_do_update(
            index_elements=[Client.cliente_id],
            set_={column.name: statement.excluded[column.name] for column in Client.__table__.columns
                  if column.name != "cliente_id"},
        )
        # Executemany keeps SQL parameters bounded; no ORM objects accumulate in the session.
        self._session.execute(statement, sorted(clients, key=lambda client: client["cliente_id"]))
