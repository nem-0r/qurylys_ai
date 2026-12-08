"""Computed dataset invariants (RD 5.1, D1 QA list). Pure tests on SYNTHETIC texts only."""

import json
from collections import Counter
from pathlib import Path

from qurylys.research.invariants import (
    VARIANT_LANGUAGES,
    VARIANT_OF,
    GlossaryPair,
    GlossaryTermView,
    SourceDoc,
    form_matches,
    glossary_term_issues,
    join_thousands,
    numeric_sequence,
    numeric_token_issues,
    numeric_tokens,
    source_document_issues,
    strict_substitution_issues,
    substitution_issues,
    unit_powers,
)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "research" / "synthetic_pilot_v1"


# --- (b) numeric tokens -----------------------------------------------------------------------


def test_numeric_tokens_normalise_decimal_separator_and_skip_unit_powers() -> None:
    assert numeric_tokens("12,5 м3 и 12.5 м2; 100 м2") == Counter({"12.5": 2, "100": 1})
    assert numeric_tokens("1 160 000,00") == Counter({"1160000.00": 1})  # thousands joined
    assert numeric_tokens("от 15.03.2026, п. 2") == Counter({"15.03.2026": 1, "2": 1})
    assert numeric_tokens("м³ ²") == Counter()  # superscripts are not ASCII digits
    assert numeric_tokens("SYN-001") == Counter({"001": 1})


def test_numeric_multiset_is_order_free_but_value_exact() -> None:
    a = "Срок 90 дней, сумма 5000"
    b = "сумма 5000; срок 90 күн"
    assert numeric_token_issues({"RU_STANDARD": a, "KZ_STANDARD": b}) == []
    changed = numeric_token_issues({"RU_STANDARD": a, "KZ_STANDARD": "сумма 5001; срок 90"})
    assert len(changed) == 1 and "missing ['5000']" in changed[0] and "extra ['5001']" in changed[0]
    dropped = numeric_token_issues({"RU_STANDARD": a, "RU_VARIANT": "Срок 90 дней"})
    assert dropped and "missing ['5000']" in dropped[0]
    doubled = numeric_token_issues({"RU_STANDARD": a, "MIXED_STANDARD": a + " 90"})
    assert doubled and "extra ['90']" in doubled[0]
    # unit substitution м3 -> куб. м keeps the numeric multiset
    assert numeric_token_issues({"RU_STANDARD": "12,5 м3", "RU_VARIANT": "12,5 куб. м"}) == []
    assert numeric_token_issues({"KZ_STANDARD": "1"}) == []  # no reference: not applicable


GRADE_LINE = "\u04212 бетон \u041225, класс \u04103"  # Cyrillic Es/Ve/A: not unit stems


def test_unit_power_only_after_known_unit_stems() -> None:
    # letters that are not unit stems keep their digits as numbers
    assert numeric_sequence(GRADE_LINE) == ["2", "25", "3"]
    assert unit_powers(GRADE_LINE) == []
    # known stems (Cyrillic/Latin, optional dot, glued to the number or not)
    assert numeric_sequence("100м2, 5 km3, 7 см.2, 9 mm3") == ["100", "5", "7", "9"]
    assert unit_powers("100м2, 5 km3, 7 см.2, 9 mm3") == ["^2", "^3", "^2", "^3"]
    # a stem at the end of a longer word is not a unit ("асм2" -> number 2)
    assert numeric_sequence("асм2") == ["2"] and unit_powers("асм2") == []
    # word forms and superscripts map to the same powers; "кв.м2" counts once
    assert unit_powers("12 м³; 3 кв. м; шаршы метр; текше м; кв.м2") == [
        "^3",
        "^2",
        "^2",
        "^3",
        "^2",
    ]


def test_unit_power_change_is_caught_but_glossary_unit_substitution_passes() -> None:
    issues = numeric_token_issues({"RU_STANDARD": "12,5 м3", "RU_VARIANT": "12,5 м2"})
    assert len(issues) == 1 and "unit powers differ" in issues[0]
    assert "missing ['^3']" in issues[0] and "extra ['^2']" in issues[0]
    assert numeric_token_issues({"RU_STANDARD": "12,5 м3", "KZ_STANDARD": "12,5 текше метр"}) == []
    assert numeric_token_issues({"RU_STANDARD": "12,5 м3", "RU_VARIANT": "12,5 куб.м"}) == []


def test_thousands_separators_are_normalised() -> None:
    for sep in (" ", "\u00a0", "\u2009", "\u202f"):
        text = f"1{sep}250{sep}000,00"
        assert join_thousands(text) == "1250000,00"
        assert numeric_tokens(text) == numeric_tokens("1250000,00") == Counter({"1250000.00": 1})
    assert (
        numeric_token_issues(
            {"RU_STANDARD": "Итого 1 250 000,00 тг", "KZ_STANDARD": "Барлығы 1250000,00 тг"}
        )
        == []
    )
    # groups after the first must be exactly three digits; the first 1-3 digits
    assert numeric_sequence("5 1234") == ["5", "1234"]
    assert numeric_sequence("2025 100") == ["2025", "100"]
    assert numeric_sequence("12 345 6") == ["12345", "6"]


def test_dates_are_single_tokens_with_separators_and_leading_zeros() -> None:
    assert numeric_sequence("от 01.02.2025") == ["01.02.2025"]
    assert numeric_sequence("01,02,2025") == ["01.02.2025"]  # , -> .
    assert numeric_sequence("1.02.2025") == ["1.02.2025"]  # leading zero is significant
    assert numeric_sequence("2025-02-01") == ["2025", "02", "01"]  # reformatting = violation
    issues = numeric_token_issues({"RU_STANDARD": "от 01.02.2025", "KZ_STANDARD": "2025-02-01"})
    assert issues and "missing ['01.02.2025']" in issues[0]


def test_same_language_variant_must_keep_value_order() -> None:
    std = "Объём 10 м3, цена 250, сумма 2500"
    swapped = "Объём 250 м3, цена 10, сумма 2500"
    issues = numeric_token_issues({"RU_STANDARD": std, "RU_VARIANT": swapped})
    assert len(issues) == 1 and "reordered relative to RU_STANDARD" in issues[0]
    assert "'10' vs '250'" in issues[0]
    # same swap across languages is only a multiset check (word order may differ): passes
    assert numeric_token_issues({"RU_STANDARD": std, "KZ_STANDARD": swapped}) == []
    # ... but within KZ the variant must keep the KZ standard's order
    issues = numeric_token_issues({"RU_STANDARD": std, "KZ_STANDARD": swapped, "KZ_VARIANT": std})
    assert issues == [
        "KZ_VARIANT: numeric tokens are reordered relative to KZ_STANDARD: "
        "first difference at position 0: '250' vs '10'"
    ]
    # unit powers keep their order too
    issues = numeric_token_issues({"RU_STANDARD": "1 м2 и 2 м3", "RU_VARIANT": "1 м3 и 2 м2"})
    assert issues and "unit powers are reordered" in issues[0]


def test_committed_synthetic_fixture_satisfies_numeric_invariant() -> None:
    manifest = json.loads((FIXTURE / "manifest.json").read_text("utf-8"))
    for sample in manifest["samples"]:
        texts = {
            cond: (FIXTURE / v["file"]).read_text("utf-8") if "file" in v else v["text"]
            for cond, v in sample["variants"].items()
        }
        assert numeric_token_issues(texts) == [], sample["source_doc_ref"]


# --- (d) substitution spans -------------------------------------------------------------------

STD = "[SYNTHETIC] Подрядчик: ТОО «Бета». Цена договора: 5000 тенге."
VAR = "[SYNTHETIC] Исполнитель работ: ТОО «Бета». Стоимость работ по договору: 5000 тенге."


def _log(*, with_standard: bool = True) -> list[dict[str, object]]:
    out = []
    for std_term, var_term in (
        ("Подрядчик", "Исполнитель работ"),
        ("Цена договора", "Стоимость работ по договору"),
    ):
        start = VAR.index(var_term)
        entry: dict[str, object] = {
            "variant_start": start,
            "variant_end": start + len(var_term),
            "surface": var_term,
        }
        if with_standard:
            entry["standard_surface"] = std_term
        out.append(entry)
    return out


def test_variant_differs_only_inside_logged_spans() -> None:
    assert substitution_issues(STD, VAR, _log()) == []
    assert substitution_issues(STD, VAR, _log(with_standard=False)) == []
    assert substitution_issues(STD, VAR, None) == []  # no log: check does not apply
    assert substitution_issues(STD, STD, []) == []


def test_change_outside_spans_is_detected() -> None:
    tampered = VAR.replace("5000", "5001")
    log = _log()
    assert substitution_issues(STD, tampered, log)
    assert substitution_issues(STD, tampered, _log(with_standard=False))
    # an unlogged extra substitution
    extra = VAR.replace("тенге", "теңге")
    assert substitution_issues(STD, extra, _log(with_standard=False))
    # a variant that differs with an empty log
    assert substitution_issues(STD, VAR, [])
    # only the first span logged: the second substitution is outside the log
    assert substitution_issues(STD, VAR, _log(with_standard=False)[:1])


def test_malformed_substitution_log_is_reported() -> None:
    assert "malformed" in substitution_issues(STD, VAR, [{"surface": "x"}])[0]
    assert "malformed" in substitution_issues(STD, VAR, ["not an object"])[0]
    assert (
        "malformed"
        in substitution_issues(STD, VAR, [{"variant_start": 0, "variant_end": 10_000}])[0]
    )
    wrong_surface = [{"variant_start": 0, "variant_end": 5, "surface": "Подря"}]  # is "[SYNT"
    assert "surface" in substitution_issues(STD, VAR, wrong_surface)[0]
    overlap = [{"start": 0, "end": 10}, {"start": 5, "end": 12}]
    assert "overlap" in substitution_issues(STD, VAR, overlap)[0]


def test_variant_pairs_are_the_three_languages() -> None:
    assert VARIANT_OF == {
        "RU_VARIANT": "RU_STANDARD",
        "KZ_VARIANT": "KZ_STANDARD",
        "MIXED_VARIANT": "MIXED_STANDARD",
    }


GLOSSARY = [
    GlossaryPair("contractor_role", "ru", "Подрядчик", "Исполнитель работ", "accepted"),
    GlossaryPair(
        "contract_price", "ru", "Цена договора", "Стоимость работ по договору", "candidate"
    ),
    GlossaryPair("contractor_role", "kk", "Мердігер", "Жұмыс орындаушы", "accepted"),
]


def _strict_log() -> list[dict[str, object]]:
    out = []
    for std_term, var_term in (
        ("Подрядчик", "Исполнитель работ"),
        ("Цена договора", "Стоимость работ по договору"),
    ):
        start = VAR.index(var_term)
        out.append(
            {
                "variant_start": start,
                "variant_end": start + len(var_term),
                "standard_surface": std_term,
                "variant_surface": var_term,
            }
        )
    return out


def _strict(standard: str, variant: str, log: list[dict[str, object]], terms=GLOSSARY):  # type: ignore[no-untyped-def]
    return strict_substitution_issues(
        standard, variant, log, languages=VARIANT_LANGUAGES["RU_VARIANT"], terms=terms
    )


def test_strict_log_accepts_glossary_pairs_and_identical_rest() -> None:
    assert _strict(STD, VAR, _strict_log()) == []
    assert VARIANT_LANGUAGES == {
        "RU_VARIANT": ("ru",),
        "KZ_VARIANT": ("kk",),
        "MIXED_VARIANT": ("ru", "kk"),
    }


def test_strict_log_requires_both_surfaces() -> None:
    log = _strict_log()
    del log[0]["standard_surface"]
    assert _strict(STD, VAR, log) == [
        f"span {log[0]['variant_start']}..{log[0]['variant_end']}: entry needs both "
        "standard_surface and variant_surface"
    ]
    log = _strict_log()
    del log[1]["variant_surface"]
    assert "needs both" in _strict(STD, VAR, log)[0]


def test_strict_log_slices_must_equal_surfaces() -> None:
    log = _strict_log()
    log[0]["variant_surface"] = "Исполнитель"
    assert any("variant_surface 'Исполнитель' != VARIANT text" in m for m in _strict(STD, VAR, log))
    log = _strict_log()
    log[0]["standard_surface"] = "Заказчик"  # not what STANDARD says at that position
    out = _strict(STD, VAR, log)
    assert any("standard_surface 'Заказчик' != STANDARD text" in m for m in out)
    log = _strict_log()
    log[1]["standard_start"] = 0
    assert any("standard_start 0 != computed" in m for m in _strict(STD, VAR, log))


def test_strict_log_pair_must_match_a_non_rejected_glossary_term_of_the_language() -> None:
    assert "matches no non-rejected glossary term" in _strict(STD, VAR, _strict_log(), [])[0]
    rejected = [
        GlossaryPair(t.concept_key, t.language, t.standard_form, t.variant_form, "rejected")
        for t in GLOSSARY
    ]
    assert len(_strict(STD, VAR, _strict_log(), rejected)) == 2
    kk_only = [t for t in GLOSSARY if t.language == "kk"]
    assert len(_strict(STD, VAR, _strict_log(), kk_only)) == 2  # RU variant needs ru terms
    # a MIXED variant may draw on ru and kk terms
    assert (
        strict_substitution_issues(
            STD, VAR, _strict_log(), languages=VARIANT_LANGUAGES["MIXED_VARIANT"], terms=GLOSSARY
        )
        == []
    )


def test_form_matching_is_case_insensitive_with_stem_rule() -> None:
    assert form_matches("подрядчик", "Подрядчик")
    assert form_matches("Подрядчика", "Подрядчик")  # suffix added
    assert form_matches("Исполнителя работ", "Исполнитель работ")  # ending replaced
    assert form_matches("мердігерге", "Мердігер")  # Kazakh suffix
    assert not form_matches("Подряд", "Подрядчик")  # stem too short of the glossary word
    assert not form_matches("Подрыв", "Подрядчик")
    assert not form_matches("цены", "цена")  # shared stem < 4 chars
    assert not form_matches("Исполнитель", "Исполнитель работ")  # word count differs
    assert not form_matches("", "x")


def test_strict_log_detects_change_outside_spans() -> None:
    tampered = VAR.replace("5000", "5001")
    out = _strict(STD, tampered, _strict_log())
    assert out and "text outside the logged spans is not identical" in out[0]
    extra = VAR.replace("тенге", "теңге")
    assert "not identical" in _strict(STD, extra, _strict_log())[0]
    assert "malformed" in _strict(STD, VAR, [{"surface": "x"}])[0]


# --- (a) distinct source documents ------------------------------------------------------------


def test_excerpts_must_come_from_distinct_source_documents() -> None:
    ok = [SourceDoc(f"SYN-{i}", f"GRP-{i}", f"{i:064x}") for i in range(30)]
    assert source_document_issues(ok) == []
    shared_group = [*ok[:2], SourceDoc("SYN-X", "GRP-0", None)]
    refs = sorted(r for r, _ in source_document_issues(shared_group))
    assert refs == ["SYN-0", "SYN-X"]
    shared_file = [*ok[:2], SourceDoc("SYN-Y", "GRP-Y", f"{1:064x}".upper())]
    assert sorted(r for r, _ in source_document_issues(shared_file)) == ["SYN-1", "SYN-Y"]
    no_hash = [SourceDoc("A", "G1", None), SourceDoc("B", "G2", None)]
    assert source_document_issues(no_hash) == []


# --- (e) glossary -----------------------------------------------------------------------------


def _term(key: str, **kw: object) -> GlossaryTermView:
    base: dict[str, object] = {
        "concept_key": key,
        "language": "ru",
        "attestation": "SYNTHETIC attestation",
        "valid_a": True,
        "valid_b": True,
        "status": "accepted",
    }
    base.update(kw)
    return GlossaryTermView(**base)  # type: ignore[arg-type]


def test_glossary_terms_need_attestation_and_two_valid_ratings() -> None:
    assert glossary_term_issues([_term("a"), _term("b", language="kk")]) == []
    issues = glossary_term_issues(
        [
            _term("a", attestation="  "),
            _term("b", valid_b=None),
            _term("c", valid_a=False),
            _term("d", status="candidate"),
            _term("e", status="rejected", valid_a=False),  # ignored
        ]
    )
    assert issues == [
        "a/ru: attestation is empty",
        "b/ru: valid_b is None (reviewer B must rate it valid)",
        "c/ru: valid_a is False (reviewer A must rate it valid)",
        "d/ru: status 'candidate' is undecided (accept or reject before freeze)",
    ]
    assert glossary_term_issues([]) == ["glossary has no accepted terms"]
