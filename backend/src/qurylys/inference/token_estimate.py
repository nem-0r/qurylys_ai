"""Pessimistic, script-aware token estimate for dry-run cost planning (no tokenizer bundled).

Assumptions (deliberately overestimating; see inference/budget.py for the measured data):
- Cyrillic letters (RU/KZ): 1 token per 1.5 chars. Measured on the local model: 1.62-1.75
  chars/token for contract text, so 1.5 is a margin; the old flat chars/3 undercounted ~2x.
- Latin letters, whitespace, punctuation: 4 chars/token (English-like BPE norm).
- Digits: 1.5 chars/token (numbers and separators tokenize poorly: measured 1.0-1.5).
- Characters outside the BMP: 3 extra tokens each.
- Fixed overhead for chat template / response_format wrapper, and the output cap is added
  in full (every call assumed to fill max_output_tokens).
Estimates are for planning only; real usage is measured from provider `usage`.
"""

from __future__ import annotations

import math

CYRILLIC_CHARS_PER_TOKEN = 1.5
DIGIT_CHARS_PER_TOKEN = 1.5
LATIN_CHARS_PER_TOKEN = 4.0
OTHER_CHARS_PER_TOKEN = 1.5  # CJK, symbols, anything unclassified: stay pessimistic
ASTRAL_EXTRA_TOKENS = 3
PROMPT_OVERHEAD_TOKENS = 64


def _is_cyrillic(c: str) -> bool:
    o = ord(c)
    return 0x0400 <= o <= 0x052F or 0x2DE0 <= o <= 0x2DFF or 0xA640 <= o <= 0xA69F


def estimate_input_tokens(text: str) -> int:
    """Conservative input-token estimate for `text` (script-aware, rounded up)."""
    cyr = dig = lat = oth = astral = 0
    for c in text:
        if _is_cyrillic(c):
            cyr += 1
        elif c.isdigit():
            dig += 1
        elif c.isascii():
            lat += 1  # ASCII letters, whitespace, punctuation
        elif c.isalpha() and ord(c) < 0x250:
            lat += 1  # Latin-extended letters
        else:
            oth += 1
        if ord(c) > 0xFFFF:
            astral += 1
    total = (
        cyr / CYRILLIC_CHARS_PER_TOKEN
        + dig / DIGIT_CHARS_PER_TOKEN
        + lat / LATIN_CHARS_PER_TOKEN
        + oth / OTHER_CHARS_PER_TOKEN
    )
    return math.ceil(total) + ASTRAL_EXTRA_TOKENS * astral


def estimate_call_tokens(
    system: str, user: str, schema_json: str, max_output_tokens: int
) -> tuple[int, int]:
    """(input_tokens, output_tokens_upper_bound) for one call, overhead included."""
    in_tok = estimate_input_tokens(system + user + schema_json) + PROMPT_OVERHEAD_TOKENS
    return in_tok, max_output_tokens
