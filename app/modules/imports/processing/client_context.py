import pandas as pd


class ClientValidationContext:
    """Collect global conflicts from prepared keys for one import operation."""

    def __init__(self) -> None:
        self._seen_ids: set[str] = set()
        self._duplicate_ids: set[str] = set()
        self._document_owners: dict[str, str] = {}
        self._conflicting_documents: set[str] = set()
        self._final_duplicate_ids: frozenset[str] | None = None
        self._final_conflicting_documents: frozenset[str] | None = None

    @property
    def duplicate_ids(self) -> frozenset[str]:
        if self._final_duplicate_ids is not None:
            return self._final_duplicate_ids
        return frozenset(self._duplicate_ids)

    @property
    def conflicting_documents(self) -> frozenset[str]:
        if self._final_conflicting_documents is not None:
            return self._final_conflicting_documents
        return frozenset(self._conflicting_documents)

    def observe(self, identifiers: pd.Series, eligible_pairs: pd.DataFrame) -> None:
        """Receive nonempty IDs and eligible document/identifier pairs, already prepared."""
        if self._final_duplicate_ids is not None:
            raise RuntimeError("Cannot observe records after context finalization.")
        for identifier, count in identifiers.value_counts().items():
            if count > 1 or identifier in self._seen_ids:
                self._duplicate_ids.add(identifier)
            self._seen_ids.add(identifier)
        for document, identifier in eligible_pairs[["document", "identifier"]].drop_duplicates().itertuples(
            index=False, name=None
        ):
            owner = self._document_owners.setdefault(document, identifier)
            if owner != identifier:
                self._conflicting_documents.add(document)

    def finalize(self) -> None:
        """Freeze conflicts and release collection indexes; safe to call again."""
        if self._final_duplicate_ids is not None:
            return
        self._final_duplicate_ids = frozenset(self._duplicate_ids)
        self._final_conflicting_documents = frozenset(self._conflicting_documents)
        self._seen_ids.clear()
        self._document_owners.clear()
        self._duplicate_ids.clear()
        self._conflicting_documents.clear()
