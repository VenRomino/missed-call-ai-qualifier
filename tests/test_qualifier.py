from types import SimpleNamespace as NS

import anthropic
import httpx

from app.config import Settings
from app.gsm7 import is_gsm7
from app.qualifier import ClaudeQualifier, parse_tool_input


class FakeMessages:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


def tool_response(data, stop_reason="tool_use"):
    return NS(stop_reason=stop_reason,
              content=[NS(type="tool_use", name="record_lead", input=data)])


def make(response=None, error=None, **settings):
    fake = FakeMessages(response, error)
    return ClaudeQualifier(Settings(**settings), client=NS(messages=fake)), fake


TRANSCRIPT = [("business", "Hi, it's Glenfield Plumbing..."), ("caller", "burst pipe in liverpool")]


def test_request_uses_pinned_model_and_settings():
    q, fake = make(tool_response({"job_summary": "Burst pipe", "suburb": "Liverpool",
                                  "urgency": "today", "next_question": ""}))
    details = q.extract("Glenfield Plumbing", "plumber", TRANSCRIPT)
    kw = fake.calls[0]
    assert kw["model"] == "claude-haiku-5-5"
    assert kw["max_tokens"] == 300
    assert kw["output_config"] == {"effort": "low"}
    assert kw["tool_choice"] == {"type": "tool", "name": "record_lead"}
    assert "CALLER: burst pipe in liverpool" in kw["messages"][0]["content"]
    assert "Glenfield Plumbing" in kw["system"]
    assert details.is_complete() and details.next_question is None


def test_no_sampling_parameters_are_sent():
    # API version 2026-10-21 (SDK 2.x) rejects these on every model.
    q, fake = make(tool_response({"job_summary": "", "suburb": "", "urgency": "unknown",
                                  "next_question": "What do you need done?"}))
    q.extract("X", "plumber", TRANSCRIPT)
    kw = fake.calls[0]
    for key in ("temperature", "top_p", "top_k", "extra_body"):
        assert key not in kw


def test_thinking_blocks_before_tool_call_are_skipped():
    response = NS(stop_reason="tool_use", content=[
        NS(type="thinking", thinking="", signature="sig"),
        NS(type="tool_use", name="record_lead",
           input={"job_summary": "Leak", "suburb": "Casula", "urgency": "today", "next_question": ""}),
    ])
    q, _ = make(response)
    assert q.extract("X", "plumber", TRANSCRIPT).is_complete()


def test_refusal_falls_back():
    response = NS(stop_reason="refusal", stop_details=NS(category="general_harms"), content=[])
    q, _ = make(response)
    assert q.extract("X", "plumber", TRANSCRIPT).next_question == "Thanks! What do you need done?"


def test_output_is_validated_and_sanitized():
    d = parse_tool_input({"job_summary": "Hot water — no hot water \U0001F525",
                          "suburb": "unknown", "urgency": "ASAP!!",
                          "next_question": "When do you need us ’round?"})
    assert d.job_summary == "Hot water - no hot water"
    assert d.suburb is None and d.urgency is None
    assert is_gsm7(d.next_question) and "'" in d.next_question


def test_overlong_question_is_replaced_by_fallback():
    d = parse_tool_input({"job_summary": "Leak", "suburb": "", "urgency": "today",
                          "next_question": "x " * 100})
    assert d.next_question == "Thanks! What suburb are you in?"


def test_api_errors_fall_back_instead_of_raising():
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    for err in (anthropic.APIConnectionError(request=request),
                anthropic.InternalServerError("boom", response=httpx.Response(500, request=request), body=None)):
        q, _ = make(error=err)
        d = q.extract("X", "plumber", TRANSCRIPT)
        assert d.next_question == "Thanks! What do you need done?"


def test_missing_tool_call_falls_back():
    q, _ = make(NS(stop_reason="end_turn", content=[NS(type="text", text="hi")]))
    assert q.extract("X", "plumber", TRANSCRIPT).next_question == "Thanks! What do you need done?"


def test_max_tokens_falls_back_instead_of_trusting_partial_input():
    q, _ = make(tool_response({"job_summary": "Blocked toilet"}, stop_reason="max_tokens"))
    d = q.extract("X", "plumber", TRANSCRIPT)
    assert d.job_summary is None
    assert d.next_question == "Thanks! What do you need done?"
