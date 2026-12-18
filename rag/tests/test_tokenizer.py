"""Tests for the tokenizer shared by lexical search and the hashing embedder."""

from rag.retrieval.tokenizer import tokenize


def test_tokenize_lower_cases_and_drops_punctuation() -> None:
    assert tokenize("Low Suction Pressure, HIGH Vibration!") == [
        "low",
        "suction",
        "pressure",
        "high",
        "vibration",
    ]


def test_tokenize_keeps_asset_tags_and_document_numbers_intact() -> None:
    assert tokenize("Change over BFP-101 under SOP-BFP-001") == [
        "change",
        "over",
        "bfp-101",
        "under",
        "sop-bfp-001",
    ]


def test_tokenize_splits_hyphenated_words_without_digits() -> None:
    assert tokenize("high-severity anti-surge valve") == [
        "high",
        "severity",
        "anti",
        "surge",
        "valve",
    ]


def test_tokenize_keeps_decimal_numbers_intact() -> None:
    assert tokenize("limit 0.5 bar, trip at 7.1 mm/s.") == [
        "limit",
        "0.5",
        "bar",
        "trip",
        "7.1",
        "mm",
        "s",
    ]


def test_tokenize_drops_stopwords() -> None:
    assert tokenize("What is the level in the deaerator?") == ["level", "deaerator"]


def test_tokenize_of_empty_text_is_empty() -> None:
    assert tokenize("  \n ") == []
