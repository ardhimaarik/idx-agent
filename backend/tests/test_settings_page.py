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


@pytest.fixture
def paper():
    from idx_agent import broker
    from idx_agent.db import PERSISTED_SETTINGS, Setting, session
    cfg = get_settings()
    old = cfg.starting_cash, cfg.monthly_contribution
    broker.reset_account()
    yield
    cfg.starting_cash, cfg.monthly_contribution = old
    with session() as s:
        for k in ("starting_cash", "monthly_contribution"):
            assert k in PERSISTED_SETTINGS
            if row := s.get(Setting, k):
                s.delete(row)
        s.commit()
    broker.reset_account()


def test_paper_money_applies_now_while_the_account_is_unused(client, paper):
    r = client.put("/api/paper", json={"starting_cash": 50_000_000, "monthly_contribution": 5_000_000}).json()
    assert r == {"starting_cash": 50_000_000, "monthly_contribution": 5_000_000, "started": False}
    pf = client.get("/api/portfolio").json()
    assert pf["cash"] == pf["equity"] == pf["invested"] == 50_000_000 and pf["return_pct"] == 0


def test_a_started_account_keeps_its_starting_balance_until_the_next_reset(client, paper):
    from idx_agent import dca
    client.put("/api/paper", json={"starting_cash": 10_000_000, "monthly_contribution": 5_000_000})
    dca._deposit("2026-12")
    r = client.put("/api/paper", json={"starting_cash": 90_000_000, "monthly_contribution": 7_000_000}).json()
    assert r["started"] and client.get("/api/portfolio").json()["cash"] == 15_000_000  # history isn't rewritten
    dca._deposit("2027-01")
    assert client.get("/api/portfolio").json()["cash"] == 22_000_000  # the monthly amount counts from the next DCA
    assert client.post("/api/reset").json()["cash"] == 90_000_000


@pytest.mark.parametrize("bad", [{"starting_cash": -1}, {"monthly_contribution": -5}, {"starting_cash": 2e12},
                                 {"starting_cash": 0, "monthly_contribution": 0}])
def test_paper_money_is_checked(client, paper, bad):
    before = client.get("/api/portfolio").json()["cash"]
    assert client.put("/api/paper", json={"starting_cash": 1e6, "monthly_contribution": 1e6} | bad).status_code in (400, 422)
    assert client.get("/api/portfolio").json()["cash"] == before


def test_pages_opened_together_right_after_a_reset(paper):
    from concurrent.futures import ThreadPoolExecutor

    from idx_agent import broker, reserve
    for _ in range(20):
        broker.reset_account()  # deletes the reserve row; the first page to load creates it again
        with ThreadPoolExecutor(8) as pool:
            assert {st.level for st in pool.map(lambda _: reserve.state(), range(8))} == {0}
