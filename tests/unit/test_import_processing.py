from io import BytesIO

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from app.modules.clients.processing.client_context import ClientValidationContext
from app.modules.clients.processing.client_normalizer import ClientNormalizer
from app.modules.imports.readers.csv_reader import CsvReader


def test_normalizer_prepares_comparisons_without_changing_received_values() -> None:
    dataframe = pd.DataFrame({
        "cliente_id": [" 001 ", "002"],
        "tipo_pessoa": [" pf ", "pj"],
        "cpf_cnpj": [" 001.234.567-89 ", "00.123.456/0001-00"],
        "nome": [" Ana ", None],
        "email": [" ANA@example.com ", "NULL"],
        "agencia": [" 0101 ", "0002"],
        "data_cadastro": [" 2024-02-29 ", "NA"],
        "status": [" ativo ", "inativo"],
        "renda_mensal": [" 1500,50 ", "0,00"],
    }, index=[10, 42])
    original = dataframe.copy(deep=True)

    prepared = ClientNormalizer().normalize(dataframe)

    assert_frame_equal(dataframe, original)
    assert prepared.index.tolist() == [10, 42]
    assert prepared["cliente_id"].tolist() == ["001", "002"]
    assert prepared["cpf_cnpj"].tolist() == ["00123456789", "00123456000100"]
    assert prepared["tipo_pessoa"].tolist() == ["PF", "PJ"]
    assert prepared["status"].tolist() == ["ATIVO", "INATIVO"]
    assert prepared["nome"].tolist() == ["Ana", ""]
    assert prepared["email"].tolist() == ["ANA@example.com", "NULL"]
    assert prepared["agencia"].tolist() == ["0101", "0002"]
    assert prepared["data_cadastro"].tolist() == ["2024-02-29", "NA"]
    assert prepared["renda_mensal"].tolist() == ["1500,50", "0,00"]


def test_normalizer_prepares_only_keys_for_global_context() -> None:
    dataframe = pd.DataFrame({
        "cliente_id": [" 001 "],
        "tipo_pessoa": [" pf "],
        "cpf_cnpj": ["001.234.567-89"],
    }, index=["source-001"])
    original = dataframe.copy(deep=True)

    prepared = ClientNormalizer().normalize_keys(dataframe)

    assert_frame_equal(dataframe, original)
    assert set(prepared.columns) == {"cliente_id", "tipo_pessoa", "cpf_cnpj"}
    assert prepared.index.tolist() == ["source-001"]
    assert prepared.loc["source-001"].to_dict() == {
        "cliente_id": "001", "tipo_pessoa": "PF", "cpf_cnpj": "00123456789",
    }


def observe_keys(
    context: ClientValidationContext,
    identifiers: list[str],
    pairs: list[tuple[str, str]],
) -> None:
    context.observe(
        pd.Series(identifiers, dtype="string"),
        pd.DataFrame(pairs, columns=["document", "identifier"]),
    )


def test_context_detects_cross_chunk_conflicts_without_treating_same_pair_as_conflict() -> None:
    context = ClientValidationContext()
    observe_keys(context, ["001", "002", ""], [("00012345678", "001")])
    observe_keys(context, ["003"], [("00012345678", "001")])

    assert "00012345678" not in context.conflicting_documents

    observe_keys(context, ["001", "004", "004"], [("00012345678", "004")])
    context.finalize()

    assert context.duplicate_ids == {"001", "004"}
    assert context.conflicting_documents == {"00012345678"}


def test_context_state_is_independent_between_instances() -> None:
    first = ClientValidationContext()
    second = ClientValidationContext()
    observe_keys(first, ["001", "001"], [("00012345678", "001"), ("00012345678", "002")])
    first.finalize()

    assert first.duplicate_ids == {"001"}
    assert first.conflicting_documents == {"00012345678"}
    assert not second.duplicate_ids
    assert not second.conflicting_documents


def test_finalized_context_rejects_new_observations() -> None:
    context = ClientValidationContext()
    context.finalize()

    with pytest.raises(RuntimeError):
        observe_keys(context, ["001"], [])


def test_reader_rewinds_borrowed_stream_and_preserves_values() -> None:
    source = BytesIO(b"cliente_id;nome\n001;NA\n002;\n003;NULL\n")

    with CsvReader(source, chunk_size=2) as reader:
        assert reader.read_headers() == ["cliente_id", "nome"]
        first_pass = list(reader.iter_chunks())
        reader.rewind()
        second_pass = list(reader.iter_chunks())

    assert not source.closed
    assert [batch.index.tolist() for batch in first_pass] == [[0, 1], [2]]
    assert first_pass[0]["cliente_id"].tolist() == ["001", "002"]
    assert first_pass[0]["nome"].tolist() == ["NA", ""]
    assert first_pass[1]["nome"].tolist() == ["NULL"]
    for original, repeated in zip(first_pass, second_pass, strict=True):
        assert_frame_equal(original, repeated)


def test_reader_rejects_non_seekable_stream_before_reading() -> None:
    class NonSeekableStream(BytesIO):
        def seekable(self) -> bool:
            return False

        def read(self, *args, **kwargs):
            pytest.fail("The stream must be rejected before reading records.")

    source = NonSeekableStream(b"cliente_id;nome\n001;Ana\n")

    with pytest.raises(ValueError, match="seek"):
        with CsvReader(source):
            pass

    assert not source.closed
