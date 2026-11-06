"""LLM stage: ask only for fields the rules (and OCR) left not_found; never overwrite others."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from qurylys.extraction.llm.guard import ROLE_MISMATCH, check_role, roles_key
from qurylys.extraction.llm.locate import InvalidValue, Normalized, resolve
from qurylys.extraction.llm.normalize import prenormalize
from qurylys.extraction.llm.prompt import PROMPT_VERSION, PromptOverheadError, build_request
from qurylys.extraction.rules.text import PageText
from qurylys.inference.base import LlmCallError, LlmProvider, ModelConfig

RAW_TEXT_LIMIT = 8000  # chars of the raw model response kept for audit
RULE_ID = f"llm.extract.{PROMPT_VERSION}"
STAGE = "llm"


@dataclass(frozen=True)
class LlmEvidence:
    page_no: int
    bbox: tuple[float, float, float, float]
    text_span: str
    char_start: int
    char_end: int


@dataclass(frozen=True)
class LlmField:
    field_name: str
    value_type: str
    raw_value: str
    normalized_value: Normalized
    evidence: LlmEvidence | None  # None -> evidence_status "unlocated"
    rule_id: str = RULE_ID


@dataclass
class LlmStageResult:
    fields: list[LlmField] = field(default_factory=list)
    rejected: dict[str, str] = field(default_factory=dict)  # field -> reason (stays not_found)
    error: str | None = None  # stage-level problem -> stage_errors["llm"]
    called: bool = False
    truncated: bool = False
    model_config_: ModelConfig | None = None
    raw_text: str | None = None  # model response, bounded to RAW_TEXT_LIMIT
    finish_reason: str | None = None
    prompt_version: str = PROMPT_VERSION
    model_values: dict[str, str] = field(default_factory=dict)  # field -> string as returned
    normalized: dict[str, str] = field(default_factory=dict)  # field -> "returned -> rewritten"


def run_llm_stage(
    missing: Sequence[tuple[str, str]],
    pages: Sequence[PageText],
    provider: LlmProvider,
    *,
    max_chars: int = 30000,
) -> LlmStageResult:
    """`missing`: (field_name, value_type) of fields still not_found. Never raises."""
    res = LlmStageResult(model_config_=provider.config)
    if not missing:
        return res
    types = dict(missing)
    window = provider.config.extra.get("context_tokens")
    try:
        request, res.truncated = build_request(
            list(types),
            pages,
            max_chars,
            context_tokens=window if isinstance(window, int) and window > 0 else None,
            output_tokens=provider.config.max_output_tokens,
        )
    except PromptOverheadError as exc:
        res.error = f"prompt_too_large: {exc}"
        return res
    res.called = True
    try:
        resp = provider.complete_structured(request)
    except LlmCallError as exc:
        res.error = f"{type(exc).__name__}: {exc}"
        return res
    except Exception as exc:  # provider bug: reported, the rule results are kept
        res.error = f"{type(exc).__name__}: {exc}"
        return res
    res.raw_text = resp.raw_text[:RAW_TEXT_LIMIT]
    res.finish_reason = resp.finish_reason
    if resp.parsed is None:
        res.error = f"invalid_json: {resp.parse_error or 'no JSON object'}"
        return res

    for name, vtype in types.items():
        value = resp.parsed.get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if not isinstance(value, str):
            res.rejected[name] = "non_string_value"
            continue
        res.model_values[name] = value
        fixed = prenormalize(vtype, value)
        if fixed != value:
            res.normalized[name] = f"{value} -> {fixed}"
        try:
            r = resolve(name, vtype, fixed, pages)
            check_role(name, r.parsed.raw, r.span, pages)
        except InvalidValue as exc:
            res.rejected[name] = str(exc)
            continue
        ev: LlmEvidence | None = None
        if r.span is not None:
            bbox = r.span.page.bbox_for(r.span.start, r.span.end)
            assert bbox is not None  # resolve() drops spans without geometry
            ev = LlmEvidence(
                page_no=r.span.page.page_no,
                bbox=bbox,
                text_span=r.span.text,
                char_start=r.span.start,
                char_end=r.span.end,
            )
        res.fields.append(
            LlmField(
                field_name=name,
                value_type=vtype,
                raw_value=r.parsed.raw,
                normalized_value=r.parsed.normalized,
                evidence=ev,
            )
        )
    _reject_identical_parties(res)
    return res


def _reject_identical_parties(res: LlmStageResult) -> None:
    """Customer and contractor are different parties; the same name for both is a role swap."""
    by_name = {f.field_name: f for f in res.fields}
    c, k = by_name.get("customer"), by_name.get("contractor")
    if c is None or k is None or roles_key(c.raw_value) != roles_key(k.raw_value):
        return
    res.fields = [f for f in res.fields if f.field_name not in ("customer", "contractor")]
    res.rejected["customer"] = res.rejected["contractor"] = ROLE_MISMATCH
