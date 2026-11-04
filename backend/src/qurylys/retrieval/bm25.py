# ruff: noqa: RUF001, RUF002, SIM905  (Cyrillic/Kazakh letters are the product)
"""BM25 sparse encoding for RU/KK construction norms.

Qdrant v1.15 has no server-side BM25 text inference (that needs Cloud Inference or the
``fastembed`` package, not installed here). What it does have is *sparse vectors* with the
``Modifier.IDF`` option: the server multiplies each stored term weight by the collection-wide
IDF at query time. So we compute everything else on the client:

    doc weight(t)   = tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avgdl))      (stored)
    query weight(t) = 1 for every distinct query term                           (sent)
    score(q, d)     = sum_t idf(t) * query weight(t) * doc weight(t)            (dot product)

which is Okapi BM25 with the Lucene/Qdrant IDF ``ln(1 + (N - n + 0.5) / (n + 0.5))``.
Term ids are ``crc32(token)`` (32-bit, collisions negligible at this scale).

``avgdl`` is a fixed corpus constant given at encode time (``build_index.py`` computes it from
the norms; project documents use the default). It cannot be updated incrementally without
re-encoding, which is acceptable for a rebuildable index.

The tokenizer and stemmer are HEURISTIC: casefold, ё->е, repair of the PDF font artefacts,
clause numbers (``5.2.1``) kept as single tokens, and a longest-match suffix stripper over
combined Russian and Kazakh inflection lists (up to 2 passes, stem >= 3 letters). It has no
dictionary and will over/under-stem some words; it is language-agnostic on purpose so chunk
language detection errors cannot change the tokens.
"""

from __future__ import annotations

import math
import re
import zlib
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence

from qurylys.retrieval.chunking import normalize_text

K1 = 1.2
B = 0.75
DEFAULT_AVGDL = 60.0
MIN_STEM = 3
STEM_PASSES = 2  # pre-declared primary setting; 1 is reported as a variant in README

# clause numbers / numeric ranges ("5.2.1", "5.01-101-2013", "0,3", "50-70") stay whole;
# words are runs of letters (Latin, Cyrillic incl. Kazakh) so "(50-70)мм" splits cleanly.
_TOKEN = re.compile(r"\d+(?:[.,\-/]\d+)*|[^\W\d_]+", re.UNICODE)

STOPWORDS = frozenset(
    """и в во на не что как к по с со о об от до из за для при или а но же ли бы то
    этот эта это эти его ее их он она они быть есть был была были может могут должен должны
    также если когда который которая которые где так же ни
    және мен пен бен да де та те үшін бойынша деп бір осы ол бұл не қандай қалай
    болып болу керек тиіс""".split()
)

# Longest-match-first. Russian then Kazakh inflection; heuristic, not a morphological analyser.
_SUFFIXES: tuple[str, ...] = tuple(
    sorted(
        set(
            """
            ениями ениях ения ением ению ение ений
            ами ями ого его ому ему ыми ими ией ией ием ией
            ают яют ует уют ется ются ится ятся ать ять ить еть уть ыть ться
            ной ная ное ные ных ным ном ную ный
            ский ская ское ские ских
            ий ый ой ая яя ое ее ые ие ых их ую юю ом ем ам ям ах ях ов ев ей ой
            ет ит ут ют ся сь ть ла ли ло
            ы и а я о е у ю ь
            лардың лердің дардың дердің тардың тердің
            ларды лерді дарды дерді тарды терді
            ларда лерде дарда дерде тарда терде
            лардан лерден дардан дерден тардан терден
            ларға лерге дарға дерге тарға терге
            ның нің дың дің тың тің
            дағы дегі тағы тегі
            ның нің ымен імен мен бен пен
            лар лер дар дер тар тер
            дан ден тан тен нан нен
            ғы гі қы кі ға ге қа ке на не
            да де та те
            ын ін ды ді ты ті сы сі ың ің
            ғақ ған ген қан кен
            лық лік дық дік тық тік
            ы і
            """.split()
        ),
        key=lambda s: (-len(s), s),
    )
)


def stem(word: str) -> str:
    """Heuristic suffix stripping (<=STEM_PASSES passes, never below MIN_STEM letters)."""
    for _ in range(STEM_PASSES):
        for suf in _SUFFIXES:
            if word.endswith(suf) and len(word) - len(suf) >= MIN_STEM:
                word = word[: -len(suf)]
                break
        else:
            break
    return word


def tokenize(text: str, *, use_stem: bool = True, drop_stopwords: bool = True) -> list[str]:
    """casefold, ё->е, font-artefact repair; numbers/clause ids preserved; optional stemming."""
    text = normalize_text(text).casefold().replace("ё", "е")
    out: list[str] = []
    for m in _TOKEN.finditer(text):
        tok = m.group(0)
        if tok[0].isdigit():
            out.append(tok.replace(",", "."))
            continue
        if drop_stopwords and tok in STOPWORDS:
            continue
        out.append(stem(tok) if use_stem else tok)
    return out


def term_id(token: str) -> int:
    return zlib.crc32(token.encode("utf-8"))


def idf(n_docs: int, doc_freq: int) -> float:
    """Lucene/Qdrant BM25 IDF."""
    return math.log(1.0 + (n_docs - doc_freq + 0.5) / (doc_freq + 0.5))


def encode_document(
    text: str, *, avgdl: float = DEFAULT_AVGDL, k1: float = K1, b: float = B
) -> tuple[list[int], list[float]]:
    """Sparse (indices, values) with the BM25 tf-saturation/length-normalisation baked in."""
    toks = tokenize(text)
    if not toks:
        return [], []
    dl = len(toks)
    weights: dict[int, float] = {}
    for tok, tf in Counter(toks).items():
        weights[term_id(tok)] = tf * (k1 + 1.0) / (tf + k1 * (1.0 - b + b * dl / avgdl))
    idx = sorted(weights)
    return idx, [weights[i] for i in idx]


def encode_query(text: str) -> tuple[list[int], list[float]]:
    """Distinct query terms, weight 1 (repeated query words do not count twice)."""
    ids = sorted({term_id(t) for t in tokenize(text)})
    return ids, [1.0] * len(ids)


def avg_doc_length(texts: Iterable[str]) -> float:
    lengths = [len(tokenize(t)) for t in texts]
    return sum(lengths) / len(lengths) if lengths else DEFAULT_AVGDL


def sparse_dot(
    query: tuple[Sequence[int], Sequence[float]],
    doc: tuple[Sequence[int], Sequence[float]],
    idf_by_term: Mapping[int, float],
) -> float:
    """What Qdrant computes with Modifier.IDF; used by tests/offline checks."""
    d = dict(zip(doc[0], doc[1], strict=True))
    return sum(idf_by_term.get(i, 0.0) * w * d.get(i, 0.0) for i, w in zip(*query, strict=True))
