"""Configuration and local storage for ADLP-LFCC."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
from typing import Any

APP_NAME = "ADLP-LFCC"
DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"
DEFAULT_REASONING = "low"
REASONING_CHOICES = ("none", "low", "high", "max")
MODEL_CHOICES = ("deepseek-flash", "deepseek-v4-pro")


def data_dir() -> Path:
    """Return the per-user data directory; ADLP_LFCC_HOME is a test/portable override."""
    override = os.environ.get("ADLP_LFCC_HOME", "").strip()
    if override:
        return Path(override).expanduser()
    appdata = os.environ.get("APPDATA", "").strip()
    if appdata:
        return Path(appdata) / APP_NAME
    return Path.home() / ".adlp-lfcc"


def config_path() -> Path:
    return data_dir() / "config.json"


def _bool(value: Any, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _clean_base_url(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return DEFAULT_BASE_URL
    raw = value.strip().rstrip("/")
    if not raw.lower().startswith(("http://", "https://")):
        raw = "https://" + raw
    return raw


@dataclass(slots=True)
class AppConfig:
    """Settings saved in the per-user ADLP-LFCC config.json."""
    api_key: str = ""
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    reasoning_effort: str = DEFAULT_REASONING
    max_steps: int = 24
    confirm_sensitive: bool = True
    auto_screen: bool = True
    voice_enabled: bool = True
    tts_enabled: bool = False

    @classmethod
    def load(cls, path: Path | str | None = None) -> "AppConfig":
        target = Path(path) if path is not None else config_path()
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, ValueError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        effort = raw.get("reasoning_effort")
        model = raw.get("model")
        max_steps = raw.get("max_steps")
        if not isinstance(max_steps, int) or isinstance(max_steps, bool):
            max_steps = 24
        return cls(
            api_key=raw.get("api_key") if isinstance(raw.get("api_key"), str) else "",
            base_url=_clean_base_url(raw.get("base_url")),
            model=model.strip() if isinstance(model, str) and model.strip() else DEFAULT_MODEL,
            reasoning_effort=effort if effort in REASONING_CHOICES else DEFAULT_REASONING,
            max_steps=max(1, min(60, max_steps)),
            confirm_sensitive=_bool(raw.get("confirm_sensitive"), True),
            auto_screen=_bool(raw.get("auto_screen"), True),
            voice_enabled=_bool(raw.get("voice_enabled"), True),
            tts_enabled=_bool(raw.get("tts_enabled"), False),
        )

    def save(self, path: Path | str | None = None) -> Path:
        target = Path(path) if path is not None else config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n"
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, target)
        return target

    def effective_api_key(self) -> str:
        """Environment variables win over the locally saved key."""
        for name in ("DEEPSEEK_API_KEY", "ADLP_LFCC_API_KEY"):
            candidate = os.environ.get(name, "").strip()
            if candidate:
                return candidate
        return self.api_key.strip()

    def key_source(self) -> str:
        for name in ("DEEPSEEK_API_KEY", "ADLP_LFCC_API_KEY"):
            if os.environ.get(name, "").strip():
                return name
        return "config" if self.api_key.strip() else "missing"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def mask_secret(value: str) -> str:
    """A display-only mask; never use this in requests."""
    if not value:
        return ""
    if len(value) <= 8:
        return "•" * len(value)
    return f"{value[:3]}…{value[-3:]}"
