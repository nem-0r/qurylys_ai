from qurylys.inference.token_estimate import (
    estimate_call_tokens,
    estimate_input_tokens,
)


def test_cyrillic_is_at_least_double_old_chars_over_3():
    text = "Подрядчикобязуетсявыполнитьработывсрок" * 20
    assert estimate_input_tokens(text) >= 2 * (len(text) / 3)


def test_latin_is_cheaper_than_cyrillic():
    assert estimate_input_tokens("a" * 400) < estimate_input_tokens("а" * 400) / 2


def test_kazakh_letters_counted_as_cyrillic():
    assert estimate_input_tokens("ә" * 150) == 100


def test_digits_pessimistic_and_astral_surcharge():
    assert estimate_input_tokens("1234567890" * 15) == 100
    assert estimate_input_tokens("😀") >= 3


def test_call_tokens_adds_overhead_and_full_output_cap():
    i, o = estimate_call_tokens("", "", "", 2048)
    assert i == 64 and o == 2048
