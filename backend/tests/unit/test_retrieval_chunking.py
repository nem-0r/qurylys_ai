import pytest

from qurylys.retrieval.chunking import (
    Chunk,
    Corpus,
    chunk_norm_pages,
    chunk_plain_pages,
    detect_language,
    normalize_text,
    sliding_window,
)

PAGES = [
    (
        1,
        "СП РК 5.01-102-2013\n"
        "4.4.1 Глубина заложения фундаментов принимается с учетом назначения сооружения.\n"
        "- глубины заложения фундаментов примыкающих сооружений;\n"
        "12\n"
        "4.4.2 Глубина заложения должна быть не менее 0,5 м от планировочной отметки.",
    ),
    (2, "продолжение пункта на второй странице без номера.\n4.4.3 Другой пункт про основания."),
]


def test_clauses_split_on_numbering_and_keep_metadata() -> None:
    chunks = chunk_norm_pages(PAGES, doc_id="d1", title="T")
    assert [c.clause_id for c in chunks] == ["4.4.1", "4.4.2", "4.4.3"]
    assert chunks[0].page_no == 1 and chunks[2].page_no == 2
    # page number line and running header are dropped; continuation text stays with its clause
    assert "12" not in chunks[0].text.split()
    assert "СП РК 5.01" not in chunks[0].text
    assert "продолжение пункта" in chunks[1].text
    assert all(c.corpus is Corpus.NORMS and c.doc_id == "d1" and c.title == "T" for c in chunks)
    assert all(c.language == "ru" for c in chunks)


def test_long_clause_is_windowed_and_keeps_clause_id() -> None:
    long_text = "5.1 " + " ".join(["Бетонирование выполняют слоями."] * 200)
    chunks = chunk_norm_pages([(3, long_text)], doc_id="d", title="T", max_chars=300, overlap=50)
    assert len(chunks) > 3
    assert {c.clause_id for c in chunks} == {"5.1"}
    assert all(len(c.text) <= 300 for c in chunks)
    assert len({c.chunk_id for c in chunks}) == len(chunks)


def test_toc_lines_do_not_create_clauses() -> None:
    toc = "4.4 Глубина заложения фундаментов ........ 12\n4.5 Расчет оснований ........ 14"
    assert chunk_norm_pages([(1, toc)], doc_id="d", title="T") == []


def test_sliding_window_overlap_and_validation() -> None:
    text = " ".join(f"слово{i}" for i in range(100))
    parts = sliding_window(text, 100, 20)
    assert all(len(p) <= 100 for p in parts)
    assert parts[0].split()[-1] in parts[1]  # overlap repeats trailing words
    with pytest.raises(ValueError):
        sliding_window("x", 10, 10)


def test_language_detection_and_font_repair() -> None:
    assert detect_language("Глубина заложения фундаментов принимается с учетом нагрузок") == "ru"
    assert (
        detect_language("Іргетастардың салу тереңдігі келесі жайттар ескеріле қабылдануға тиісті")
        == "kk"
    )
    assert detect_language("12 + 3") == "und"
    assert normalize_text("кӛрсетілген ҥзікті") == "көрсетілген үзікті"


def test_plain_chunks_require_project_for_project_docs() -> None:
    with pytest.raises(ValueError):
        chunk_plain_pages(
            [(1, "Договор подряда " * 5)], corpus=Corpus.PROJECT_DOCS, doc_id="d", title="t"
        )
    out = chunk_plain_pages(
        [(1, "Договор подряда " * 5)],
        corpus=Corpus.PROJECT_DOCS,
        doc_id="d",
        title="t",
        project_id="p1",
    )
    assert out and out[0].project_id == "p1" and out[0].chunk_id.startswith("w:")


def test_norms_chunk_cannot_carry_project_id() -> None:
    with pytest.raises(ValueError):
        Chunk(corpus=Corpus.NORMS, doc_id="d", chunk_id="c", title="t", text="x", project_id="p")
