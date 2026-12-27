"""A text's exact token count, asked of the API once per distinct text.

A chat prices every history turn before each reply. The turns do not change,
so each is counted once over a thread's life and an ordinary turn costs two
calls: the new question and the previous answer.
"""

import hashlib
from collections import OrderedDict

# Per process. A count is an int, so this is small whatever the texts were.
MAX_ENTRIES = 2_048


class TokenCounts:
    """Counts already asked for, by model and the text's hash, oldest out first."""

    def __init__(self, max_entries: int = MAX_ENTRIES) -> None:
        self._counts: OrderedDict[tuple[str, str], int] = OrderedDict()
        self._max_entries = max_entries

    def get(self, model: str, text: str) -> int | None:
        return self._counts.get(_key(model, text))

    def put(self, model: str, text: str, count: int) -> None:
        self._counts[_key(model, text)] = count
        while len(self._counts) > self._max_entries:
            self._counts.popitem(last=False)


def _key(model: str, text: str) -> tuple[str, str]:
    # The model is part of the key: tokenizers differ between Claude lines.
    return model, hashlib.sha256(text.encode()).hexdigest()


# Shared by every provider instance: one is built per call, the counts outlive it.
COUNTS = TokenCounts()
