"""Live Loop runtime and the stdin/stdout bridge to the native WPF layer.

Python owns ears (VAD + ASR), screen sampling, the DeepSeek loop and hands.
The WPF process owns only rendering and direct in-window input.  No browser and
no Tk widgets are involved.  Protocol: UTF-8 JSON lines, UI -> Python on stdout
and Python -> UI on stdin.
"""
from __future__ import annotations

import ctypes
import dataclasses
import json
import os
from pathlib import Path
import subprocess
import threading
import time
from typing import Any

from .audio import VoiceListener
from .config import (
    AppConfig, DEFAULT_BASE_URL, DEFAULT_MODEL, MODEL_CHOICES, REASONING_CHOICES,
)
from .hotkey import GlobalHotkey
from .live_session import LiveSession, new_live_conversation
from .logutil import write_log
from .screen_stream import ScreenStream
from .speech import Speaker
from .takeover import InputTakeover
from .tools import enable_dpi_awareness

PROJECT_ROOT = Path(__file__).resolve().parent.parent
UI_EXE = PROJECT_ROOT / "native" / "AuroraLayer.exe"

DEFAULT_CAPTION = "我一直在看屏幕。说一句就行。"


def _b(value: Any) -> bool:
    return value if isinstance(value, bool) else False


class LiveRuntime:
    """Own everything except pixels; talk to the WPF layer over JSON lines."""

    def __init__(self) -> None:
        self.config = AppConfig.load()
        self.screen = ScreenStream(view_width=1440, fps=4.0, history_seconds=20.0)
        self.session = LiveSession(self.config, self.screen)
        self.voice = VoiceListener(self._on_voice_audio, self._on_voice_partial)
        self.speaker = Speaker()
        self._tts_active = False
        self._voice_preloading = False
        self.speaker.on_active = self._on_tts_active
        self.speaker.on_prepared = self._on_voice_prepared
        self.watcher = InputTakeover(self.session.request_takeover)
        self.watcher.automation = self.session.automation
        self.session.input_watcher = self.watcher
        self.hotkey = GlobalHotkey(self._on_hotkey)

        self._proc: subprocess.Popen[str] | None = None
        self._write_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._stop_lock = threading.Lock()
        self._stopped = False
        self._sender_thread: threading.Thread | None = None
        self._reader_thread: threading.Thread | None = None
        self._err_thread: threading.Thread | None = None
        self._ui_ready = threading.Event()
        self._last_state: dict[str, Any] = {}
        self._last_action_seq = 0
        self._last_change_seq = 0
        self._last_confirm_id = ""
        self._started_at = time.time()
        self._after_ready_once = False
        # Test-only observability: ADLP_DEBUG_STATE_FILE records non-secret UI events as NDJSON.
        self._debug_state_path = os.environ.get("ADLP_DEBUG_STATE_FILE", "").strip()

    # --------------------------------------------------------------- lifecycle
    def start(self) -> None:
        if not UI_EXE.exists():
            write_log("native UI executable missing: " + str(UI_EXE))
            raise RuntimeError("找不到 native\\AuroraLayer.exe（请先编译 WPF 渲染层）。")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._proc = subprocess.Popen(
            [str(UI_EXE)], cwd=str(PROJECT_ROOT), stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
            errors="replace", bufsize=1, creationflags=flags,
        )
        self._reader_thread = threading.Thread(target=self._read_ui_stdout, name="ADLP-LFCC native UI reader", daemon=True)
        self._err_thread = threading.Thread(target=self._read_ui_stderr, name="ADLP-LFCC native UI stderr", daemon=True)
        self._reader_thread.start()
        self._err_thread.start()

        # Let the WPF windows apply WDA capture exclusion before the eye thread starts.
        if not self._ui_ready.wait(4.0):
            write_log("native UI did not report ready within 4s; continuing without the handshake")
        self._apply_speech_config()
        self.screen.start()
        self.voice.start()
        self._sync_voice_mute()
        self.watcher.start()
        self.watcher.ready.wait(1.0)
        if not self.watcher.ok:
            write_log("input takeover hook not available; HUD Stop button still works")
        self.session.start()
        try:
            self.hotkey.start()
        except Exception as exc:
            write_log("global hotkey start failed: " + str(exc))
        self._sender_thread = threading.Thread(target=self._sender_loop, name="ADLP-LFCC UI state sender", daemon=True)
        self._sender_thread.start()

    def wait(self) -> None:
        self._stop_event.wait()

    def request_stop(self) -> None:
        with self._stop_lock:
            if self._stopped:
                return
            self._stopped = True
            self._stop_event.set()

    def shutdown(self) -> None:
        self.request_stop()
        for closer in (self.hotkey.stop, self.session.stop, self.voice.stop, self.screen.stop,
                       self.watcher.stop, self.speaker.stop):
            try:
                closer()
            except Exception:
                pass
        self._send({"t": "quit"})
        proc = self._proc
        if proc is not None:
            try:
                proc.wait(timeout=2.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        for thread in (self._sender_thread, self._reader_thread, self._err_thread):
            if thread is not None:
                thread.join(timeout=1.0)

    # --------------------------------------------------------------- UI bridge
    def _send(self, payload: dict[str, Any]) -> bool:
        proc = self._proc
        if proc is None or proc.poll() is not None or proc.stdin is None:
            return False
        line = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
        if self._debug_state_path and payload.get("t") in ("state", "action", "change", "confirm", "confirm_clear", "toast"):
            try:
                trace = dict(payload)
                trace["_time"] = round(time.time(), 3)
                with open(self._debug_state_path, "a", encoding="utf-8") as handle:
                    handle.write(json.dumps(trace, ensure_ascii=False) + "\n")
            except Exception:
                pass
        try:
            with self._write_lock:
                proc.stdin.write(line)
                proc.stdin.flush()
            return True
        except Exception as exc:
            write_log("UI send failed: " + str(exc))
            return False

    def _toast(self, text: str) -> None:
        self._send({"t": "toast", "text": text})

    def _read_ui_stderr(self) -> None:
        proc = self._proc
        if proc is None or proc.stderr is None:
            return
        try:
            for line in proc.stderr:
                if line.strip():
                    write_log("AuroraLayer: " + line.rstrip()[:800])
        except Exception:
            pass

    def _read_ui_stdout(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        try:
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(message, dict):
                    continue
                try:
                    self._on_ui_message(message)
                except Exception:
                    write_log("UI message handler failed:\n" + __import__("traceback").format_exc())
        except Exception as exc:
            write_log("UI reader failed: " + str(exc))
        finally:
            # If UI dies, do not leave orphan screen capture/voice threads.
            if not self._stop_event.is_set():
                write_log("native UI closed stdout; stopping runtime")
                self.request_stop()

    def _on_ui_message(self, message: dict[str, Any]) -> None:
        kind = message.get("t")
        if kind == "ready":
            self._ui_ready.set()
            if not self._after_ready_once:
                self._after_ready_once = True
                if not self.config.effective_api_key():
                    self._send_settings_data()
            return
        if kind == "submit_text":
            if self._voice_preloading:
                self._toast("语音预载中…")
                return
            text = message.get("text")
            if isinstance(text, str):
                self.session.submit_text(text)
            return
        if kind == "takeover":
            self.session.request_takeover()
            return
        if kind == "toggle_voice":
            self._toggle_voice()
            return
        if kind == "settings_request":
            self._send_settings_data()
            return
        if kind == "test_connection":
            self._test_connection(message.get("config"))
            return
        if kind == "save_settings":
            self._save_settings(message.get("config"))
            return
        if kind == "confirm":
            confirm_id = message.get("id")
            if isinstance(confirm_id, str):
                self.session.resolve_confirm(confirm_id, bool(message.get("allow")))
            return
        if kind == "clear_conversation":
            self._clear_conversation()
            return
        if kind == "focus_window":
            title = message.get("title")
            if isinstance(title, str) and title.startswith("ADLP-LFCC"):
                self._focus_window_later(title)
            return
        if kind == "quit":
            self.request_stop()
            return

    # ------------------------------------------------------------- window focus
    def _focus_window(self, title: str) -> bool:
        """Bring one of our WPF dialogs to the foreground via ctypes.

        A WPF UI-thread AttachThreadInput call returned false in real testing, but the
        same call from a plain Python thread succeeds. So the UI asks us to do it here.
        """
        try:
            import win32gui
            import win32process
            hwnd = win32gui.FindWindow(None, title)
            if not hwnd or not win32gui.IsWindowVisible(hwnd):
                return False
            if win32gui.GetForegroundWindow() == hwnd:
                return True
            fg = win32gui.GetForegroundWindow()
            fg_thread = win32process.GetWindowThreadProcessId(fg)[0] if fg else 0
            cur_thread = int(ctypes.windll.kernel32.GetCurrentThreadId())
            user32 = ctypes.windll.user32
            user32.AttachThreadInput.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_int]
            user32.AttachThreadInput.restype = ctypes.c_int
            attached = bool(user32.AttachThreadInput(cur_thread, fg_thread, 1)) if fg_thread else False
            try:
                user32.BringWindowToTop(ctypes.c_void_p(hwnd))
                user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
                user32.SetForegroundWindow.restype = ctypes.c_bool
                user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
            finally:
                if attached:
                    user32.AttachThreadInput(cur_thread, fg_thread, 0)
            got = win32gui.GetForegroundWindow() == hwnd
            if not got:
                # alt-tap fallback
                user32.keybd_event(0x12, 0, 0, 0)
                user32.keybd_event(0x12, 0, 2, 0)
                user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
                got = win32gui.GetForegroundWindow() == hwnd
            write_log("focus_window %s -> %s" % (title, "ok" if got else "failed"))
            return got
        except Exception as exc:
            write_log("focus_window failed: " + str(exc))
            return False

    def _focus_window_later(self, title: str) -> None:
        def work() -> None:
            for delay in (0.12, 0.25, 0.45):
                time.sleep(delay)
                if self._focus_window(title):
                    return
        threading.Thread(target=work, daemon=True, name="ADLP-LFCC focus window").start()

    # --------------------------------------------------------------- config ops
    def _settings_payload(self) -> dict[str, Any]:
        cfg = self.config
        return {
            "api_key": cfg.effective_api_key(),
            "key_source": cfg.key_source(),
            "base_url": cfg.base_url, "model": cfg.model, "reasoning_effort": cfg.reasoning_effort,
            "max_steps": cfg.max_steps, "confirm_sensitive": cfg.confirm_sensitive,
            "voice_enabled": cfg.voice_enabled, "tts_enabled": cfg.tts_enabled,
            "models": list(MODEL_CHOICES), "efforts": list(REASONING_CHOICES),
        }

    def _send_settings_data(self) -> None:
        self._send({"t": "settings_data", "config": self._settings_payload()})

    def _config_from_payload(self, payload: Any) -> AppConfig:
        if not isinstance(payload, dict):
            raise ValueError("settings payload missing")
        current = self.config
        key = str(payload.get("api_key") or "").strip() or current.api_key
        base = str(payload.get("base_url") or "").strip().rstrip("/")
        if not base.lower().startswith(("http://", "https://")):
            raise ValueError("Base URL 需要 http:// 或 https:// 开头")
        model = str(payload.get("model") or current.model).strip()
        if not model:
            model = DEFAULT_MODEL
        effort = str(payload.get("reasoning_effort") or current.reasoning_effort)
        if effort not in REASONING_CHOICES:
            effort = "low"
        try:
            steps = int(payload.get("max_steps", current.max_steps))
        except (TypeError, ValueError):
            steps = current.max_steps
        steps = max(1, min(60, steps))
        return AppConfig(api_key=key, base_url=base or DEFAULT_BASE_URL, model=model,
                         reasoning_effort=effort, max_steps=steps,
                         confirm_sensitive=bool(payload.get("confirm_sensitive", current.confirm_sensitive)),
                         auto_screen=current.auto_screen,
                         voice_enabled=bool(payload.get("voice_enabled", current.voice_enabled)),
                         tts_enabled=bool(payload.get("tts_enabled", current.tts_enabled)))

    def _save_settings(self, payload: Any) -> None:
        try:
            cfg = self._config_from_payload(payload)
            cfg.save()
        except Exception as exc:
            self._send({"t": "settings_error", "text": "保存失败：" + str(exc)[:200]})
            return
        self.config = cfg
        self.session.set_config(cfg)
        self._sync_voice_mute()
        self._apply_speech_config()
        self._send({"t": "settings_saved"})
        self._toast("设置已保存，下一句就生效。")

    def _toggle_voice(self) -> None:
        self.config = dataclasses.replace(self.config, voice_enabled=not self.config.voice_enabled)
        self.session.set_config(self.config)
        self._sync_voice_mute()
        try:
            self.config.save()
        except Exception:
            pass
        self._toast("语音聆听已开启" if self.config.voice_enabled else "已静音，点麦克风恢复")

    def _on_voice_audio(self, wav: bytes) -> None:
        if self._voice_preloading:
            return
        self.session.submit_audio(wav)

    def _on_voice_partial(self, wav: bytes) -> None:
        if self._voice_preloading:
            return
        self.session.submit_audio(wav, partial=True)

    def _on_tts_active(self, active: bool) -> None:
        """Called by the speech player: mute VAD while the baiz voice is audible."""
        self._tts_active = bool(active)
        self._sync_voice_mute()

    def _on_voice_prepared(self, ok: bool) -> None:
        if not self._voice_preloading:
            return
        self._voice_preloading = False
        with self.session.lock:
            if self.session.phase == "preloading":
                self.session.phase = "idle"
                self.session.caption = "语音已就绪。" if ok else "语音预载失败，可继续用系统声音。"
        self._sync_voice_mute()
        self._toast("语音已就绪" if ok else "语音预载失败")

    def _begin_voice_preload(self) -> None:
        if self._voice_preloading:
            return
        self._voice_preloading = True
        with self.session.lock:
            if self.session.phase not in ("thinking", "acting", "transcribing", "confirming", "preempting"):
                self.session.phase = "preloading"
                self.session.caption = "语音预载中…"
                self.session.assistant = ""
                self.session.action = None
        self._sync_voice_mute()

    def _sync_voice_mute(self) -> None:
        try:
            self.voice.set_muted(bool(self._tts_active or self._voice_preloading or not self.config.voice_enabled))
        except Exception:
            pass

    def _apply_speech_config(self) -> None:
        enabled = bool(self.config.tts_enabled and self.speaker.ok)
        self.session.speech_enabled = enabled
        self.session.speaker = self.speaker if enabled else None
        if enabled:
            if not self.speaker.voice_ready and not self.speaker.voice_failed:
                self._begin_voice_preload()
                self.speaker.prepare_voice()
        else:
            if self._voice_preloading:
                self._voice_preloading = False
                with self.session.lock:
                    if self.session.phase == "preloading":
                        self.session.phase = "idle"
                        self.session.caption = DEFAULT_CAPTION
            try:
                self.speaker.stop()
            except Exception:
                pass
        self._sync_voice_mute()

    def _test_connection(self, payload: Any) -> None:
        def work() -> None:
            try:
                cfg = self._config_from_payload(payload)
                from .api import DeepSeekClient
                client = DeepSeekClient(api_key=cfg.effective_api_key(), base_url=cfg.base_url,
                                        model=cfg.model, reasoning_effort=cfg.reasoning_effort, timeout=30)
                models = client.test_connection()
                text = "连接成功" + (" · " + "、".join(models[:4]) if models else "")
                self._send({"t": "test_result", "ok": True, "text": text})
            except Exception as exc:
                self._send({"t": "test_result", "ok": False, "text": "连接失败：" + str(exc)[:160]})
        threading.Thread(target=work, daemon=True).start()

    def _clear_conversation(self) -> None:
        if self._voice_preloading:
            self._toast("语音预载中…")
            return
        if self.session.snapshot().get("busy"):
            self._toast("还在做事。先点停止或碰一下鼠标。")
            return
        with self.session.lock:
            self.session.conversation = new_live_conversation(self.screen.view_width, self.screen.view_height)
            self.session.caption = DEFAULT_CAPTION
            self.session.heard = ""
            self.session.assistant = ""
            self.session.phase = "idle"
            self.session.action = None
            self.session.change = None
        self._toast("已开始新会话")

    # --------------------------------------------------------------- state pump
    def _build_state(self) -> dict[str, Any]:
        snap = self.session.snapshot()
        voice_stats = self.voice.stats()
        screen_stats = self.screen.stats()
        return {
            "phase": snap["phase"], "caption": snap["caption"], "heard": snap["heard"],
            "busy": snap["busy"], "has_key": bool(self.config.effective_api_key()),
            "voice_enabled": self.config.voice_enabled, "mic_status": voice_stats.status,
            "mic_muted": bool(not self.config.voice_enabled or (voice_stats.muted and not self._tts_active)),
            "voice_speaking": bool(voice_stats.speech or self._tts_active),
            "tts_speaking": bool(self._tts_active),
            "voice_level": round(float(voice_stats.level), 2),
            "frames": int(screen_stats.get("frames", 0)),
            "changes": int(screen_stats.get("changes", 0)),
            "history_seconds": screen_stats.get("history_seconds", 20),
        }

    def _sender_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                state = self._build_state()
                if state != self._last_state:
                    self._last_state = state
                    message = {"t": "state"}
                    message.update(state)
                    self._send(message)

                snap = self.session.snapshot()
                act_seq = int(snap.get("action_seq", 0))
                if act_seq and act_seq != self._last_action_seq and isinstance(snap.get("action"), dict):
                    self._last_action_seq = act_seq
                    action = snap["action"]
                    self._send({
                        "t": "action", "seq": act_seq, "kind": action.get("kind", ""),
                        "nx": float(action.get("x", 0)) / self.screen.view_width,
                        "ny": float(action.get("y", 0)) / self.screen.view_height,
                        "label": action.get("label", ""),
                    })
                change_seq = int(snap.get("change_seq", 0))
                if change_seq and change_seq != self._last_change_seq and isinstance(snap.get("change"), dict):
                    self._last_change_seq = change_seq
                    boxes = snap["change"].get("boxes", [])
                    normalized = []
                    for box in boxes:
                        try:
                            normalized.append({
                                "nx": float(box["x"]) / self.screen.view_width,
                                "ny": float(box["y"]) / self.screen.view_height,
                                "nw": float(box["w"]) / self.screen.view_width,
                                "nh": float(box["h"]) / self.screen.view_height,
                            })
                        except Exception:
                            continue
                    self._send({"t": "change", "seq": change_seq, "boxes": normalized})

                pending = snap.get("pending_confirm")
                if pending:
                    pid = pending.get("id", "")
                    if pid != self._last_confirm_id:
                        self._last_confirm_id = pid
                        self._send({"t": "confirm", "id": pid, "reason": pending.get("reason", "")})
                elif self._last_confirm_id:
                    self._last_confirm_id = ""
                    self._send({"t": "confirm_clear"})
            except Exception:
                write_log("state sender failed:\n" + __import__("traceback").format_exc())
            time.sleep(0.075)

    def _on_hotkey(self) -> None:
        try:
            if self._voice_preloading:
                self._toast("语音预载中…")
                return
            if self.session.snapshot().get("busy"):
                self.session.request_takeover()
            self._send({"t": "hotkey"})
        except Exception:
            pass


def main() -> None:
    enable_dpi_awareness()
    runtime = LiveRuntime()
    runtime.start()
    try:
        runtime.wait()
    except KeyboardInterrupt:
        pass
    finally:
        runtime.shutdown()


if __name__ == "__main__":
    main()
