import pytest
from tokenizers import Tokenizer, decoders, models, normalizers, pre_tokenizers

from worker.ingestion.chunking import chunk

pytestmark = pytest.mark.unit

# A character tokenizer keeps the unit tests off the bundled model: one token
# per character, so the budget below reads as a character count.
BUDGET = 80


def chunked(markdown: str, chunk_size: int = BUDGET):
    """Chunk with the character tokenizer, so the tests carry no model."""
    return chunk(markdown, tokenizer="character", chunk_size=chunk_size)


def test_a_short_document_is_one_chunk() -> None:
    """Splitting a page into pieces would only scatter its meaning."""
    chunks = chunked("# Title\n\nOne short paragraph.\n")

    assert len(chunks) == 1
    assert chunks[0].text == "# Title\n\nOne short paragraph."


def test_no_chunk_exceeds_the_budget() -> None:
    """Past the model's window the tail of a chunk is embedded as nothing."""
    chunks = chunked("\n\n".join(f"Paragraph {n}." for n in range(200)))

    assert len(chunks) > 1
    assert all(len(piece.text) <= BUDGET for piece in chunks)


def test_a_long_single_line_is_still_split() -> None:
    """A minified file is one line, and it cannot stay one oversized chunk."""
    chunks = chunked("word " * 300)

    assert len(chunks) > 1
    assert all(len(piece.text) <= BUDGET for piece in chunks)


def test_a_long_line_splits_between_words() -> None:
    """A word cut in two is found by neither half."""
    words = ["alpha", "beta", "gamma"]
    chunks = chunked(" ".join(words * 100))

    assert len(chunks) > 1
    assert all(set(piece.text.split()) <= set(words) for piece in chunks)


def test_an_unbroken_run_keeps_its_own_characters() -> None:
    """Japanese has no spaces, so a long paragraph is cut by tokens alone, and
    what is stored is what search and citations show."""
    paragraph = "須走村が浅間大社を訴えた争論が元禄の争論である。" * 20

    chunks = chunk(paragraph, tokenizer=_uncased_tokenizer(), chunk_size=BUDGET)

    assert len(chunks) > 1
    assert "".join(piece.text for piece in chunks) == paragraph
    assert all(piece.start_line == piece.end_line == 1 for piece in chunks)


def _uncased_tokenizer() -> Tokenizer:
    """Lossy as bge's is: one token per kanji, lowercased, [UNK] for what it lacks."""
    tokenizer = Tokenizer(models.WordPiece({"[UNK]": 0, "村": 1}, unk_token="[UNK]"))
    tokenizer.normalizer = normalizers.BertNormalizer(lowercase=True)
    tokenizer.pre_tokenizer = pre_tokenizers.BertPreTokenizer()
    tokenizer.decoder = decoders.WordPiece()
    return tokenizer


def test_a_heading_leads_the_section_it_names() -> None:
    """A heading stranded at the end of a chunk names a section it does not hold."""
    sections = "\n\n".join(f"## Section {n}\n\n" + "body " * 40 for n in range(10))

    for piece in chunked(sections, chunk_size=300):
        assert not piece.text.splitlines()[-1].lstrip().startswith("#")


def test_line_numbers_point_at_the_source() -> None:
    """The span marks the lines holding the chunk's first and last characters."""
    markdown = "\n\n".join(f"Paragraph {n} of the document." for n in range(200))

    for piece in chunked(markdown):
        offset = markdown.index(piece.text)
        assert piece.start_line == markdown.count("\n", 0, offset) + 1
        assert (
            piece.end_line == markdown.count("\n", 0, offset + len(piece.text) - 1) + 1
        )


def test_an_empty_document_has_no_chunks() -> None:
    """A note someone created and has not written yet is not a failure."""
    assert chunked("   \n\n  \n") == []
