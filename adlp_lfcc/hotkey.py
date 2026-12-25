"""Tiny Windows global-hotkey helper (no keyboard hook, no extra packages)."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import threading
from typing import Callable


WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000


class GlobalHotkey:
    """Register a system-wide hotkey on a private message-loop thread."""

    def __init__(self, callback: Callable[[], None], *, modifiers: int = MOD_CONTROL | MOD_ALT | MOD_NOREPEAT,
                 virtual_key: int = 0x20, hotkey_id: int = 0xAD01):
        self.callback = callback
        self.modifiers = modifiers
        self.virtual_key = virtual_key
        self.hotkey_id = hotkey_id
        self.ok = False
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._thread_id: int | None = None
        self._stop_requested = False

    def start(self, timeout: float = 1.5) -> bool:
        if self._thread is not None:
            return self.ok
        self._thread = threading.Thread(target=self._run, name="ADLP-LFCC hotkey", daemon=True)
        self._thread.start()
        self._ready.wait(timeout)
        return self.ok

    def _run(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._thread_id = int(kernel32.GetCurrentThreadId())
        user32.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
        user32.RegisterHotKey.restype = wintypes.BOOL
        user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
        user32.GetMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
        user32.GetMessageW.restype = ctypes.c_int
        user32.PostThreadMessageW.argtypes = (wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        try:
            self.ok = bool(user32.RegisterHotKey(None, self.hotkey_id, self.modifiers, self.virtual_key))
        except Exception:
            self.ok = False
        self._ready.set()
        if not self.ok:
            return
        try:
            message = wintypes.MSG()
            while not self._stop_requested:
                result = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
                if result <= 0:
                    break
                if message.message == WM_HOTKEY and int(message.wParam) == self.hotkey_id:
                    try:
                        self.callback()
                    except Exception:
                        pass
        finally:
            try:
                user32.UnregisterHotKey(None, self.hotkey_id)
            except Exception:
                pass

    def stop(self) -> None:
        self._stop_requested = True
        if self._thread_id is not None:
            try:
                user32 = ctypes.WinDLL("user32")
                user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            except Exception:
                pass
        self._thread = None
        self.ok = False
