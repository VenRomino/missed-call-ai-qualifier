import pytest

from app import rules, templates
from app.gsm7 import gsm7_length, is_gsm7, sanitize_gsm7, segment_count, truncate_gsm7


@pytest.mark.parametrize("raw, clean", [
    ("Hi — it's Dave", "Hi - it's Dave"),
    ("7–9am", "7-9am"),
    ("Dave’s “plumbing”", "Dave's \"plumbing\""),
    ("On my way \U0001F6A7\U0001F527 soon", "On my way soon"),
    ("Cafá in Liverpool", "Cafa in Liverpool"),
    ("wait…", "wait..."),
])
def test_sanitize_produces_gsm7(raw, clean):
    out = sanitize_gsm7(raw)
    assert out == clean
    assert is_gsm7(out)


def test_one_emoji_would_triple_the_bill():
    body = "x" * 150
    assert segment_count(body) == 1
    assert segment_count(body + "\U0001F600") == 3          # UCS-2: 67 chars per segment
    assert segment_count(sanitize_gsm7(body + "\U0001F600")) == 1


def test_gsm7_segment_boundaries():
    assert segment_count("a" * 160) == 1
    assert segment_count("a" * 161) == 2
    assert segment_count("a" * 306) == 2
    assert segment_count("a" * 307) == 3


def test_extended_chars_count_double():
    assert gsm7_length("[]") == 4
    assert segment_count("a" * 158 + "[") == 1
    assert segment_count("a" * 159 + "[") == 2


def test_first_touch_fits_one_segment_at_max_business_name():
    name = "A" * rules.BUSINESS_NAME_MAX_CHARS
    sms = templates.first_touch(name)
    assert len(sms) == 160
    assert is_gsm7(sms) and segment_count(sms) == 1


def test_every_fixed_template_is_single_segment_gsm7():
    name = "B" * rules.BUSINESS_NAME_MAX_CHARS
    for sms in (templates.closing(name), templates.opt_out_confirmation()):
        assert is_gsm7(sms) and segment_count(sms) == 1


def test_truncate_on_word_boundary():
    out = truncate_gsm7("Burst pipe under the kitchen sink flooding everything", 30)
    assert gsm7_length(out) <= 30
    assert out.endswith("...")
    assert "flood" not in out
