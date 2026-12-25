"""Tiny file logging helper used by the live runtime (never logs secrets)."""
from __future__ import annotations

import time

from .config import data_dir


def write_log(text: str) -> None:
    try:
        logs = data_dir() / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        with (logs / "live.log").open("a", encoding="utf-8") as handle:
            handle.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + text.rstrip() + "\n")
    except OSError:
        pass
