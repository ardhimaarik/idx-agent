"""Read and update the keys you can manage from the dashboard Settings page.

Values live in backend/.env (git-ignored, chmod 600) so the CLI, the server and a restart all agree.
Secrets are never returned in full: only "set" plus the last 4 characters.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from .config import BASE_DIR, get_settings

ENV_FILE = BASE_DIR / ".env"
EXAMPLE_FILE = BASE_DIR / ".env.example"

# env var -> (Settings attribute, is_secret)
EDITABLE: dict[str, tuple[str, bool]] = {
    "LLM_PROVIDER": ("llm_provider", False),
    "ANTHROPIC_API_KEY": ("anthropic_api_key", True),
    "CLAUDE_MODEL": ("claude_model", False),
    "OPENROUTER_API_KEY": ("openrouter_api_key", True),
    "OPENROUTER_MODEL": ("openrouter_model", False),
    "LLM_BASE_URL": ("llm_base_url", False),
    "LLM_API_KEY": ("llm_api_key", True),
    "LLM_MODEL": ("llm_model", False),
    "TELEGRAM_BOT_TOKEN": ("telegram_bot_token", True),
    "TELEGRAM_CHAT_ID": ("telegram_chat_id", False),
}
DEFAULTS = {"LLM_PROVIDER": "auto", "CLAUDE_MODEL": "claude-opus-5-5", "OPENROUTER_MODEL": "anthropic/claude-opus-5.5"}


class EnvError(ValueError):
    pass


def mask(v: str | None) -> dict:
    v = v or ""
    return {"set": bool(v), "hint": f"…{v[-4:]}" if len(v) >= 12 else ("set" if v else "")}


def read() -> dict:
    """Current values; secrets masked."""
    cfg = get_settings()
    out = {}
    for key, (attr, secret) in EDITABLE.items():
        v = getattr(cfg, attr)
        out[key] = mask(v) if secret else (v or "")
    return out


def validate(key: str, value: str) -> str:
    value = value.strip()
    if "\n" in value or "\r" in value or "\x00" in value:
        raise EnvError(f"{key}: must be a single line")
    if key not in EDITABLE:
        raise EnvError(f"{key} cannot be set from the dashboard")
    if not value:
        return value
    if key == "LLM_PROVIDER" and value not in {"auto", "anthropic", "openrouter", "gateway"}:
        raise EnvError("LLM_PROVIDER must be auto, anthropic, openrouter or gateway")
    if key == "TELEGRAM_BOT_TOKEN" and not re.fullmatch(r"\d{5,}:[A-Za-z0-9_-]{30,}", value):
        raise EnvError("That doesn't look like a Telegram bot token (expected 123456789:ABC…)")
    if key == "TELEGRAM_CHAT_ID" and not re.fullmatch(r"-?\d{3,20}", value):
        raise EnvError("TELEGRAM_CHAT_ID must be a number")
    if key == "LLM_BASE_URL" and not re.fullmatch(r"https?://\S+", value):
        raise EnvError("LLM_BASE_URL must start with http:// or https://")
    if key.endswith("_MODEL") and not re.fullmatch(r"[\w.:/@~-]{2,120}", value):
        raise EnvError(f"{key}: unexpected characters in model id")
    if key.endswith(("_KEY", "_TOKEN")) and (" " in value or len(value) < 8):
        raise EnvError(f"{key}: looks incomplete")
    return value


def _write(updates: dict[str, str], path: Path) -> None:
    if not path.exists():
        if EXAMPLE_FILE.exists() and path == ENV_FILE:
            shutil.copy(EXAMPLE_FILE, path)
        else:
            path.touch()
    text = path.read_text()
    for key, value in updates.items():
        line = f"{key}={value}"
        pattern = rf"^{re.escape(key)}=.*$"
        if re.search(pattern, text, re.M):
            text = re.sub(pattern, lambda _m: line, text, flags=re.M)
        else:
            text = text.rstrip("\n") + ("\n" if text else "") + line + "\n"
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def update(values: dict[str, str | None], path: Path | None = None) -> list[str]:
    """values: KEY -> new value, "" or None clears it. Keys not present are left unchanged.
    Returns the keys whose value actually changed. Applies to the running process immediately."""
    cfg = get_settings()
    clean: dict[str, str] = {}
    for key, raw in values.items():
        clean[key] = validate(key, raw or "")
    changed = [k for k, v in clean.items() if (getattr(cfg, EDITABLE[k][0]) or "") != v]
    if not changed:
        return []
    _write({k: clean[k] for k in changed}, path or ENV_FILE)
    for k in changed:
        attr = EDITABLE[k][0]
        setattr(cfg, attr, clean[k] or DEFAULTS.get(k) or None)
    return changed


def write_raw(key: str, value: str, path: Path | None = None) -> None:
    """Used by the CLI (telegram-setup) for non-validated internal writes."""
    _write({key: value}, path or ENV_FILE)
