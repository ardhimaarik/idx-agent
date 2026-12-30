"""The bot keeps retrying after a network failure at startup; a bad token is not retried (no network)."""

import asyncio
from types import SimpleNamespace as NS

from telegram.error import InvalidToken, NetworkError

from idx_agent import telegram_bot as tb
from idx_agent.config import get_settings


def _fake_builder(failures: list[Exception]):
    class App:
        bot = NS(username="testbot")
        updater = NS(start_polling=lambda **k: asyncio.sleep(0), stop=lambda: asyncio.sleep(0))

        def add_handler(self, h): pass
        async def initialize(self):
            if failures:
                raise failures.pop(0)
        async def start(self): pass
        async def stop(self): pass
        async def shutdown(self): pass

    return lambda: NS(token=lambda t: NS(build=lambda: App()))


def test_network_failure_retries_until_connected(monkeypatch):
    monkeypatch.setattr(get_settings(), "telegram_bot_token", "123:abc")
    monkeypatch.setattr(tb.Application, "builder", _fake_builder([NetworkError("down"), NetworkError("down")]))
    monkeypatch.setattr(tb, "RETRY_SECONDS", 0.01)

    async def go():
        assert await tb.start() is None and "NetworkError" in tb.info()["error"]
        for _ in range(100):
            if tb.info()["running"]:
                break
            await asyncio.sleep(0.01)
        running = tb.info()["running"]
        await tb.stop()
        return running

    assert asyncio.run(go()) is True
    assert tb.info()["error"] is None


def test_invalid_token_is_not_retried(monkeypatch):
    monkeypatch.setattr(get_settings(), "telegram_bot_token", "123:bad")
    monkeypatch.setattr(tb.Application, "builder", _fake_builder([InvalidToken("bad")]))
    monkeypatch.setattr(tb, "RETRY_SECONDS", 0.01)

    async def go():
        await tb.start()
        await asyncio.sleep(0.05)
        out = tb.info()["running"], tb._retry_task
        await tb.stop()
        return out

    assert asyncio.run(go()) == (False, None)
