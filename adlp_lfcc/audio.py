"""Continuous microphone capture and energy VAD for ADLP-LFCC.

Uses Windows winmm waveIn through ctypes (no packages, no microphone hook). The
listener segments speech locally, then hands 16 kHz PCM WAV bytes to the ASR
queue. We deliberately call it Voice Activity Detection, not audio-token streaming.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from collections import deque
from dataclasses import dataclass
from io import BytesIO
import math
import threading
import time
import wave
from typing import Any, Callable

from .logutil import write_log

WAVE_FORMAT_PCM = 1
WAVE_MAPPER = 0xFFFFFFFF
WHDR_DONE = 0x00000001
WHDR_PREPARED = 0x00000002
WHDR_INQUEUE = 0x00000010

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000
FRAME_BYTES = FRAME_SAMPLES * 2


class VoiceError(RuntimeError):
    pass


class _WAVEFORMATEX(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("wFormatTag", wintypes.WORD), ("nChannels", wintypes.WORD),
        ("nSamplesPerSec", wintypes.DWORD), ("nAvgBytesPerSec", wintypes.DWORD),
        ("nBlockAlign", wintypes.WORD), ("wBitsPerSample", wintypes.WORD),
        ("cbSize", wintypes.WORD),
    ]


class _WAVEHDR(ctypes.Structure):
    _fields_ = [
        ("lpData", ctypes.c_void_p), ("dwBufferLength", wintypes.UINT),
        ("dwBytesRecorded", wintypes.UINT), ("dwUser", ctypes.c_size_t),
        ("dwFlags", wintypes.UINT), ("dwLoops", wintypes.UINT),
        ("lpNext", ctypes.c_void_p), ("reserved", ctypes.c_size_t),
    ]


def _winmm():
    mm = ctypes.WinDLL("winmm")
    mm.waveInGetNumDevs.restype = ctypes.c_uint
    mm.waveInOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint,
                              ctypes.POINTER(_WAVEFORMATEX), ctypes.c_size_t,
                              ctypes.c_size_t, ctypes.c_uint]
    mm.waveInOpen.restype = ctypes.c_uint
    mm.waveInClose.argtypes = [ctypes.c_void_p]
    mm.waveInClose.restype = ctypes.c_uint
    mm.waveInPrepareHeader.argtypes = [ctypes.c_void_p, ctypes.POINTER(_WAVEHDR), ctypes.c_uint]
    mm.waveInPrepareHeader.restype = ctypes.c_uint
    mm.waveInUnprepareHeader.argtypes = [ctypes.c_void_p, ctypes.POINTER(_WAVEHDR), ctypes.c_uint]
    mm.waveInUnprepareHeader.restype = ctypes.c_uint
    mm.waveInAddBuffer.argtypes = [ctypes.c_void_p, ctypes.POINTER(_WAVEHDR), ctypes.c_uint]
    mm.waveInAddBuffer.restype = ctypes.c_uint
    mm.waveInStart.argtypes = [ctypes.c_void_p]
    mm.waveInStart.restype = ctypes.c_uint
    mm.waveInStop.argtypes = [ctypes.c_void_p]
    mm.waveInStop.restype = ctypes.c_uint
    mm.waveInReset.argtypes = [ctypes.c_void_p]
    mm.waveInReset.restype = ctypes.c_uint
    return mm


def wav_bytes_from_pcm(pcm: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    target = BytesIO()
    with wave.open(target, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm)
    return target.getvalue()


def rms_level(pcm: bytes) -> float:
    """Normalized RMS in 0..1 from signed 16-bit little-endian mono PCM."""
    if len(pcm) < 2:
        return 0.0
    count = len(pcm) // 2
    total = 0
    for off in range(0, count * 2, 2):
        value = pcm[off] | (pcm[off + 1] << 8)
        if value >= 0x8000:
            value -= 0x10000
        total += value * value
    return math.sqrt(total / count) / 32768.0


class WinMicrophone:
    """Thin polled waveIn wrapper. Read chunks synchronously on one thread."""

    def __init__(self, *, sample_rate: int = SAMPLE_RATE, buffer_ms: int = 90, buffers: int = 4):
        self.sample_rate = sample_rate
        self.buffer_bytes = sample_rate * 2 * buffer_ms // 1000
        self.buffer_count = max(2, buffers)
        self._mm = _winmm()
        self._hwi = ctypes.c_void_p()
        self._opened = False
        self._started = False
        self._buffers = [ctypes.create_string_buffer(self.buffer_bytes) for _ in range(self.buffer_count)]
        self._hdrs: list[_WAVEHDR] = []

    def open(self) -> None:
        fmt = _WAVEFORMATEX(WAVE_FORMAT_PCM, 1, self.sample_rate, self.sample_rate * 2, 2, 16, 0)
        rc = self._mm.waveInOpen(ctypes.byref(self._hwi), WAVE_MAPPER, ctypes.byref(fmt), 0, 0, 0)
        if rc != 0:
            raise VoiceError(f"waveInOpen 失败（错误码 {rc}）")
        self._opened = True
        for i in range(self.buffer_count):
            header = _WAVEHDR()
            header.lpData = ctypes.addressof(self._buffers[i])
            header.dwBufferLength = self.buffer_bytes
            rc = self._mm.waveInPrepareHeader(self._hwi, ctypes.byref(header), ctypes.sizeof(header))
            if rc != 0:
                header.lpData = ctypes.addressof(self._buffers[i])
                self._hdrs.append(header)
                raise VoiceError(f"waveInPrepareHeader 失败（错误码 {rc}）", rc)
            rc = self._mm.waveInAddBuffer(self._hwi, ctypes.byref(header), ctypes.sizeof(header))
            if rc != 0:
                raise VoiceError(f"waveInAddBuffer 失败（错误码 {rc}）")
            self._hdrs.append(header)
        rc = self._mm.waveInStart(self._hwi)
        if rc != 0:
            raise VoiceError(f"waveInStart 失败（错误码 {rc}）")
        self._started = True

    def read(self, timeout: float = 1.0) -> bytes | None:
        """Return one buffer of PCM, polling for completion; None on timeout."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for index, header in enumerate(self._hdrs):
                if not (header.dwFlags & WHDR_DONE):
                    continue
                length = int(header.dwBytesRecorded)
                data = ctypes.string_at(header.lpData, length) if length else b""
                self._mm.waveInUnprepareHeader(self._hwi, ctypes.byref(header), ctypes.sizeof(header))
                header.dwFlags = 0
                header.dwBytesRecorded = 0
                header.dwBufferLength = self.buffer_bytes
                header.lpData = ctypes.addressof(self._buffers[index])
                rc = self._mm.waveInPrepareHeader(self._hwi, ctypes.byref(header), ctypes.sizeof(header))
                if rc == 0:
                    rc = self._mm.waveInAddBuffer(self._hwi, ctypes.byref(header), ctypes.sizeof(header))
                if rc != 0:
                    raise VoiceError(f"重新排队录音缓冲失败（错误码 {rc}）")
                return data
            time.sleep(0.006)
        return None

    def close(self) -> None:
        if not self._opened:
            return
        try:
            if self._started:
                self._mm.waveInStop(self._hwi)
                self._mm.waveInReset(self._hwi)
            for header in self._hdrs:
                self._mm.waveInUnprepareHeader(self._hwi, ctypes.byref(header), ctypes.sizeof(header))
        except Exception:
            pass
        try:
            self._mm.waveInClose(self._hwi)
        finally:
            self._opened = False
            self._started = False


@dataclass(slots=True)
class VoiceStats:
    status: str
    level: float = 0.0
    speech: bool = False
    muted: bool = False
    error: str = ""


class VoiceListener(threading.Thread):
    """Always-on local VAD thread. Emits partial WAVs while speaking and the final WAV."""

    def __init__(self, on_utterance: Callable[[bytes], None],
                 on_partial: Callable[[bytes], None] | None = None):
        super().__init__(name="ADLP-LFCC voice listener", daemon=True)
        self.on_utterance = on_utterance
        self.on_partial = on_partial
        self._stop_event = threading.Event()
        self._muted = False
        self._mute_lock = threading.Lock()
        self._level = 0.0
        self._speech = False
        self._error = ""
        self._status = "starting"
        self._current_utterance: bytearray | None = None
        self._utterance_count = 0

    def stats(self) -> VoiceStats:
        return VoiceStats(self._status, self._level, self._speech, self._muted, self._error)

    def set_muted(self, muted: bool) -> None:
        with self._mute_lock:
            self._muted = muted
        if muted:
            self._current_utterance = None
            self._speech = False

    @property
    def muted(self) -> bool:
        with self._mute_lock:
            return self._muted

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        mic: WinMicrophone | None = None
        try:
            mic = WinMicrophone(sample_rate=SAMPLE_RATE, buffer_ms=90, buffers=4)
            mic.open()
            self._status = "listening"
            noise_floor = 0.008
            threshold = 0.022
            pre_roll: deque[bytes] = deque(maxlen=12)
            speech_parts: list[bytes] | None = None
            silence_ms = 0
            speech_ms = 0
            last_partial_ms = 0
            pending = b""
            while not self._stop_event.is_set():
                chunk = mic.read(timeout=0.5)
                if chunk is None:
                    continue
                # Resample the device buffer into 30 ms analysis frames.
                pending += chunk
                while len(pending) >= FRAME_BYTES:
                    frame, pending = pending[:FRAME_BYTES], pending[FRAME_BYTES:]
                    level = rms_level(frame)
                    self._level = min(1.0, level * 8.0)
                    if self.muted:
                        self._level = 0.0
                        self._speech = False
                        speech_parts = None
                        last_partial_ms = 0
                        pre_roll.clear()
                        continue
                    # Adapt the noise floor only while quiet, so speech doesn't raise it.
                    if level < max(0.012, threshold * 0.65):
                        noise_floor = noise_floor * 0.985 + level * 0.015
                        threshold = max(0.022, noise_floor * 3.2)
                    if speech_parts is None:
                        pre_roll.append(frame)
                        if level > threshold:
                            speech_parts = list(pre_roll)
                            pre_roll.clear()
                            speech_ms = FRAME_MS
                            silence_ms = 0
                            last_partial_ms = 0
                            self._speech = True
                    else:
                        speech_parts.append(frame)
                        speech_ms += FRAME_MS
                        # Speak-while-acting: send the still-growing utterance to ASR every 650ms.
                        if (self.on_partial is not None and speech_ms >= 450
                                and speech_ms - last_partial_ms >= 650):
                            last_partial_ms = speech_ms
                            try:
                                self.on_partial(wav_bytes_from_pcm(b"".join(speech_parts), SAMPLE_RATE))
                            except Exception as exc:
                                write_log("voice partial callback failed: " + str(exc))
                        if level < threshold * 0.72:
                            silence_ms += FRAME_MS
                        else:
                            silence_ms = 0
                        if (silence_ms >= 600 and speech_ms >= 240) or speech_ms >= 25000:
                            pcm = b"".join(speech_parts)
                            speech_parts = None
                            pre_roll.clear()
                            silence_ms = 0
                            last_partial_ms = 0
                            self._speech = False
                            self._utterance_count += 1
                            try:
                                self.on_utterance(wav_bytes_from_pcm(pcm, SAMPLE_RATE))
                            except Exception as exc:
                                write_log("voice utterance callback failed: " + str(exc))
        except Exception as exc:
            self._error = str(exc)
            self._status = "error"
            write_log("voice listener failed: " + str(exc))
        finally:
            if mic is not None:
                mic.close()
        if self._status == "listening":
            self._status = "stopped"
