from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.modules.clients.models.client import Client


class ClientRepository:
    """Persist client batches using the transaction owned by the caller."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def lock_writes(self) -> None:
        """Serialize application client writes across imports and pending resolution."""
        schema_map = self._session.get_bind().get_execution_options().get("schema_translate_map", {})
        schema = schema_map.get(None) or "public"
        self._session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:namespace), 1)"),
            {"namespace": "api-datahub.clients:" + schema},
        )

    def document_owners(self, documents: list[str]) -> dict[str, set[str]]:
        owners: dict[str, set[str]] = {}
        if documents:
            for document, identifier in self._session.execute(
                select(Client.cpf_cnpj, Client.cliente_id).where(Client.cpf_cnpj.in_(documents))
            ):
                owners.setdefault(document, set()).add(identifier)
        return owners

    def upsert(self, clients: list[dict]) -> None:
        if not clients:
            return
        self.lock_writes()
        existing = {row["cliente_id"]: row for row in self._session.execute(
            select(Client.cliente_id, Client.nome, Client.email, Client.renda_mensal,
                   Client.data_cadastro, Client.missing_fields).where(
                Client.cliente_id.in_([row["cliente_id"] for row in clients]),
            )
        ).mappings()}
        prepared = []
        for incoming in clients:
            row = dict(incoming)
            clear = set(row.pop("_clear_fields", []))
            previous = existing.get(row["cliente_id"])
            missing = set(row["missing_fields"])
            if previous is not None:
                for field in tuple(missing - clear):
                    value = previous[field]
                    if field not in previous["missing_fields"] and value is not None:
                        row[field] = value
                        missing.remove(field)
            row["missing_fields"] = sorted(missing)
            prepared.append(row)
        clients = prepared
        statement = insert(Client)
        statement = statement.on_conflict_do_update(
            index_elements=[Client.cliente_id],
            set_={column.name: statement.excluded[column.name] for column in Client.__table__.columns
                  if column.name != "cliente_id"},
        )
        # Executemany keeps SQL parameters bounded; no ORM objects accumulate in the session.
        self._session.execute(statement, sorted(clients, key=lambda client: client["cliente_id"]))
