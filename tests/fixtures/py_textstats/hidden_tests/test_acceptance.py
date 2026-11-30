"""Hidden acceptance tests for py-textstats normalization, tie-breaking, and edge cases."""

from textstats import char_count, top_words, word_count, word_frequencies


def test_case_and_punctuation_normalization() -> None:
    text = "Hello, world! Hello... WORLD?"
    assert word_frequencies(text) == {"hello": 2, "world": 2}
    assert word_count(text) == 4


def test_preserves_internal_apostrophes_and_hyphens_drops_standalone_punct() -> None:
    text = "Don't stop self-check -- really ! ? ..."
    assert word_frequencies(text) == {"don't": 1, "stop": 1, "self-check": 1, "really": 1}
    assert word_count(text) == 4


def test_top_words_deterministic_tie_breaking_and_limits() -> None:
    text = "beta alpha Beta alpha gamma"
    assert top_words(text, limit=3) == [("alpha", 2), ("beta", 2), ("gamma", 1)]
    assert top_words(text, limit=0) == []
    assert top_words(text, limit=-3) == []


def test_empty_and_whitespace_inputs_and_char_count_preserved() -> None:
    assert word_frequencies("   \n\t ") == {}
    assert word_count("   \n\t ") == 0
    assert top_words("   \n\t ") == []
    assert char_count("a b") == 3
    assert char_count("a b", include_whitespace=False) == 2
