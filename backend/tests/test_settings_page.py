"""Dashboard Settings: keys saved to .env (masked on read), local-only API, Telegram pairing. No network."""

import asyncio
import stat
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from idx_agent import api, envfile, telegram_bot
from idx_agent.config import get_settings

TOKEN = "123456789:" + "A" * 35  # fake, well-formed


@pytest.fixture
def env(tmp_path, monkeypatch):
    cfg = get_settings()
    for _key, (attr, _s) in envfile.EDITABLE.items():
        monkeypatch.setattr(cfg, attr, getattr(cfg, attr))  # restored after the test
    p = tmp_path / ".env"
    p.write_text("API_PORT=8000\nTELEGRAM_CHAT_ID=\n")
    monkeypatch.setattr(envfile, "ENV_FILE", p)
    monkeypatch.setattr(telegram_bot, "restart", lambda: asyncio.sleep(0))
    return p


@pytest.fixture
def client():
    return TestClient(api.app)  # no `with`: skips lifespan (scheduler, bot)


def test_update_writes_env_masks_and_applies_live(env):
    changed = envfile.update({"OPENROUTER_API_KEY": "sk-or-v1-abcdefghijklmnop", "TELEGRAM_CHAT_ID": "987654"})
    assert set(changed) == {"OPENROUTER_API_KEY", "TELEGRAM_CHAT_ID"}
    text = env.read_text()
    assert "OPENROUTER_API_KEY=sk-or-v1-abcdefghijklmnop" in text and "TELEGRAM_CHAT_ID=987654" in text
    assert "API_PORT=8000" in text  # other lines untouched
    assert stat.S_IMODE(env.stat().st_mode) == 0o600
    shown = envfile.read()
    assert shown["OPENROUTER_API_KEY"] == {"set": True, "hint": "…mnop"}
    assert get_settings().openrouter_api_key == "sk-or-v1-abcdefghijklmnop"  # live, no restart
    assert envfile.update({"OPENROUTER_API_KEY": "sk-or-v1-abcdefghijklmnop"}) == []  # unchanged
    envfile.update({"OPENROUTER_API_KEY": None})
    assert get_settings().openrouter_api_key is None and "OPENROUTER_API_KEY=\n" in env.read_text()


@pytest.mark.parametrize("key,value", [
    ("TELEGRAM_BOT_TOKEN", "not-a-token"), ("TELEGRAM_CHAT_ID", "abc"), ("LLM_PROVIDER", "gpt"),
    ("LLM_BASE_URL", "ftp://x"), ("ANTHROPIC_API_KEY", "sk\nEVIL=1"), ("DATABASE_URL", "sqlite://"),
])
def test_bad_values_are_rejected(env, key, value):
    with pytest.raises(envfile.EnvError):
        envfile.update({key: value})
    assert "EVIL" not in env.read_text()


def test_api_never_returns_secrets(env, client):
    envfile.update({"TELEGRAM_BOT_TOKEN": TOKEN})
    r = client.get("/api/config")
    assert r.status_code == 200 and TOKEN not in r.text
    assert r.json()["values"]["TELEGRAM_BOT_TOKEN"] == {"set": True, "hint": "…AAAA"}


def test_api_put_saves_and_rejects_foreign_origin_or_non_json(env, client):
    r = client.put("/api/config", json={"values": {"OPENROUTER_MODEL": "openai/gpt-6"}},
                   headers={"origin": "http://localhost:3000"})
    assert r.status_code == 200 and r.json()["changed"] == ["OPENROUTER_MODEL"]
    r = client.put("/api/config", json={"values": {"LLM_BASE_URL": "https://evil.example"}},
                   headers={"origin": "https://evil.example"})
    assert r.status_code == 403
    r = client.put("/api/config", content='{"values": {"LLM_MODEL": "x1"}}', headers={"content-type": "text/plain"})
    assert r.status_code == 415
    r = client.put("/api/config", json={"values": {"TELEGRAM_BOT_TOKEN": "bad"}})
    assert r.status_code == 400
    assert "evil" not in env.read_text()


def test_pairing_code_links_only_the_chat_that_sends_it(env, monkeypatch):
    replies = []

    def update_for(chat_id):
        msg = NS(reply_text=lambda t: replies.append((chat_id, t)) or asyncio.sleep(0))
        return NS(effective_chat=NS(id=chat_id), message=msg, effective_message=msg)

    code = telegram_bot.new_pairing_code()
    asyncio.run(telegram_bot.cmd_start(update_for(111), NS(args=["000000" if code != "000000" else "111111"])))
    assert not get_settings().telegram_chat_id  # wrong code: not paired
    asyncio.run(telegram_bot.cmd_start(update_for(222), NS(args=[code])))
    assert get_settings().telegram_chat_id == "222" and "TELEGRAM_CHAT_ID=222" in env.read_text()
    assert "Paired" in replies[-1][1]
    asyncio.run(telegram_bot.cmd_start(update_for(333), NS(args=[code])))  # code is single-use
    assert get_settings().telegram_chat_id == "222"
