"""Continuous screen sampler and frame ring for the ADLP-LFCC Live Loop.

This is not a one-shot screenshot API. A background thread keeps sampling the
primary display, detects meaningful frame changes, and always exposes the
freshest 1440x900 view to the model and any UI annotation layer.
"""
from __future__ import annotations

from collections import deque
from io import BytesIO
import threading
import time
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from .capture import grab_primary_screen
from .logutil import write_log
from .tools import get_screen_size


@dataclass(slots=True)
class Frame:
    image: Image.Image
    frame_id: int
    captured_at: float
    changed: bool


def build_video_sheet(samples: list[tuple[float, int, Image.Image]], *,
                      tile_width: int = 480, tile_height: int = 300,
                      gap: int = 4, columns: int = 3) -> Image.Image:
    """Compose recent frames, old → new (left→right, top→bottom), into one labelled image.

    DeepSeek Chat Completions accepts images, not video; a contact sheet is the compact
    way to give it a continuous time window instead of just one isolated screenshot.
    """
    if not samples:
        raise ValueError("video sheet needs at least one frame")
    columns = max(1, min(columns, len(samples)))
    rows = (len(samples) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * tile_width + (columns - 1) * gap,
                              rows * tile_height + (rows - 1) * gap), (20, 20, 20))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("C:\\Windows\\Fonts\\segoeui.ttf", 16)
    except Exception:
        font = ImageFont.load_default()
    for index, (age, _frame_id, image) in enumerate(samples):
        x = (index % columns) * (tile_width + gap)
        y = (index // columns) * (tile_height + gap)
        tile = image.resize((tile_width, tile_height), Image.Resampling.LANCZOS).convert("RGB")
        sheet.paste(tile, (x, y))
        label = "now" if index == len(samples) - 1 else ("-%.2fs" % max(0.0, age))
        box = draw.textbbox((x + 10, y + 8), label, font=font)
        draw.rectangle((box[0] - 4, box[1] - 2, box[2] + 4, box[3] + 2), fill=(20, 20, 20))
        draw.text((x + 10, y + 8), label, fill=(255, 255, 255), font=font)
        if index == len(samples) - 1:
            draw.rectangle((x, y, x + tile_width - 1, y + tile_height - 1),
                           outline=(255, 255, 255), width=2)
    return sheet


class ScreenStream(threading.Thread):
    """Sample the desktop continuously in its own daemon thread."""

    def __init__(self, *, view_width: int = 1440, fps: float = 4.0, history_seconds: float = 20.0):
        super().__init__(name="ADLP-LFCC screen stream", daemon=True)
        self.physical_width, self.physical_height = get_screen_size()
        self.view_width = max(320, min(int(view_width), int(self.physical_width)))
        self.view_height = max(200, round(self.view_width * self.physical_height / self.physical_width))
        self.scale_x = self.physical_width / self.view_width
        self.scale_y = self.physical_height / self.view_height
        self.fps = max(0.5, float(fps))
        self._stop_event = threading.Event()
        self._cond = threading.Condition(threading.RLock())
        self._latest: Image.Image | None = None
        self._latest_id = 0
        self._latest_at = 0.0
        self._last_change_at = 0.0
        self._last_sig: bytes | None = None
        self._sample_count = 0
        self._change_count = 0
        self._last_error = "" 
        self._paused = False
        self.history_seconds = max(4.0, min(30.0, float(history_seconds)))
        self._history: deque[tuple[float, int, bytes]] = deque(maxlen=max(8, int(self.fps * self.history_seconds)))

    # ----------------------------------------------------------- public state
    def run(self) -> None:
        period = 1.0 / self.fps
        while not self._stop_event.is_set():
            start = time.monotonic()
            if self._paused:
                self._stop_event.wait(0.15)
                continue
            try:
                shot = grab_primary_screen()
                view = shot.resize((self.view_width, self.view_height), Image.Resampling.LANCZOS).convert("RGB")
                fingerprint = view.resize((120, max(1, round(120 * self.view_height / self.view_width))),
                                          Image.Resampling.BILINEAR).convert("L").tobytes()
                changed = self._last_sig is None
                if self._last_sig is not None:
                    # Compare bytes with an ignorable per-pixel threshold: clock ticking
                    # and cursor antialiasing must not turn the observer into a flipbook.
                    diff = sum(abs(a - b) for a, b in zip(fingerprint, self._last_sig)) / len(fingerprint)
                    changed = diff > 2.5
                now = time.monotonic()
                dvr = BytesIO()
                view.save(dvr, format="JPEG", quality=64)
                with self._cond:
                    self._sample_count += 1
                    self._latest = view
                    self._latest_id += 1
                    self._latest_at = now
                    self._history.append((now, self._latest_id, dvr.getvalue()))
                    if changed:
                        self._last_sig = fingerprint
                        self._last_change_at = now
                        self._change_count += 1
                    self._cond.notify_all()
                self._last_error = ""
            except Exception as exc:  # capture may fail when locked/secured desktop
                self._last_error = str(exc)
                write_log("screen stream capture failed: " + str(exc))
            self._stop_event.wait(max(0.01, period - (time.monotonic() - start)))

    def stop(self) -> None:
        self._stop_event.set()
        with self._cond:
            self._cond.notify_all()

    def pause(self, paused: bool = True) -> None:
        self._paused = paused

    def latest(self, timeout: float = 2.0) -> Frame:
        """Return the freshest frame, waiting briefly for the first sample."""
        with self._cond:
            if self._latest is None:
                self._cond.wait_for(lambda: self._latest is not None or self._stop_event.is_set(), timeout)
            if self._latest is None:
                raise RuntimeError("还没有拿到屏幕画面：" + (self._last_error or "采样线程尚未就绪"))
            return Frame(self._latest, self._latest_id, self._latest_at, False)

    def wait_for_newer(self, previous_id: int, timeout: float = 1.1) -> Frame:
        """Wait until the observer has a frame newer than *previous_id* (or return latest)."""
        with self._cond:
            self._cond.wait_for(lambda: self._latest_id > previous_id or self._stop_event.is_set(), timeout)
            if self._latest is None:
                raise RuntimeError("还没有屏幕画面")
            changed = self._last_change_at > 0 and (time.monotonic() - self._last_change_at) < 2.0
            return Frame(self._latest, self._latest_id, self._latest_at, changed)

    def look_back(self, seconds_ago: float) -> tuple[bytes, float, int] | None:
        """Return the DVR frame nearest to *seconds_ago* before now.

        Result: (jpeg bytes, actual age in seconds, frame_id). None if no history.
        """
        try:
            ago = max(0.0, min(float(seconds_ago), self.history_seconds))
        except (TypeError, ValueError):
            return None
        target = time.monotonic() - ago
        with self._cond:
            if not self._history:
                return None
            item = min(self._history, key=lambda entry: abs(entry[0] - target))
        return item[2], max(0.0, time.monotonic() - item[0]), item[1]

    def recent_frames(self, *, seconds: float = 1.5, max_frames: int = 6) -> list[tuple[float, int, Image.Image]]:
        """Return recent continuous-sampling frames, oldest → newest (age, id, image)."""
        with self._cond:
            now = time.monotonic()
            chosen = [e for e in self._history if now - e[0] <= max(0.1, seconds)][-max(1, max_frames):]
        result: list[tuple[float, int, Image.Image]] = []
        for at, frame_id, jpeg in chosen:
            try:
                image = Image.open(BytesIO(jpeg)).convert("RGB")
            except Exception:
                continue
            result.append((max(0.0, now - at), frame_id, image))
        return result

    def stats(self) -> dict[str, float | int | str]:
        with self._cond:
            return {
                "frames": self._sample_count,
                "changes": self._change_count,
                "fps": self.fps,
                "history_seconds": self.history_seconds,
                "history_frames": len(self._history),
                "width": self.view_width,
                "height": self.view_height,
                "last_change": self._last_change_at,
                "last_error": self._last_error,
            }
