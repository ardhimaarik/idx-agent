"""`idx-agent telegram-setup`: check the bot token, find your chat id, send a test message.

Run it while `idx-agent serve` is stopped (both poll Telegram for updates).
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from telegram import Bot
from telegram.error import InvalidToken, TelegramError

from .config import get_settings

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def _write_env(key: str, value: str, path: Path = ENV_FILE) -> None:
    from .envfile import write_raw
    write_raw(key, value, path)


async def _wait_for_chat(bot: Bot, seconds: int) -> tuple[int, str] | None:
    offset = None
    loop = asyncio.get_running_loop()
    end = loop.time() + seconds
    while loop.time() < end:
        for u in await bot.get_updates(offset=offset, timeout=10, allowed_updates=["message"]):
            offset = u.update_id + 1
            if u.effective_chat:
                c = u.effective_chat
                return c.id, c.full_name or c.title or str(c.id)
    return None


async def _setup(wait: int) -> str:
    cfg = get_settings()
    token = cfg.telegram_bot_token
    if not token:
        return ("TELEGRAM_BOT_TOKEN is not set.\n"
                "1. In Telegram, open @BotFather → /newbot → pick a name and a username ending in 'bot'.\n"
                "2. Copy the token it gives you into backend/.env as TELEGRAM_BOT_TOKEN=...\n"
                "3. Run `uv run idx-agent telegram-setup` again.")
    out = []
    async with Bot(token) as bot:
        try:
            me = await bot.get_me()
        except InvalidToken:
            return "Telegram rejected the token. Copy it again from @BotFather (/mybots → API Token)."
        except TelegramError as e:
            return f"Could not reach Telegram: {e}"
        out.append(f"✓ Token OK: @{me.username} ({me.first_name})")
        chat_id = cfg.telegram_chat_id
        if not chat_id:
            await bot.delete_webhook()
            print(f"Open https://t.me/{me.username} and send it any message (e.g. /start). "
                  f"Waiting up to {wait}s…", flush=True)
            found = await _wait_for_chat(bot, wait)
            if not found:
                return "\n".join(out + ["✗ No message received. Send the bot a message and run this again."])
            chat_id, who = str(found[0]), found[1]
            _write_env("TELEGRAM_CHAT_ID", chat_id)  # chmod 600 via envfile
            out.append(f"✓ Chat found: {who} (id {chat_id}) — saved TELEGRAM_CHAT_ID to backend/.env")
        try:
            await bot.send_message(chat_id=chat_id, text="✅ IDX Agent is connected. Start the app with "
                                                          "`idx-agent serve`, then send /help here.")
        except TelegramError as e:
            return "\n".join(out + [f"✗ Could not message chat {chat_id}: {e}. Send the bot /start first, "
                                    "or clear TELEGRAM_CHAT_ID and run this again."])
        out.append(f"✓ Test message sent to chat {chat_id}")
    out.append("Done. Start the app with `uv run idx-agent serve`; only this chat can control the bot.")
    return "\n".join(out)


def run(wait: int = 120) -> str:
    return asyncio.run(_setup(wait))
