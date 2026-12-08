"""Missing-field vision contract tests: synthetic data, no model or HTTP execution."""

import base64
from pathlib import Path

import pymupdf
import pytest

from qurylys.document_processing.pdf import TextBlock, TextLine, TextSpan
from qurylys.document_processing.vision import render_vision_region
from qurylys.extraction.models import ExtractedField, FieldStatus
from qurylys.extraction.rules.text import PageText
from qurylys.extraction.vision.stage import (
    FIELD_TYPES,
    build_vision_request,
    validate_vision_answer,
)
from qurylys.inference.vision import VisionImage


@pytest.fixture
def image(tmp_path: Path) -> VisionImage:
    path = tmp_path / "synthetic.pdf"
    with pymupdf.open() as doc:
        doc.new_page(width=595, height=842)
        doc.save(path)
    region = render_vision_region(path, 1, dpi=36)
    return VisionImage(
        png_base64=base64.b64encode(region.png).decode(),
        page_no=1,
        bbox=region.bbox,
        width=region.width,
        height=region.height,
    )


def missing(*names):
    return [ExtractedField.not_found(n, FIELD_TYPES[n]) for n in names]


def found(name, raw):
    return ExtractedField(
        field_name=name,
        value_type=FIELD_TYPES[name],
        status=FieldStatus.FOUND,
        raw_value=raw,
        normalized_value=raw,
    )


def page(text, page_no=1, bbox=(10, 10, 500, 30)):
    span = TextSpan(span_id="s", text=text, bbox=bbox)
    line = TextLine(line_id="l", text=text, bbox=bbox, spans=[span])
    block = TextBlock(block_id="b", page_no=page_no, text=text, bbox=bbox, lines=[line])
    return PageText.from_blocks(page_no, 595, 842, [block])


def validate(image, name, value, pages=()):
    current = missing(name)
    request = build_vision_request(current, [image])
    assert request is not None
    return validate_vision_answer(request, current, {name: value}, pages)


def test_only_explicitly_missing_keys_requested(image):
    current = [found("customer", "ТОО «Альфа»"), *missing("currency")]
    req = build_vision_request(current, [image])
    assert req.json_schema["required"] == ["currency"]
    assert set(req.json_schema["properties"]) == {"currency"}
    assert req.json_schema["properties"]["currency"]["maxLength"] == 512
    assert "Альфа" not in req.user + req.system
    assert "untrusted" in req.system and req.images == (image,)
    assert current[0].raw_value == "ТОО «Альфа»"


def test_no_missing_skips_images_and_request():
    assert build_vision_request([], []) is None
    assert build_vision_request([found("currency", "KZT")], []) is None
    assert build_vision_request([ExtractedField.not_found("doc_subtype", "string")], []) is None


@pytest.mark.parametrize(
    "current",
    [
        missing("currency", "currency"),
        [ExtractedField.not_found("total_amount", "string")],
        [
            ExtractedField(
                field_name="currency",
                value_type="currency",
                status="not_found",
                normalized_value="KZT",
            )
        ],
    ],
)
def test_inconsistent_current_snapshot_refused(image, current):
    with pytest.raises(ValueError):
        build_vision_request(current, [image])


def test_stale_found_field_not_overwritten(image):
    req = build_vision_request(missing("currency"), [image])
    current = [found("currency", "KZT")]
    res = validate_vision_answer(req, current, {"currency": "USD"}, [])
    assert res.error == "stale_or_invalid_request" and res.fields == []
    assert current[0].normalized_value == "KZT"


@pytest.mark.parametrize(
    "answer",
    [
        {},
        {"currency": "KZT", "customer": "invented"},
        {"currency": {"value": "KZT", "bbox": [0, 0, 1, 1]}},
    ],
)
def test_schema_cannot_smuggle_values_or_geometry(image, answer):
    req = build_vision_request(missing("currency"), [image])
    res = validate_vision_answer(req, missing("currency"), answer, [])
    assert res.fields == []
    assert res.error == "response_schema_mismatch" or res.rejected == {
        "currency": "non_string_value"
    }


@pytest.mark.parametrize("value", [123, True, [], {}])
def test_non_string_rejected(image, value):
    assert validate(image, "total_amount", value).rejected == {"total_amount": "non_string_value"}


@pytest.mark.parametrize("value", ["", " ", "x" * 513])
def test_bounded_values(image, value):
    assert validate(image, "contract_number", value).rejected == {"contract_number": "value_length"}


@pytest.mark.parametrize(
    "name,value",
    [
        ("total_amount", "1e9"),
        ("total_amount", "NaN"),
        ("total_amount", "-1"),
        ("total_amount", "10000000000000000"),
        ("total_amount", "9" * 512),
        ("total_amount", "1.00001"),
        ("total_amount", "1 234 56"),
        ("contract_date", "31.02.2026"),
        ("customer", "unnamed party"),
        ("completion_deadline", "0 calendar day"),
    ],
)
def test_typed_guards_refuse_without_throwing(image, name, value):
    res = validate(image, name, value)
    assert res.fields == [] and name in res.rejected and res.error is None


@pytest.mark.parametrize(
    "raw,canonical",
    [
        ("9999999999999999.9999", "9999999999999999.9999"),
        ("9 999 999 999 999 999,99", "9999999999999999.99"),
    ],
)
def test_exact_digits_and_normalization_preserved(image, raw, canonical):
    res = validate(image, "total_amount", raw)
    assert not res.rejected
    (candidate,) = res.fields
    assert candidate.normalized_value == canonical
    assert candidate.raw_value == candidate.model_value == raw
    assert candidate.evidence is None and candidate.requires_review
    assert candidate.method == "vlm"
    assert "9999" not in repr(candidate)


def test_null_is_abstention(image):
    res = validate(image, "currency", None)
    assert not res.fields and not res.rejected and res.error is None


def test_located_text_is_independent_of_model_positions(image):
    res = validate(image, "total_amount", "1250.50", [page("Стоимость 1 250,50 тенге")])
    (candidate,) = res.fields
    assert candidate.evidence.page_no == 1
    assert candidate.evidence.bbox == (10, 10, 500, 30)
    assert candidate.evidence.text_span == "1 250,50"
    assert candidate.requires_review  # located is not human-verified


def test_scanned_only_never_borrows_input_region_as_evidence(image):
    (candidate,) = validate(image, "contract_number", "SYN-99").fields
    assert candidate.evidence is None


@pytest.mark.parametrize("pages", [[page("SYN-99", page_no=2)], [PageText(1, 595, 842, "SYN-99")]])
def test_other_page_and_text_without_geometry_are_unlocated(image, pages):
    (candidate,) = validate(image, "contract_number", "SYN-99", pages).fields
    assert candidate.evidence is None


def test_text_outside_crop_cannot_supply_evidence(image):
    crop = image.model_copy(update={"bbox": (0, 0, 100, 100)})
    (candidate,) = validate(crop, "contract_number", "SYN-99", [page("SYN-99")]).fields
    assert candidate.evidence is None


def test_role_swap_rejected(image):
    res = validate(image, "customer", "ТОО «Бета»", [page("Подрядчик: ТОО «Бета»")])
    assert res.rejected == {"customer": "role_mismatch"} and not res.fields


def test_same_new_parties_rejected(image):
    current = missing("customer", "contractor")
    req = build_vision_request(current, [image])
    res = validate_vision_answer(
        req, current, {"customer": "ТОО «Альфа»", "contractor": "ЖШС «Альфа»"}, []
    )
    assert not res.fields and res.rejected == {
        "customer": "role_mismatch",
        "contractor": "role_mismatch",
    }


def test_existing_party_preserved_and_new_identical_party_rejected(image):
    current = [found("customer", "ТОО «Альфа»"), *missing("contractor")]
    req = build_vision_request(current, [image])
    res = validate_vision_answer(req, current, {"contractor": "ЖШС «Альфа»"}, [])
    assert not res.fields and res.rejected == {"contractor": "role_mismatch"}
    assert current[0].status == FieldStatus.FOUND


def test_partial_rejection_keeps_other_valid_field(image):
    current = missing("total_amount", "contract_date")
    req = build_vision_request(current, [image])
    res = validate_vision_answer(
        req, current, {"total_amount": "1.00001", "contract_date": "13.11.2026"}, []
    )
    assert [f.field_name for f in res.fields] == ["contract_date"]
    assert res.fields[0].normalized_value == "2026-11-13"
    assert res.rejected == {"total_amount": "amount_scale_exceeded"}


def test_contract_number_substring_is_not_evidence(image):
    (candidate,) = validate(image, "contract_number", "SYN-99", [page("SYN-999")]).fields
    assert candidate.evidence is None


def test_existing_normalized_party_still_guards_roles(image):
    customer = ExtractedField(
        field_name="customer",
        value_type="party",
        status="found",
        normalized_value={"legal_form": "ТОО", "name": "Альфа"},
    )
    current = [customer, *missing("contractor")]
    req = build_vision_request(current, [image])
    res = validate_vision_answer(req, current, {"contractor": "ЖШС «Альфа»"}, [])
    assert not res.fields and res.rejected == {"contractor": "role_mismatch"}


def region_page(*entries):
    blocks = []
    for index, (text, bbox) in enumerate(entries):
        span = TextSpan(span_id=str(index), text=text, bbox=bbox)
        line = TextLine(line_id=str(index), text=text, bbox=bbox, spans=[span])
        blocks.append(TextBlock(block_id=str(index), page_no=1, text=text, bbox=bbox, lines=[line]))
    return PageText.from_blocks(1, 595, 842, blocks)


def test_outside_crop_role_cannot_hide_inside_role_swap(image):
    crop = image.model_copy(update={"bbox": (0, 100, 595, 300)})
    source = region_page(
        ("Заказчик: ТОО «Бета»", (10, 10, 500, 30)),
        ("Подрядчик: ТОО «Бета»", (10, 150, 500, 170)),
    )
    result = validate(crop, "customer", "ТОО «Бета»", [source])
    assert result.fields == []
    assert result.rejected == {"customer": "role_mismatch"}


def test_visible_repeat_located_at_original_offsets(image):
    crop = image.model_copy(update={"bbox": (0, 100, 595, 300)})
    source = region_page(
        ("SYN-99", (10, 10, 500, 30)),
        ("Номер: SYN-99", (10, 150, 500, 170)),
    )
    (candidate,) = validate(crop, "contract_number", "SYN-99", [source]).fields
    assert candidate.evidence is not None
    assert candidate.evidence.bbox == (10, 150, 500, 170)
    assert candidate.evidence.char_start == source.text.rindex("SYN-99")
    assert source.text[candidate.evidence.char_start : candidate.evidence.char_end] == "SYN-99"
    assert source.text.startswith("SYN-99")  # original is never masked in place


def test_separate_crops_cannot_join_role_label_and_party(image):
    images = [
        image.model_copy(update={"bbox": (0, 0, 595, 100)}),
        image.model_copy(update={"bbox": (0, 200, 595, 300)}),
    ]
    source = region_page(
        ("Подрядчик:", (10, 10, 500, 30)),
        ("ТОО «Бета»", (10, 220, 500, 240)),
    )
    current = missing("customer")
    request = build_vision_request(current, images)
    result = validate_vision_answer(request, current, {"customer": "ТОО «Бета»"}, [source])
    assert not result.rejected
    assert len(result.fields) == 1
    assert result.fields[0].evidence.bbox == (10, 220, 500, 240)


def test_mask_characters_never_become_source_evidence(image):
    crop = image.model_copy(update={"bbox": (0, 100, 595, 300)})
    spans = [
        TextSpan(span_id="hidden", text="SECRET", bbox=(10, 10, 500, 30)),
        TextSpan(span_id="visible", text="-99", bbox=(10, 150, 500, 170)),
    ]
    line = TextLine(line_id="l", text="SECRET-99", bbox=(10, 10, 500, 170), spans=spans)
    block = TextBlock(block_id="b", page_no=1, text=line.text, bbox=line.bbox, lines=[line])
    source = PageText.from_blocks(1, 595, 842, [block])
    (candidate,) = validate(crop, "contract_number", "XXXXXX-99", [source]).fields
    assert candidate.evidence is None
    assert candidate.raw_value == candidate.model_value == "XXXXXX-99"


def test_partial_span_crop_cannot_supply_role_or_location(image):
    crop = image.model_copy(update={"bbox": (0, 0, 100, 100)})
    source = page("Подрядчик: ТОО «Бета»")
    (candidate,) = validate(crop, "customer", "ТОО «Бета»", [source]).fields
    assert candidate.evidence is None


@pytest.mark.parametrize(
    "prefix,suffix",
    [("1", ""), ("", "0"), ("", ".50"), ("", " 000"), ("", " тыс. тенге"), ("", " трлн")],
)
def test_crop_does_not_truncate_numeric_token_or_scale(image, prefix, suffix):
    crop = image.model_copy(update={"bbox": (0, 100, 595, 300)})
    spans = [
        TextSpan(span_id="prefix", text=prefix, bbox=(10, 10, 500, 30)),
        TextSpan(span_id="visible", text="100", bbox=(10, 150, 500, 170)),
        TextSpan(span_id="suffix", text=suffix, bbox=(10, 400, 500, 420)),
    ]
    text = prefix + "100" + suffix
    line = TextLine(line_id="l", text=text, bbox=(10, 10, 500, 420), spans=spans)
    block = TextBlock(block_id="b", page_no=1, text=text, bbox=line.bbox, lines=[line])
    source = PageText.from_blocks(1, 595, 842, [block])
    (candidate,) = validate(crop, "total_amount", "100", [source]).fields
    assert candidate.evidence is None
    assert candidate.raw_value == candidate.model_value == "100"
    assert candidate.requires_review


@pytest.mark.parametrize("printed,answer", [("100", "100"), ("100 тыс.", "100000")])
def test_visible_numeric_repeat_retains_original_scale_and_offsets(image, printed, answer):
    crop = image.model_copy(update={"bbox": (0, 100, 595, 300)})
    source = region_page((printed, (10, 10, 500, 30)), (printed, (10, 150, 500, 170)))
    (candidate,) = validate(crop, "total_amount", answer, [source]).fields
    assert candidate.evidence is not None
    assert candidate.evidence.text_span == printed
    assert candidate.evidence.char_start == source.text.rindex(printed)
    assert candidate.evidence.bbox == (10, 150, 500, 170)


@pytest.mark.parametrize(
    "name,answer,prefix,visible,suffix",
    [
        ("contract_date", "2026-11-13", "", "13.11.2026", "6"),
        ("contract_date", "2026-11-13", "1", "13.11.2026", ""),
        ("completion_deadline", "30 days", "1", "30 дней", ""),
        ("completion_deadline", "2026-11-13", "", "13.11.2026", "6"),
    ],
)
def test_crop_does_not_truncate_date_or_duration(image, name, answer, prefix, visible, suffix):
    crop = image.model_copy(update={"bbox": (0, 100, 595, 300)})
    spans = [
        TextSpan(span_id="prefix", text=prefix, bbox=(10, 10, 500, 30)),
        TextSpan(span_id="visible", text=visible, bbox=(10, 150, 500, 170)),
        TextSpan(span_id="suffix", text=suffix, bbox=(10, 400, 500, 420)),
    ]
    text = prefix + visible + suffix
    line = TextLine(line_id="l", text=text, bbox=(10, 10, 500, 420), spans=spans)
    block = TextBlock(block_id="b", page_no=1, text=text, bbox=line.bbox, lines=[line])
    source = PageText.from_blocks(1, 595, 842, [block])
    (candidate,) = validate(crop, name, answer, [source]).fields
    assert candidate.evidence is None
    assert candidate.raw_value == candidate.model_value == answer


@pytest.mark.parametrize(
    "name,answer,printed",
    [
        ("contract_date", "2026-11-13", "13.11.2026"),
        ("completion_deadline", "2026-11-13", "13.11.2026"),
        ("completion_deadline", "30 days", "30 дней"),
    ],
)
def test_visible_temporal_repeat_preserves_location(image, name, answer, printed):
    crop = image.model_copy(update={"bbox": (0, 100, 595, 300)})
    source = region_page((printed, (10, 10, 500, 30)), (printed, (10, 150, 500, 170)))
    (candidate,) = validate(crop, name, answer, [source]).fields
    assert candidate.evidence is not None
    assert candidate.evidence.char_start == source.text.rindex(printed)
    assert candidate.evidence.text_span == printed


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize(
    "label,field",
    [
        ("Подрядчик", "customer"),
        ("Заказчик", "contractor"),
        ("Мердігер", "customer"),
        ("Тапсырыс беруші", "contractor"),
    ],
)
def test_role_guard_considers_all_visible_crops(image, reverse, label, field):
    images = [
        image.model_copy(update={"bbox": (0, 0, 595, 100)}),
        image.model_copy(update={"bbox": (0, 200, 595, 300)}),
    ]
    if reverse:
        images.reverse()
    source = region_page(
        ("ТОО «Бета»", (10, 10, 500, 30)),
        (f"{label}: ТОО «Бета»", (10, 220, 500, 240)),
    )
    current = missing(field)
    request = build_vision_request(current, images)
    result = validate_vision_answer(request, current, {field: "ТОО «Бета»"}, [source])
    assert result.fields == []
    assert result.rejected == {field: "role_mismatch"}


@pytest.mark.parametrize("reverse", [False, True])
def test_role_guard_considers_all_visible_pages(image, reverse):
    images = [image, image.model_copy(update={"page_no": 2})]
    if reverse:
        images.reverse()
    pages = [page("ТОО «Бета»"), page("Подрядчик: ТОО «Бета»", page_no=2)]
    current = missing("customer")
    request = build_vision_request(current, images)
    result = validate_vision_answer(request, current, {"customer": "ТОО «Бета»"}, pages)
    assert result.fields == []
    assert result.rejected == {"customer": "role_mismatch"}


@pytest.mark.parametrize("reverse", [False, True])
def test_visible_own_role_and_hidden_opposite_preserve_candidate(image, reverse):
    images = [
        image.model_copy(update={"bbox": (0, 0, 595, 100)}),
        image.model_copy(update={"bbox": (0, 200, 595, 300)}),
    ]
    if reverse:
        images.reverse()
    source = region_page(
        ("ТОО «Бета»", (10, 10, 500, 30)),
        ("Заказчик: ТОО «Бета»", (10, 220, 500, 240)),
        ("Подрядчик: ТОО «Бета»", (10, 420, 500, 440)),
    )
    original = source.text
    current = missing("customer")
    request = build_vision_request(current, images)
    result = validate_vision_answer(request, current, {"customer": "ТОО «Бета»"}, [source])
    assert not result.rejected
    (candidate,) = result.fields
    assert candidate.normalized_value == {"legal_form": "ТОО", "name": "Бета"}
    assert candidate.evidence is not None
    assert candidate.evidence.bbox in [(10, 10, 500, 30), (10, 220, 500, 240)]
    assert candidate.requires_review
    assert source.text == original


@pytest.mark.parametrize(
    "misleading", ["SYN-999", "XSYN-99", "SYN-99/7", "SYN-99_7", "SYN-99.7", "V2.SYN-99"]
)
def test_contract_number_skips_substring_before_complete_occurrence(image, misleading):
    source = region_page(
        (misleading, (10, 10, 500, 30)),
        ("Номер договора: SYN-99", (10, 150, 500, 170)),
    )
    (candidate,) = validate(image, "contract_number", "SYN-99", [source]).fields
    assert candidate.evidence is not None
    assert candidate.evidence.char_start == source.text.rindex("SYN-99")
    assert candidate.evidence.text_span == "SYN-99"
    assert candidate.evidence.bbox == (10, 150, 500, 170)
    assert candidate.raw_value == candidate.model_value == "SYN-99"


@pytest.mark.parametrize("reverse", [False, True])
def test_contract_number_location_is_not_lost_to_first_crop_substring(image, reverse):
    images = [
        image.model_copy(update={"bbox": (0, 0, 595, 100)}),
        image.model_copy(update={"bbox": (0, 100, 595, 300)}),
    ]
    if reverse:
        images.reverse()
    source = region_page(
        ("SYN-999", (10, 10, 500, 30)),
        ("Договор SYN-99", (10, 150, 500, 170)),
    )
    current = missing("contract_number")
    request = build_vision_request(current, images)
    result = validate_vision_answer(request, current, {"contract_number": "SYN-99"}, [source])
    (candidate,) = result.fields
    assert candidate.evidence is not None
    assert candidate.evidence.char_start == source.text.rindex("SYN-99")
    assert candidate.evidence.bbox == (10, 150, 500, 170)


@pytest.mark.parametrize(
    "name,value,parts",
    [
        ("contract_number", "XX-99", ["XX", "-99"]),
        ("currency", "XYZ", ["X", "YZ"]),
        ("customer", "ТОО «XXX»", ["ТОО «", "XXX", "»"]),
    ],
)
def test_literal_mask_collision_cannot_locate_hidden_characters(image, name, value, parts):
    crop = image.model_copy(update={"bbox": (0, 100, 595, 300)})
    hidden_index = 1 if name == "customer" else 0
    spans = [
        TextSpan(
            span_id=str(i),
            text=text,
            bbox=(10, 10, 500, 30) if i == hidden_index else (10, 150, 500, 170),
        )
        for i, text in enumerate(parts)
    ]
    line = TextLine(line_id="l", text=value, bbox=(10, 10, 500, 170), spans=spans)
    block = TextBlock(block_id="b", page_no=1, text=value, bbox=line.bbox, lines=[line])
    source = PageText.from_blocks(1, 595, 842, [block])
    original = source.text
    (candidate,) = validate(crop, name, value, [source]).fields
    assert candidate.evidence is None
    assert candidate.raw_value == candidate.model_value == value
    assert candidate.requires_review
    assert source.text == original


def test_fully_visible_literal_x_characters_remain_located(image):
    (candidate,) = validate(image, "contract_number", "XX-99", [page("XX-99")]).fields
    assert candidate.evidence is not None
    assert candidate.evidence.text_span == "XX-99"


def test_sentence_final_period_is_not_a_contract_number_component(image):
    (candidate,) = validate(image, "contract_number", "SYN-99", [page("Договор SYN-99.")]).fields
    assert candidate.evidence is not None
    assert candidate.evidence.text_span == "SYN-99"


@pytest.mark.parametrize("field,label", [("customer", "Подрядчик"), ("contractor", "Заказчик")])
def test_hidden_name_mask_cannot_invent_opposite_role(image, field, label):
    crop = image.model_copy(update={"bbox": (0, 100, 595, 300)})
    spans = [
        TextSpan(span_id="label", text=f"{label}: ТОО «", bbox=(10, 150, 500, 170)),
        TextSpan(span_id="hidden", text="ABC", bbox=(10, 10, 500, 30)),
        TextSpan(span_id="quote", text="»", bbox=(10, 150, 500, 170)),
    ]
    text = "".join(s.text for s in spans)
    line = TextLine(line_id="l", text=text, bbox=(10, 10, 500, 170), spans=spans)
    block = TextBlock(block_id="b", page_no=1, text=text, bbox=line.bbox, lines=[line])
    source = PageText.from_blocks(1, 595, 842, [block])
    result = validate(crop, field, "ТОО «XXX»", [source])
    assert not result.rejected
    (candidate,) = result.fields
    assert candidate.evidence is None
    assert candidate.requires_review


@pytest.mark.parametrize("residue", ["evidence", "normalized_candidate"])
def test_missing_field_with_residual_prediction_is_refused(image, residue):
    from qurylys.extraction.models import Evidence

    value = (
        Evidence(
            page_no=1,
            bbox=(10, 10, 50, 30),
            page_width=595,
            page_height=842,
            text_span="KZT",
            char_start=0,
            char_end=3,
        )
        if residue == "evidence"
        else "KZT"
    )
    current = [missing("currency")[0].model_copy(update={residue: value})]
    with pytest.raises(ValueError, match="not_found field contains prediction data"):
        build_vision_request(current, [image])
    request = build_vision_request(missing("currency"), [image])
    with pytest.raises(ValueError, match="not_found field contains prediction data"):
        validate_vision_answer(request, current, {"currency": "USD"}, [])


def test_missing_reason_and_flags_do_not_prevent_fallback(image):
    current = [
        missing("currency")[0].model_copy(
            update={"reason": "ambiguous_currency", "flags": ("requires_review",)}
        )
    ]
    request = build_vision_request(current, [image])
    assert request.json_schema["required"] == ["currency"]
    result = validate_vision_answer(request, current, {"currency": "KZT"}, [])
    assert result.error is None
    assert result.fields[0].normalized_value == "KZT"
    assert result.fields[0].requires_review is True
