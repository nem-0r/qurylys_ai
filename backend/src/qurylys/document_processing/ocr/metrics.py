"""Text-recognition metrics in pure Python (no dependencies)."""

# ruff: noqa: RUF003

from __future__ import annotations

import unicodedata
from collections.abc import Sequence

KAZAKH_LETTERS = "әғқңөұүһі"  # lowercase specific letters (Ә Ғ Қ Ң Ө Ұ Ү Һ І case-folded)


def levenshtein[T](a: Sequence[T], b: Sequence[T]) -> int:
    """Edit distance (insert/delete/substitute, unit costs); O(n*m) time, O(min(n, m)) memory."""
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def normalize_for_scoring(text: str) -> str:
    """NFC, NBSP/soft hyphen unified, whitespace collapsed. Case is preserved."""
    text = unicodedata.normalize("NFC", text).replace("\u00a0", " ").replace("\u00ad", "-")
    return " ".join(text.split())


def cer(reference: str, hypothesis: str) -> float:
    ref, hyp = normalize_for_scoring(reference), normalize_for_scoring(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    return levenshtein(ref, hyp) / len(ref)


def wer(reference: str, hypothesis: str) -> float:
    ref, hyp = normalize_for_scoring(reference).split(), normalize_for_scoring(hypothesis).split()
    if not ref:
        return 0.0 if not hyp else 1.0
    return levenshtein(ref, hyp) / len(ref)


def _align_ops(a: str, b: str) -> list[tuple[int | None, int | None]]:
    """Optimal alignment as (i, j) pairs; None marks an insertion/deletion."""
    n, m = len(a), len(b)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(
                d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] != b[j - 1])
            )
    i, j = n, m
    ops: list[tuple[int | None, int | None]] = []
    while i > 0 or j > 0:
        if i > 0 and j > 0 and d[i][j] == d[i - 1][j - 1] + (a[i - 1] != b[j - 1]):
            ops.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i > 0 and d[i][j] == d[i - 1][j] + 1:
            ops.append((i - 1, None))
            i -= 1
        else:
            ops.append((None, j - 1))
            j -= 1
    ops.reverse()
    return ops


def letter_recall(
    reference: str, hypothesis: str, letters: str = KAZAKH_LETTERS
) -> dict[str, tuple[int, int]]:
    """Per-letter (correct, total) over reference occurrences, using the Levenshtein
    alignment: an occurrence is correct when it is aligned to the identical character.
    Case-insensitive (reference letter lowered)."""
    ref, hyp = normalize_for_scoring(reference), normalize_for_scoring(hypothesis)
    stats = {ch: [0, 0] for ch in letters}
    for i, j in _align_ops(ref, hyp):
        if i is None:
            continue
        ch = ref[i].lower()
        if ch in stats:
            stats[ch][1] += 1
            if j is not None and hyp[j] == ref[i]:
                stats[ch][0] += 1
    return {k: (v[0], v[1]) for k, v in stats.items()}
