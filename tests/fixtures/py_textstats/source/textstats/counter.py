"""Word and character counting helpers."""

from __future__ import annotations


def char_count(text: str, include_whitespace: bool = True) -> int:
    """Count characters in ``text``."""
    if include_whitespace:
        return len(text)
    return sum(1 for ch in text if not ch.isspace())


def word_frequencies(text: str) -> dict[str, int]:
    """Return word frequency counts (contains intentional normalization bugs at base commit)."""
    counts: dict[str, int] = {}
    for token in text.split():
        counts[token] = counts.get(token, 0) + 1
    return counts


def word_count(text: str) -> int:
    """Return total number of words in ``text``."""
    return len(text.split())


def top_words(text: str, limit: int = 5) -> list[tuple[str, int]]:
    """Return top ``limit`` words sorted by frequency descending."""
    freqs = word_frequencies(text)
    ranked = sorted(freqs.items(), key=lambda item: -item[1])
    return ranked[:limit]
