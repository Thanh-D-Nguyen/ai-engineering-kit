"""Basic pre-existing regression tests for py-textstats."""

from textstats import char_count, top_words, word_count, word_frequencies


def test_char_count_basic() -> None:
    assert char_count("ab c") == 4
    assert char_count("ab c", include_whitespace=False) == 3


def test_basic_lowercase_words() -> None:
    text = "one two two"
    assert word_count(text) == 3
    assert word_frequencies(text) == {"one": 1, "two": 2}
    assert top_words(text, limit=1) == [("two", 2)]
