"""Spoken captions: SAPI Chinese source → baiz RVC v2 timbre → 48k playback.

The existing "语音播报回复" switch is the only control: off = silent, on = baiz voice.
The model is loaded lazily when that switch is on (never at app startup while off).
"""
from __future__ import annotations

import queue
import re
import tempfile
import threading
import time
from pathlib import Path


class Speaker:
    def __init__(self) -> None:
        self.ok = False
        self.name = ""
        self._voice = None
        self.on_active = None             # callback(bool): mute the mic while speaking
        self.on_prepared = None           # callback(bool ok): rvc preload finished
        self._lock = threading.Lock()
        self._pending: str | None = None
        self._new_speech = threading.Event()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._rvc = None
        self._rvc_loading = False
        self._rvc_error: str | None = None
        self._rvc_ready = threading.Event()
        self._playing = False
        try:
            import win32com.client
            voice = win32com.client.Dispatch("SAPI.SpVoice")
            voices = voice.GetVoices()
            chosen = None
            for i in range(voices.Count):
                desc = str(voices.Item(i).GetDescription())
                if "Chinese" in desc or "Huihui" in desc or "中文" in desc:
                    chosen = voices.Item(i)
                    break
            if chosen is not None:
                voice.Voice = chosen
                self.name = str(chosen.GetDescription())
            self._voice = voice
            self.ok = True
        except Exception:
            self.ok = False
            self._voice = None

    @staticmethod
    def clean(text: str) -> str:
        clean = re.sub(r"`{3}[sS]*?`{3}", "（代码已显示在屏幕）", text)
        clean = re.sub(r"[`*#_>]", "", clean)
        clean = re.sub(r"s+", " ", clean).strip()
        return clean[:220]

    @staticmethod
    def _chunks(text: str, limit: int = 60) -> list[str]:
        """Split into sentence-ish pieces small enough for one RVC call."""
        parts = re.split(r"(?<=[。！？!?；;])", text)
        chunks: list[str] = []
        buf = ""
        for part in parts:
            if len(part) > limit:
                if buf: chunks.append(buf); buf = ""
                chunks.extend(part[i:i + limit] for i in range(0, len(part), limit))
            elif len(buf) + len(part) > limit:
                chunks.append(buf); buf = part
            else:
                buf += part
        if buf.strip(): chunks.append(buf)
        return [c.strip() for c in chunks if c.strip()]

    def _notify_active(self, active: bool) -> None:
        self._playing = active
        cb = self.on_active
        if cb is not None:
            try: cb(active)
            except Exception: pass

    @property
    def voice_loading(self) -> bool:
        return self._rvc_loading

    @property
    def voice_ready(self) -> bool:
        return self._rvc is not None

    @property
    def voice_failed(self) -> bool:
        return self._rvc_error is not None

    def prepare_voice(self) -> None:
        """Start loading the baiz model in the background (idempotent)."""
        with self._lock:
            if self._rvc is not None or self._rvc_loading or self._rvc_error: return
            if not self.ok: return
            self._rvc_loading = True
        threading.Thread(target=self._load_rvc, name="ADLP-LFCC baiz loader", daemon=True).start()

    def _load_rvc(self) -> None:
        try:
            from .rvc_voice import BaizVoice
            from .logutil import write_log
            t0 = time.time()
            rvc = BaizVoice()
            try:
                self._warm_rvc(rvc)   # cold GPU kernels: pay the one-time cost at startup, not on a reply
            except Exception as exc:
                write_log("baiz warmup failed (non-fatal): " + str(exc))
            self._rvc = rvc
            write_log("baiz voice ready in %.1fs" % (time.time() - t0))
        except Exception as exc:
            self._rvc_error = str(exc)
            from .logutil import write_log
            write_log("baiz voice load failed: " + str(exc))
        finally:
            self._rvc_loading = False
            self._rvc_ready.set()
            try:
                cb = self.on_prepared
                if cb is not None:
                    cb(self._rvc is not None)
            except Exception:
                pass

    @staticmethod
    def _warm_rvc(rvc) -> None:
        import numpy as np
        import soundfile as sf
        with tempfile.TemporaryDirectory(prefix="adlp_warm_") as td:
            src = Path(td) / "warm.wav"; dst = Path(td) / "warm_out.wav"
            tone = (0.04 * np.sin(2 * np.pi * 180 * np.arange(16000) / 16000)).astype(np.float32)
            sf.write(str(src), tone, 16000)
            rvc.convert_wav(src, dst)

    def speak(self, text: str) -> None:
        if not self.ok: return
        clean = self.clean(text)
        if not clean: return
        self.prepare_voice()
        with self._lock:
            self._pending = clean
            self._new_speech.set()
        self._cancel.set()
        try:
            import winsound
            winsound.PlaySound(None, 0)
        except Exception: pass
        self._ensure_worker()

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive(): return
            self._thread = threading.Thread(target=self._worker, name="ADLP-LFCC speech player", daemon=True)
            self._thread.start()

    def _worker(self) -> None:
        try:
            import pythoncom
            pythoncom.CoInitialize()
        except Exception:
            pythoncom = None
        try:
            while True:
                self._new_speech.wait(0.5)
                if not self._new_speech.is_set(): continue
                with self._lock:
                    text = self._pending
                    self._pending = None
                    self._new_speech.clear()
                    self._cancel.clear()
                if text: self._speak_now(text)
        finally:
            if pythoncom is not None:
                try: pythoncom.CoUninitialize()
                except Exception: pass

    def _speak_now(self, text: str) -> None:
        import winsound
        self.prepare_voice()
        # During startup preload LiveRuntime blocks new input, so this fallback path is
        # only reached if the voice model could not load at all.
        rvc = self._rvc
        for chunk in self._chunks(text):
            if self._cancel.is_set(): break
            try:
                with tempfile.TemporaryDirectory(prefix="adlp_voice_") as td:
                    t0 = time.time()
                    src = Path(td) / "source.wav"; dst = Path(td) / "baiz.wav"
                    self._sapi_to_wav(chunk, src)
                    if rvc is not None:
                        rvc.convert_wav(src, dst)
                        play_path = dst
                    else:
                        play_path = src   # RVC unavailable → plain SAPI voice fallback
                    if self._cancel.is_set(): break
                    from .logutil import write_log
                    write_log("baiz speech ready in %.2fs (%d chars)" % (time.time() - t0, len(chunk)))
                    self._notify_active(True)
                    try: winsound.PlaySound(str(play_path), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
                    finally:
                        # leave a little acoustic decay before handing the mic back
                        time.sleep(0.18)
                        self._notify_active(False)
            except Exception as exc:
                self._notify_active(False)
                from .logutil import write_log
                write_log("speech chunk failed: " + str(exc))
                try:
                    self._speak_sapi_direct(chunk)
                except Exception: pass

    def _sapi_to_wav(self, text: str, path: Path) -> None:
        import win32com.client
        voice = win32com.client.Dispatch("SAPI.SpVoice")
        try:
            # same Chinese voice as __init__; the process default took Huihui earlier
            vs = voice.GetVoices()
            for i in range(vs.Count):
                d = str(vs.Item(i).GetDescription())
                if "Chinese" in d or "Huihui" in d or "中文" in d:
                    voice.Voice = vs.Item(i); break
            stream = win32com.client.Dispatch("SAPI.SpFileStream")
            stream.Open(str(path), 3, False)
            voice.AudioOutputStream = stream
            voice.Speak(text, 0)
            stream.Close()
        finally:
            try: voice.AudioOutputStream = None
            except Exception: pass

    def _speak_sapi_direct(self, text: str) -> None:
        try:
            self._voice.Speak(text, 1)
        except Exception: pass

    def stop(self) -> None:
        self._cancel.set()
        with self._lock:
            self._pending = None
            self._new_speech.clear()
        try:
            import winsound
            winsound.PlaySound(None, 0)
        except Exception: pass
        try:
            if self._voice is not None: self._voice.Speak(" ", 2)
        except Exception: pass
        self._notify_active(False)
