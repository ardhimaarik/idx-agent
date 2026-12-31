"""The 17:00 news brief. No network, no AI."""

import asyncio
import json
from datetime import date, timedelta
from email.utils import format_datetime
from types import SimpleNamespace as NS

import pandas as pd
import pytest

from idx_agent import actions, agent, data, news_brief as nb, picker, screener, telegram_bot as tb
from idx_agent.db import Research, now_wib, session


def item(title, hours_ago):
    return {"title": title, "source": "Kontan", "link": "x", "published": format_datetime(now_wib() - timedelta(hours=hours_ago))}


@pytest.fixture
def world(monkeypatch):
    rows = [{"ticker": "TLKM", "sector": "Communication Services", "fails": [], "fair": 200.0, "buy_below": 150.0}, {"ticker": "ADRO", "sector": "Energy", "fails": []},
            {"ticker": "BUMI", "sector": "Energy", "fails": ["debt"]}]
    screener.RESULT.write_text(json.dumps({"criteria": list(picker.SCALES), "ran_at": now_wib().isoformat(), "rows": rows}))
    today = now_wib().date()
    monkeypatch.setattr(data, "quote", lambda t: data.Quote(t, 5000.0, 5050.0, -1.0, 1.0, str(today)))
    up = pd.DataFrame({"close": [110.0, 100, 100, 100, 100, 100, 103]}, index=pd.date_range(end=today, periods=7))
    monkeypatch.setattr(data, "history_many", lambda ts, period: {"TLKM": up, "ADRO": up.assign(close=[100.0] * 6 + [98.0])})
    monkeypatch.setattr(data, "history", lambda s, period: None if s == "^GSPC" else up)
    monkeypatch.setattr(actions, "signals", lambda: {"source": "bibit", "rows": [{"ticker": "TLKM", "signal": "strong_buy"}, {"ticker": "ADRO", "signal": "wait"}]})
    monkeypatch.setattr(data, "news", lambda q, limit: [item(f"{q} baru", 2), item(f"{q} lama", 100), item("sama", 1)])


def test_monitors_what_passed_and_the_plan_but_not_failing_stocks(world):
    s = nb.stocks()
    assert s["TLKM"] == "Communication Services" and "BUMI" not in s and len(s) > 2


def test_old_and_repeated_headlines_are_dropped(world):
    h = nb.headlines({"TLKM": "Communication Services", "ADRO": "Energy"}, now_wib())
    assert "lama (" not in h
    assert h.count("sama (Kontan") == 1
    assert "TLKM: TLKM baru (Kontan" in h and "Energi: " in h and "[dunia]" in h
    assert "sama (" not in h.split("[sektor]")[0]  # a general headline is not news about the company


def test_only_titles_that_name_the_company_count_and_tips_are_dropped(monkeypatch):
    assert nb.is_about("TLKM", "Perusahaan Perseroan (Persero) PT Telekomunikasi Indonesia Tbk", "Telkom lepas Mediacast")
    assert nb.is_about("MIKA", "PT Mitra Keluarga Karyasehat Tbk", "Saham Mitra Keluarga naik")
    assert not nb.is_about("MIKA", "PT Mitra Keluarga Karyasehat Tbk", "Limbah Mika jadi media tanam")
    assert not nb.is_about("AADI", "PT Adaro Andalan Indonesia Tbk", "Rupiah tertekan")
    monkeypatch.setattr(data, "news", lambda q, limit: [item("Rekomendasi saham TLKM", 1), item("TLKM bagi dividen", 1)])
    assert [t for t, _ in nb.recent("TLKM", now_wib() - timedelta(hours=5))] == ["TLKM bagi dividen"]


def test_numbers_and_next_day_are_computed_without_ai(world, monkeypatch):
    monkeypatch.setattr(agent, "enabled", lambda: False)
    nb.run()
    text = nb.last_full()
    assert "PASAR HARI INI" in text and "TLKM +3,0%" in text and "Turun terbesar: ADRO -2,0%" in text
    assert "Beli kuat: TLKM" in text and "Tunggu, di atas nilai wajar: ADRO" in text and "kunci AI" in text
    assert "Emas 103 (+3,0%)" in text and "S&P" not in text  # missing data is left out


def test_every_stock_is_listed_under_its_sector_with_or_without_news(world, monkeypatch):
    report = ("Kamis, 31/12\n\n🌍 DUNIA\n- The Fed (Kontan, 1/1)\n\n🏭 PER SEKTOR\n- Energi: tarif baru: 0,5% (Ajaib, 1/1)\n\n🏢 PER SAHAM\n"
              "- TLKM: melepas Mediacast (Kontan, 1/1)\n\n👀 PERLU DIPANTAU BERIKUTNYA\n- Rapat BI (Kontan, 1/1)")
    monkeypatch.setattr(agent, "enabled", lambda: True)
    with session() as s:
        row = Research(ticker="MARKET", kind="news", content=report)
        s.add(row)
        s.commit()
        s.refresh(row)
    monkeypatch.setattr(agent, "news", lambda *a: row)
    brief, text = nb.run(), nb.last_full()
    assert "🌍 The Fed\n" in brief and "- TLKM: Melepas Mediacast\n" in brief and "👀 Rapat BI\n" in brief
    assert "▲ TLKM +3,0%" in brief and "▼ ADRO -2,0%" in brief and "Beli kuat: TLKM" in brief
    assert "Kontan" not in brief and "PER SEKTOR" not in brief and len(brief) < 600
    assert "🏭 ENERGI (rata-rata -2,0%)\nTarif baru: 0,5% (Ajaib, 1/1)\n- ADRO" in text
    assert "- TLKM ★ 103 (+3,0%, +3,0%), murah\n   📰 Melepas Mediacast (Kontan, 1/1)" in text
    assert all(f"- {t}" in text for t in nb.stocks()) and "tidak diperdagangkan" in text
    assert "Kamis, 31/12" not in text and text.index("DUNIA") < text.index("SAHAM ANDA") < text.index("PERLU DIPANTAU") < text.index("RENCANA BERIKUTNYA")
    with session() as s:
        assert s.get(Research, row.id).content == text


def test_a_closed_exchange_is_not_called_today(world):
    assert "bursa libur hari ini" in nb.market(data.quote("^JKSE"), {}, now_wib().date() + timedelta(days=1))


def test_next_weekday_and_dca(world):
    assert nb.next_weekday(date(2027, 1, 8)) == date(2027, 1, 11)
    assert "DCA simulasi" in nb.tomorrow(date(2027, 1, 1)) and "Tidak ada DCA" in nb.tomorrow(date(2027, 1, 13))


def test_an_ai_failure_still_sends_the_numbers(world, monkeypatch):
    def fail(*a):
        raise agent.AgentUnavailable("no credits")
    monkeypatch.setattr(agent, "enabled", lambda: True)
    monkeypatch.setattr(agent, "news", fail)
    text = nb.run()
    assert "no credits" in text and "IHSG 5.000 (-1,00%)" in text and "RENCANA BERIKUTNYA" in text


def test_the_news_agent_has_no_tools_uses_the_small_model_and_keeps_only_the_report(monkeypatch):
    seen = {}

    def runner(**kw):
        seen.update(kw)
        blocks = [NS(type="text", text=t) for t in ("Ini.\n<laporan>🌍 DUNIA\n- The Fed menahan bunga (Kontan, 30/12)\n</laporan> selesai",)]
        return NS(until_done=lambda: NS(stop_reason="end_turn", content=blocks, model="m"))
    llm = agent.LLM("openrouter", NS(beta=NS(messages=NS(tool_runner=runner))), "anthropic/x", True)
    monkeypatch.setattr(agent, "_llm", lambda: llm)
    row = agent.news("SYS", "{}")
    assert row.content == "🌍 DUNIA\n- The Fed menahan bunga (Kontan, 30/12)" and row.kind == "news"
    assert seen["tools"] == [] and seen["system"] == "SYS" and seen["model"] == "anthropic/claude-haiku-5.5"


def test_long_messages_split_between_lines_and_arrive_in_order(monkeypatch):
    text = "\n\n".join(f"{i} " + "x" * 1500 for i in range(6))
    parts = tb._parts(text)
    assert all(len(p) <= 3900 for p in parts) and "\n\n".join(parts) == text and len(tb._parts("y" * 9000)) == 3
    sent = []

    async def go():
        async def send_message(chat_id, text):
            await asyncio.sleep(0.02 if not sent else 0)
            sent.append(text)
        monkeypatch.setattr(tb, "_app", NS(bot=NS(send_message=send_message)))
        monkeypatch.setattr(tb, "_loop", asyncio.get_running_loop())
        monkeypatch.setattr(tb.get_settings(), "telegram_chat_id", "1")
        tb._send(text)
        await asyncio.sleep(0.1)
    asyncio.run(go())
    assert sent == parts


def test_the_short_brief_puts_your_own_stocks_first_and_stops_at_five(world, monkeypatch):
    monkeypatch.setattr(nb.shariah, "targets", lambda: {"TLKM": 10.0})
    monkeypatch.setattr(nb.bibit, "summary", lambda: {"positions": [{"ticker": "ADRO"}]})
    news = {t: f"{t} naik ke Rp24.090. Kedua (Kontan, 1/1)." for t in ("AAAA", "BBBB", "CCCC", "DDDD", "TLKM", "EEEE", "ADRO")}
    text = nb.short(now_wib(), None, dict.fromkeys(news, "Energy"), {}, "", news, "", "judul\n- Tidak ada DCA\nakhir")
    assert "- ADRO: ADRO naik ke Rp24.090\n- TLKM: " in text and "- Ada kabar juga: DDDD, EEEE" in text and "Kedua" not in text
