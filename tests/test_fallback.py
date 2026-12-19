"""When the main model is down, the fallback answers; when an amount can't be traced, nothing is shown."""
import sys
import types
from types import SimpleNamespace

import pytest

from hisaab import agent as A


@pytest.fixture
def fake_strands(monkeypatch):
    """A stand-in for strands.Agent, so the flow can be tested without a network or an API key."""
    script = {}

    class Agent:
        def __init__(self, model, tools, **_):
            self.model, self.tools = model, tools

        def __call__(self, _prompt):
            reply = script[self.model]
            if isinstance(reply, Exception):
                raise reply
            self.tools["overview"]()
            return SimpleNamespace(stop_reason="end_turn", __str__=None, text=reply)

    mod = types.ModuleType("strands")
    mod.Agent, mod.ModelRetryStrategy = Agent, lambda **_: None
    monkeypatch.setitem(sys.modules, "strands", mod)
    monkeypatch.setattr(A, "_model", lambda model_id: model_id)
    monkeypatch.setattr(A, "MODEL_ID", "main")
    monkeypatch.setattr(A, "FALLBACK_MODEL_ID", "backup")
    monkeypatch.setattr(A, "build_tools", lambda _r, trace: {
        "overview": lambda: trace.record("portfolio_overview", {}, {"portfolio_value": 3394957.0})})
    monkeypatch.setattr(A, "str", lambda x: getattr(x, "text", x) if not isinstance(x, str) else x, raising=False)
    return script


def test_fallback_model_answers_when_the_main_one_fails(fake_strands):
    fake_strands.update(main=TimeoutError(), backup="Your portfolio is worth Rs 33,94,957.")
    out = A.ask({}, "What is my portfolio worth?")
    assert out["model"] == "backup" and "33,94,957" in out["answer"]
    assert out["checked"]["amounts"] == 1 and not out["checked"]["withheld"]


def test_error_reaches_the_caller_when_both_models_fail(fake_strands):
    fake_strands.update(main=TimeoutError(), backup=TimeoutError())
    with pytest.raises(TimeoutError):
        A.ask({}, "What is my portfolio worth?")


def test_answer_with_a_wrong_amount_is_never_shown(fake_strands):
    fake_strands.update(main="Your portfolio is worth Rs 33,94,057.")   # one digit off
    out = A.ask({}, "What is my portfolio worth?")
    assert out["checked"]["withheld"] and "33,94,057" not in out["answer"]


def test_tool_names_never_reach_the_reader():
    assert A.clean("Aap `portfolio_overview` dekh sakte hain. ") == "Aap report dekh sakte hain."
    assert A.clean("Aap list holdings dekhkar pata karein.") == "Aap fund list dekhkar pata karein."
    assert A.clean("See `list_holdings` next.") == "See fund list next."
