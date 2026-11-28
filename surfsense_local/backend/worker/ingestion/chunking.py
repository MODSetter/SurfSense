from functools import lru_cache
from typing import Any, NamedTuple

from chonkie import RecursiveChunker, RecursiveLevel, RecursiveRules
from chonkie.chunker.base import split_text_by_delimiters

from modules.embedding.bundled import BGE, bundled_dir

# Under bge-small's 512-token limit, with room for the two it adds per input.
CHUNK_TOKENS = 480


class Passage(NamedTuple):
    """A stretch of the document, and where it was found in it."""

    text: str
    start_line: int
    end_line: int


def chunk(
    markdown: str, *, tokenizer: Any = None, chunk_size: int = CHUNK_TOKENS
) -> list[Passage]:
    """Split markdown into passages the embedder can take whole."""
    if not markdown.strip():
        return []

    chunker = _SourceTextChunker(
        tokenizer=tokenizer if tokenizer is not None else _default_tokenizer(),
        chunk_size=chunk_size,
        rules=_rules(),
        min_characters_per_chunk=24,
    )

    passages = (_passage(markdown, piece) for piece in chunker.chunk(markdown))
    return [passage for passage in passages if passage.text]


class _SourceTextChunker(RecursiveChunker):
    """Chonkie's recursive chunker, cutting only the document's own text."""

    def _split_text(self, text: str, recursive_level: RecursiveLevel) -> list[str]:
        if recursive_level.whitespace:
            # Chonkie 1.7 joins every run of pieces under `min_chars` into one,
            # so at 24 a line of ordinary words never split at a space at all.
            return split_text_by_delimiters(
                text, " ", include_delim="prev", min_chars=1
            )
        if recursive_level.delimiters is None:
            return self._cut(text)
        return super()._split_text(text, recursive_level)

    def _cut(self, text: str) -> list[str]:
        """The text in the longest leading runs that fit the budget.

        Not Chonkie's own token split: it decodes the tokens, and bge's
        tokenizer lowercases, strips accents and drops what it spells as
        [UNK], so a long Japanese paragraph was stored without its kanji.
        """
        pieces = []
        while text:
            size = self._longest_fitting(text)
            pieces.append(text[:size])
            text = text[size:]
        return pieces

    def _longest_fitting(self, text: str) -> int:
        """How many leading characters fit the budget, at least one."""
        # ponytail: counted doubling then halving, so a 200 KB base64 line took
        # 5.5-7.4 s against Chonkie's 1.3-1.6 s. Ceiling: fine beside embedding
        # its 245 passages; read the tokenizer's offsets if it ever is not.
        fits, over = 0, 1
        while over <= len(text) and self._fits(text[:over]):
            fits, over = over, over * 2
        over = min(over, len(text) + 1)
        while over - fits > 1:
            middle = (fits + over) // 2
            if self._fits(text[:middle]):
                fits = middle
            else:
                over = middle
        return max(fits, 1)

    def _fits(self, text: str) -> bool:
        return self.tokenizer.count_tokens(text) <= self.chunk_size


@lru_cache(maxsize=1)
def _rules() -> RecursiveRules:
    # Coarsest boundary first: heading, paragraph, line, sentence, word, then a
    # bare split so an over-budget line still terminates.
    return RecursiveRules(
        levels=[
            RecursiveLevel(delimiters=["\n#"], include_delim="next"),
            RecursiveLevel(delimiters=["\n\n"], include_delim="prev"),
            RecursiveLevel(delimiters=["\n"], include_delim="prev"),
            RecursiveLevel(delimiters=[". ", "! ", "? "], include_delim="prev"),
            RecursiveLevel(whitespace=True),
            RecursiveLevel(),
        ]
    )


@lru_cache(maxsize=1)
def _default_tokenizer() -> Any:
    # bge's tokenizer, pinned here rather than taken from the active embedder:
    # if the embedder decided the boundaries, changing it would re-cut every
    # document, move every chunk id, and break every citation.
    from tokenizers import Tokenizer

    return Tokenizer.from_file(str(bundled_dir() / BGE.tokenizer.path))


def _passage(markdown: str, piece: Any) -> Passage:
    """Trim the separators Chonkie carries, and place the text by line."""
    lead = len(piece.text) - len(piece.text.lstrip())
    trail = len(piece.text) - len(piece.text.rstrip())
    start = piece.start_index + lead
    end = piece.end_index - trail

    return Passage(
        piece.text.strip(),
        markdown.count("\n", 0, start) + 1,
        markdown.count("\n", 0, max(start, end - 1)) + 1,
    )
