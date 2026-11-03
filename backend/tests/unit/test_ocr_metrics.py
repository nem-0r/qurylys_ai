"""CER / WER / Levenshtein / Kazakh letter recall."""

from __future__ import annotations

import pytest

from qurylys.document_processing.ocr.metrics import (
    cer,
    letter_recall,
    levenshtein,
    wer,
)


@pytest.mark.parametrize(
    ("a", "b", "d"),
    [
        ("", "", 0),
        ("abc", "", 3),
        ("", "abc", 3),
        ("kitten", "sitting", 3),
        ("flaw", "lawn", 2),
        ("қазақ", "қазақ", 0),
        ("қазақ", "казак", 2),
    ],
)
def test_levenshtein(a: str, b: str, d: int) -> None:
    assert levenshtein(a, b) == d
    assert levenshtein(b, a) == d


def test_levenshtein_on_word_lists() -> None:
    assert levenshtein(["a", "b", "c"], ["a", "x", "c", "d"]) == 2


def test_cer_wer_basic() -> None:
    assert cer("abcd", "abcd") == 0.0
    assert cer("abcd", "abXd") == 0.25
    assert cer("abcd", "") == 1.0
    assert cer("", "") == 0.0
    assert cer("", "x") == 1.0
    assert wer("a b c d", "a b c d") == 0.0
    assert wer("a b c d", "a x c") == 0.5
    assert wer("", "z") == 1.0


def test_normalization_ignores_whitespace_and_nbsp() -> None:
    assert cer("3 480 500,50", "3 480 500,50") == 0.0
    assert cer("a\n\nb   c", "a b c") == 0.0
    assert cer("Құрылыс", "құрылыс") > 0  # case is significant


def test_letter_recall_counts_aligned_matches() -> None:
    ref = "қазақ әкім ғылым"
    hyp = "казақ әкім гылым"  # қ->к (1st letter), ғ->г
    r = letter_recall(ref, hyp)
    assert r["қ"] == (1, 2)
    assert r["ә"] == (1, 1)
    assert r["ғ"] == (0, 1)
    assert r["ү"] == (0, 0)


def test_letter_recall_handles_deleted_and_uppercase() -> None:
    r = letter_recall("Өнер", "нер")
    assert r["ө"] == (0, 1)
    r = letter_recall("Өнер", "Өнер")
    assert r["ө"] == (1, 1)
