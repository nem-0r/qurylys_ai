import math
from types import SimpleNamespace

import pytest
from qdrant_client import models

from qurylys.retrieval import bm25
from qurylys.retrieval.chunking import Corpus
from qurylys.retrieval.hybrid import RRF_K, rrf_fuse
from qurylys.retrieval.store import QdrantIndex, build_filter


def test_tokenizer_casefold_yo_and_stopwords() -> None:
    assert bm25.tokenize("Ёлка И ЁЛКИ", use_stem=False) == ["елка", "елки"]
    assert bm25.tokenize("для при и") == []  # stopwords only


def test_tokenizer_keeps_clause_numbers_and_ranges() -> None:
    toks = bm25.tokenize("см. п. 5.2.1 и СП 5.01-101-2013, (50-70) мм, 0,3 %", use_stem=False)
    assert "5.2.1" in toks and "5.01-101-2013" in toks
    assert "50-70" in toks and "0.3" in toks


def test_tokenizer_keeps_kazakh_letters_and_repairs_font_artefacts() -> None:
    assert bm25.tokenize("Қадалардың көтергіштігі", use_stem=False) == [
        "қадалардың",
        "көтергіштігі",
    ]
    # broken font mapping seen in the extracted norms: ӛ/ҥ/ҧ stand for ө/ү/ұ
    assert bm25.tokenize("бӛлім", use_stem=False) == ["бөлім"]


def test_stemmer_is_heuristic_but_conflates_inflections() -> None:
    assert bm25.stem("бетонной") == bm25.stem("бетонный") == "бетон"
    # KNOWN heuristic weakness (documented in README): the 2nd pass over-stems some words,
    # e.g. "фундаменты" -> "фунда" while "фундаментов" -> "фундамент". Pinned so a change is
    # a conscious decision.
    assert bm25.stem("фундаментов") == "фундамент"
    assert bm25.stem("қадалардың") == bm25.stem("қадалар")  # KK genitive + plural
    assert len(bm25.stem("она")) >= 2  # never strips below the minimum stem


def test_bm25_scoring_matches_hand_computation() -> None:
    # Use 3-letter tokens so the stemmer (MIN_STEM=3) leaves them alone.
    docs = ["aaa aaa bbb", "aaa ccc", "bbb bbb bbb ccc"]
    avgdl = 3.0  # (3 + 2 + 4)/3
    assert bm25.avg_doc_length(docs) == pytest.approx(3.0)
    enc = [bm25.encode_document(d, avgdl=avgdl) for d in docs]
    n = len(docs)
    df = {"aaa": 2, "bbb": 2, "ccc": 2}
    idf_map = {bm25.term_id(t): bm25.idf(n, f) for t, f in df.items()}
    assert bm25.idf(3, 2) == pytest.approx(math.log(1 + 1.5 / 2.5))

    # doc 0, term aaa: tf=2, dl=3, avgdl=3 -> 2*2.2 / (2 + 1.2*(0.25 + 0.75*1)) = 4.4/3.2
    w_aaa0 = dict(zip(*enc[0], strict=True))[bm25.term_id("aaa")]
    assert w_aaa0 == pytest.approx(4.4 / 3.2)
    # doc 2, term bbb: tf=3, dl=4 -> 3*2.2 / (3 + 1.2*(0.25 + 0.75*4/3)) = 6.6/4.5
    w_bbb2 = dict(zip(*enc[2], strict=True))[bm25.term_id("bbb")]
    assert w_bbb2 == pytest.approx(6.6 / 4.5)

    q = bm25.encode_query("aaa aaa")  # repeated query term counts once
    assert q[1] == [1.0]
    scores = [bm25.sparse_dot(q, e, idf_map) for e in enc]
    i = bm25.idf(3, 2)
    assert scores == pytest.approx(
        [i * 4.4 / 3.2, i * 2.2 / (1 + 1.2 * (0.25 + 0.75 * 2 / 3)), 0.0]
    )
    assert scores[0] > scores[1] > scores[2] == 0.0


def test_empty_text_encodes_to_empty_sparse_vector() -> None:
    assert bm25.encode_document("и в на") == ([], [])


def test_rrf_fusion_order_and_values() -> None:
    dense = ["A", "B", "C"]
    sparse = ["B", "D", "A"]
    fused = rrf_fuse([dense, sparse])
    k = RRF_K
    assert RRF_K == 60
    expected = {
        "A": 1 / (k + 1) + 1 / (k + 3),
        "B": 1 / (k + 2) + 1 / (k + 1),
        "C": 1 / (k + 3),
        "D": 1 / (k + 2),
    }
    assert [x for x, _ in fused] == ["B", "A", "D", "C"]
    for item, score in fused:
        assert score == pytest.approx(expected[item])


def test_rrf_weights_and_tie_break() -> None:
    # symmetric rankings tie: tie broken by best rank then first-seen -> dense first
    assert [x for x, _ in rrf_fuse([["A", "B"], ["B", "A"]])] == ["A", "B"]
    # weighting sparse x3 flips the winner; weights off by default
    assert [x for x, _ in rrf_fuse([["A", "B"], ["B", "A"]], weights=[1.0, 3.0])] == ["B", "A"]
    with pytest.raises(ValueError):
        rrf_fuse([["A"]], weights=[1.0, 2.0])


class _FakeClient:
    """Records every query_points call so filter enforcement can be asserted per sub-query."""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def query_points(self, name: str, **kw: object) -> SimpleNamespace:
        self.calls.append({"name": name, **kw})
        return SimpleNamespace(points=[])


def test_hybrid_applies_project_filter_to_both_subqueries() -> None:
    fake = _FakeClient()
    idx = QdrantIndex(fake)  # type: ignore[arg-type]
    idx.search(
        Corpus.PROJECT_DOCS, [0.1, 0.2], project_id="pA", query_text="договор", mode="hybrid"
    )
    assert {c["using"] for c in fake.calls} == {"dense", "bm25"}
    for c in fake.calls:
        flt = c["query_filter"]
        assert isinstance(flt, models.Filter) and flt.must is not None
        first = flt.must[0]
        assert isinstance(first, models.FieldCondition) and first.key == "project_id"
        assert first.match == models.MatchValue(value="pA")


@pytest.mark.parametrize("mode", ["dense", "sparse", "hybrid"])
def test_project_docs_without_project_id_is_refused_in_every_mode(mode: str) -> None:
    fake = _FakeClient()
    idx = QdrantIndex(fake)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="project_id is mandatory"):
        idx.search(Corpus.PROJECT_DOCS, [0.1], query_text="x", mode=mode)  # type: ignore[arg-type]
    assert fake.calls == []  # refused before reaching the store


def test_sparse_and_hybrid_need_query_text() -> None:
    idx = QdrantIndex(_FakeClient())  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="query_text"):
        idx.search(Corpus.NORMS, [0.1], mode="hybrid")


def test_norms_filter_unchanged() -> None:
    assert build_filter(Corpus.NORMS) is None
