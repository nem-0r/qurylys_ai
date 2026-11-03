import pytest
from qdrant_client import models

from qurylys.retrieval.chunking import Corpus
from qurylys.retrieval.embedder import HashingEmbedder
from qurylys.retrieval.eval import dedupe_ranking, score_query
from qurylys.retrieval.store import build_filter, collection_name, point_id


def test_point_id_is_deterministic_and_version_sensitive() -> None:
    a = point_id("doc", "4.4.1:00001", "v1")
    assert a == point_id("doc", "4.4.1:00001", "v1")
    assert a != point_id("doc", "4.4.1:00001", "v2")
    assert a != point_id("doc2", "4.4.1:00001", "v1")
    assert a != point_id("doc", "4.4.1:00002", "v1")


def test_project_docs_filter_requires_project_id() -> None:
    with pytest.raises(ValueError, match="project_id is mandatory"):
        build_filter(Corpus.PROJECT_DOCS)
    with pytest.raises(ValueError):
        build_filter(Corpus.PROJECT_DOCS, project_id="", doc_ids=["d"])


def test_project_filter_is_always_present_even_with_other_conditions() -> None:
    flt = build_filter(Corpus.PROJECT_DOCS, project_id="p1", doc_ids=["d1"], languages=["ru"])
    assert flt is not None and flt.must is not None
    keys = {c.key for c in flt.must if isinstance(c, models.FieldCondition)}
    assert keys == {"project_id", "doc_id", "language"}
    pid = next(
        c for c in flt.must if isinstance(c, models.FieldCondition) and c.key == "project_id"
    )
    assert pid.match == models.MatchValue(value="p1")


def test_norms_filter_is_global_and_rejects_project_id() -> None:
    assert build_filter(Corpus.NORMS) is None
    with pytest.raises(ValueError):
        build_filter(Corpus.NORMS, project_id="p1")


def test_collection_per_corpus() -> None:
    assert collection_name(Corpus.NORMS) == "norms"
    assert collection_name(Corpus.PROJECT_DOCS, "t_") == "t_project_docs"


def test_hashing_embedder_is_normalised_and_deterministic() -> None:
    e = HashingEmbedder(32)
    v = e.embed_query("глубина заложения")
    assert v == e.embed_documents(["глубина заложения"])[0]
    assert abs(sum(x * x for x in v) - 1.0) < 1e-9
    sim_close = sum(
        a * b for a, b in zip(v, e.embed_query("глубина заложения фундамента"), strict=True)
    )
    sim_far = sum(a * b for a, b in zip(v, e.embed_query("налоги и сборы"), strict=True))
    assert sim_close > sim_far


def test_eval_metrics() -> None:
    ranking = dedupe_ranking([("d", "1"), ("d", "1"), ("d", None), ("d", "2"), ("d", "3")])
    assert ranking == [("d", "1"), ("d", "2"), ("d", "3")]
    m = score_query(ranking, {("d", "2"), ("d", "9")})
    assert m["hit@1"] == 0.0 and m["hit@3"] == 1.0
    assert m["recall@3"] == 0.5 and m["mrr@5"] == 0.5
