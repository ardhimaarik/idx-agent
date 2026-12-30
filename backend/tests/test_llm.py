"""Provider selection for the research agent (Anthropic direct / OpenRouter / gateway). No network calls."""

import pytest

from idx_agent import agent, telegram_setup
from idx_agent.config import get_settings


@pytest.fixture
def cfg(monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    c = get_settings()
    for k, v in dict(llm_provider="auto", anthropic_api_key=None, openrouter_api_key=None,
                     llm_base_url=None, llm_api_key=None, llm_model=None).items():
        monkeypatch.setattr(c, k, v)
    return c


def test_no_key_means_disabled(cfg):
    assert agent.provider() is None and not agent.enabled()
    with pytest.raises(agent.AgentUnavailable):
        agent._llm()


def test_anthropic_direct(cfg, monkeypatch):
    monkeypatch.setattr(cfg, "anthropic_api_key", "sk-ant-test")
    llm = agent._llm()
    assert llm.provider == "anthropic" and llm.model == cfg.claude_model
    kw = llm.request_kwargs("medium", True)
    assert kw["thinking"] == {"type": "adaptive"} and kw["fallbacks"] == "default" and kw["_web_search"]
    assert "thread" not in kw  # first-party API supports message threads


def test_openrouter_uses_bearer_token_and_compatible_endpoint(cfg, monkeypatch):
    monkeypatch.setattr(cfg, "openrouter_api_key", "sk-or-test")
    llm = agent._llm()
    assert llm.provider == "openrouter" and llm.model == "anthropic/claude-opus-5.5"
    assert str(llm.client.base_url).rstrip("/") == "https://openrouter.ai/api"
    assert llm.client.auth_token == "sk-or-test" and llm.client.api_key is None
    kw = llm.request_kwargs("medium", True)
    assert "betas" not in kw and "fallbacks" not in kw  # first-party-only features
    assert kw["thread"] is False  # gateways are stateless: send full history, not a server-side thread
    assert kw["thinking"] == {"type": "adaptive"} and kw["_web_search"]


def test_openrouter_non_claude_model_drops_claude_only_features(cfg, monkeypatch):
    monkeypatch.setattr(cfg, "openrouter_api_key", "sk-or-test")
    monkeypatch.setattr(cfg, "openrouter_model", "openai/gpt-6")
    kw = agent._llm().request_kwargs("medium", True)
    assert "thinking" not in kw and "output_config" not in kw and not kw["_web_search"]


def test_anthropic_key_wins_in_auto_and_provider_can_be_forced(cfg, monkeypatch):
    monkeypatch.setattr(cfg, "anthropic_api_key", "sk-ant-test")
    monkeypatch.setattr(cfg, "openrouter_api_key", "sk-or-test")
    assert agent.provider() == "anthropic"
    monkeypatch.setattr(cfg, "llm_provider", "openrouter")
    assert agent._llm().provider == "openrouter"


def test_gateway_needs_url_key_and_model(cfg, monkeypatch):
    monkeypatch.setattr(cfg, "llm_provider", "gateway")
    with pytest.raises(agent.AgentUnavailable):
        agent._llm()
    monkeypatch.setattr(cfg, "llm_base_url", "http://localhost:4000")
    monkeypatch.setattr(cfg, "llm_api_key", "k")
    monkeypatch.setattr(cfg, "llm_model", "claude-opus-5-5")
    llm = agent._llm()
    assert llm.provider == "gateway" and llm.claude


def test_web_search_removed_when_not_supported(cfg, monkeypatch):
    """run() must not send the Anthropic server tool to a non-Claude model."""
    monkeypatch.setattr(cfg, "openrouter_api_key", "sk-or-test")
    monkeypatch.setattr(cfg, "openrouter_model", "openai/gpt-6")
    seen = {}

    class Runner:
        def until_done(self):
            from types import SimpleNamespace as NS
            return NS(stop_reason="end_turn", model="openai/gpt-6", content=[NS(type="text", text="VERDICT: HOLD")])

    def fake_runner(**kw):
        seen.update(kw)
        return Runner()

    real = agent._llm

    def patched():
        llm = real()
        monkeypatch.setattr(llm.client.beta.messages, "tool_runner", fake_runner)
        return llm

    monkeypatch.setattr(agent, "_llm", patched)
    row = agent.run("test", ticker="TLKM", kind="brief", allow_trades=False)
    assert row.verdict == "HOLD" and seen["model"] == "openai/gpt-6"
    assert agent.WEB_SEARCH not in seen["tools"] and "thinking" not in seen and "fallbacks" not in seen
    assert seen["thread"] is False


def test_env_writer_updates_or_appends(tmp_path):
    f = tmp_path / ".env"
    f.write_text("A=1\nTELEGRAM_CHAT_ID=\n")
    telegram_setup._write_env("TELEGRAM_CHAT_ID", "123", f)
    telegram_setup._write_env("NEW", "x", f)
    assert f.read_text() == "A=1\nTELEGRAM_CHAT_ID=123\nNEW=x\n"


def test_structured_summary_is_parsed_and_stripped():
    text = ('## TLKM\nGood business.\nVERDICT: HOLD\n<summary>{"verdict": "hold", "fair_value_low": 3200, '
            '"fair_value_high": 3800, "buy_below": 2900, "triggers_firing": ["overvaluation", "PANIC"], '
            '"confidence": "Medium", "thesis": "Dominant telco with a fortress balance sheet."}</summary>')
    body, f = agent.parse_summary(text)
    assert "<summary>" not in body and body.endswith("VERDICT: HOLD")
    assert f == {"verdict": "HOLD", "fair_low": 3200.0, "fair_high": 3800.0, "buy_below": 2900.0,
                 "triggers": "OVERVALUATION", "confidence": "medium",
                 "thesis": "Dominant telco with a fortress balance sheet."}
    assert agent.parse_summary("no block\nVERDICT: BUY") == ("no block\nVERDICT: BUY", {})
    body, f = agent.parse_summary("x <summary>{not json}</summary>")
    assert body == "x" and f == {}
    _, f = agent.parse_summary('<summary>{"verdict": "BUY", "fair_value_low": null, "buy_below": "cheap"}</summary>')
    assert f["fair_low"] is None and f["buy_below"] is None
