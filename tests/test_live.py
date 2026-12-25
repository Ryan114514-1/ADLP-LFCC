"""Tests for the Live Loop additions: SSE streaming, ASR multipart, coordinate scale, voice helpers."""
from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from PIL import Image

from adlp_lfcc.api import (
    CancelledError, DeepSeekClient, asr_endpoint,
)
from adlp_lfcc.changedetect import diff_boxes
from adlp_lfcc.audio import rms_level, wav_bytes_from_pcm, SAMPLE_RATE, FRAME_BYTES
from adlp_lfcc.screen_stream import ScreenStream
from adlp_lfcc.tools import ToolError, ToolExecutor


class StreamServer:
    def __init__(self, chunks: list[bytes], content_type: str = "text/event-stream"):
        self.chunks = chunks
        self.content_type = content_type
        self.requests: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return None

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except Exception:
                    payload = None
                outer.requests.append({"method": "POST", "path": self.path,
                                       "headers": dict(self.headers), "raw": raw, "json": payload})
                self.send_response(200)
                self.send_header("Content-Type", outer.content_type)
                self.send_header("Content-Length", str(sum(len(chunk) for chunk in outer.chunks)))
                self.end_headers()
                try:
                    for chunk in outer.chunks:
                        self.wfile.write(chunk)
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"


def _sse(payload: dict) -> bytes:
    return ("data: " + json.dumps(payload, ensure_ascii=False) + "\n\n").encode("utf-8")


class StreamTests(unittest.TestCase):
    def test_stream_accumulates_content_reasoning_and_tool_call_arguments(self) -> None:
        chunks = [
            _sse({"choices": [{"delta": {"role": "assistant", "reasoning_content": "先想"}}]}),
            _sse({"choices": [{"delta": {"content": "你"}}]}),
            _sse({"choices": [{"delta": {"content": "好"}}]}),
            _sse({"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1", "type": "function",
                                                          "function": {"name": "computer", "arguments": '{"action": "wait",'}}]}}]}),
            _sse({"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": '"seconds":0.1}'}}]}}]}),
            b"data: [DONE]\n\n",
        ]
        with StreamServer(chunks) as server:
            client = DeepSeekClient(api_key="test-key", base_url=server.base_url, model="deepseek-flash", timeout=5)
            deltas: list[dict] = []
            message = client.chat_stream([{"role": "user", "content": "hi"}], [{"type": "function", "function": {"name": "computer"}}],
                                         on_delta=deltas.append)
            self.assertEqual(message["role"], "assistant")
            self.assertEqual(message["content"], "你好")
            self.assertEqual(message["reasoning_content"], "先想")
            self.assertEqual(len(message["tool_calls"]), 1)
            call = message["tool_calls"][0]
            self.assertEqual(call["id"], "call_1")
            self.assertEqual(call["function"]["name"], "computer")
            parsed = json.loads(call["function"]["arguments"])
            self.assertEqual(parsed, {"action": "wait", "seconds": 0.1})
            self.assertEqual(server.requests[0]["path"], "/chat/completions")
            self.assertEqual(server.requests[0]["json"]["stream"], True)
            self.assertGreaterEqual(len(deltas), 4)

    def test_stream_can_be_cancelled_from_delta_callback(self) -> None:
        chunks = [
            _sse({"choices": [{"delta": {"content": "第一段"}}]}),
            _sse({"choices": [{"delta": {"content": "第二段"}}]}),
            b"data: [DONE]\n\n",
        ]
        cancel = threading.Event()
        with StreamServer(chunks) as server:
            client = DeepSeekClient(api_key="test-key", base_url=server.base_url, model="deepseek-flash", timeout=5)
            with self.assertRaises(CancelledError):
                client.chat_stream([{"role": "user", "content": "hi"}], cancel_event=cancel,
                                   on_delta=lambda d: cancel.set() if d.get("content") else None)

    def test_asr_endpoint_normalization(self) -> None:
        self.assertEqual(asr_endpoint("https://api.deepseek.com"), "https://api.deepseek.com/v1/tools/asr")
        self.assertEqual(asr_endpoint("https://api.deepseek.com/v1"), "https://api.deepseek.com/v1/tools/asr")
        self.assertEqual(asr_endpoint("https://api.deepseek.com/v1/chat/completions"), "https://api.deepseek.com/v1/tools/asr")

    def test_transcribe_multipart_upload(self) -> None:
        wav = wav_bytes_from_pcm(b"\x00" * 960)
        with StreamServer([b'{"text": "\\u4f60\\u597d", "duration_ms": 110}'], content_type="application/json") as server:
            client = DeepSeekClient(api_key="test-key", base_url=server.base_url, model="deepseek-flash", timeout=5)
            self.assertEqual(client.transcribe(wav), "你好")
            req = server.requests[0]
            self.assertEqual(req["path"], "/v1/tools/asr")
            self.assertEqual(req["headers"].get("Authorization"), "Bearer test-key")
            self.assertIn("multipart/form-data; boundary=", req["headers"].get("Content-Type", ""))
            body = req["raw"]
            self.assertIn(b'name="file"', body)
            self.assertIn(b"filename=\"speech.wav\"", body)
            self.assertIn(b"Content-Type: audio/wav", body)
            self.assertIn(wav, body)
            self.assertTrue(body.rstrip().endswith(b"--"))


class CoordinateScaleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.patch = mock.patch("adlp_lfcc.tools.get_screen_size", return_value=(2000, 1000))
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_click_coordinates_are_scaled_from_1440x900_view(self) -> None:
        executor = ToolExecutor(view_size=(1000, 500))
        with mock.patch("adlp_lfcc.tools.click") as click:
            result = executor.execute("computer", {"action": "left_click", "x": 500, "y": 250})
        self.assertEqual(result["x"], 500)
        self.assertEqual(result["y"], 250)
        click.assert_called_once_with(1000, 500, "left")

    def test_drag_scales_both_endpoints(self) -> None:
        executor = ToolExecutor(view_size=(1000, 500))
        with mock.patch("adlp_lfcc.tools.drag") as drag:
            result = executor.execute("computer", {"action": "left_click_drag", "x": 100, "y": 50,
                                                    "to_x": 900, "to_y": 450})
        drag.assert_called_once_with(200, 100, 1800, 900)
        self.assertEqual(result["from"], [100, 50])
        self.assertEqual(result["to"], [900, 450])

    def test_out_of_view_bounds_uses_screenshot_range(self) -> None:
        executor = ToolExecutor(view_size=(1440, 900))
        with self.assertRaises(ToolError) as context:
            executor.execute("computer", {"action": "left_click", "x": 1440, "y": 10})
        self.assertIn("1440", str(context.exception))
        self.assertIn("900", str(context.exception))

    def test_scroll_scales_target(self) -> None:
        executor = ToolExecutor(view_size=(1000, 500))
        with mock.patch("adlp_lfcc.tools.scroll") as scroll:
            executor.execute("computer", {"action": "scroll", "x": 100, "y": 100, "amount": -3})
        scroll.assert_called_once_with(200, 200, -3)


class AudioHelperTests(unittest.TestCase):
    def test_rms_level(self) -> None:
        self.assertEqual(rms_level(b"\x00" * FRAME_BYTES), 0.0)
        loud = (b"\xff\x7f" * (FRAME_BYTES // 2))
        self.assertAlmostEqual(rms_level(loud), 32767 / 32768, places=3)

    def test_wav_header(self) -> None:
        wav = wav_bytes_from_pcm(b"\x00\x01" * 160, 16000)
        self.assertTrue(wav.startswith(b"RIFF"))
        self.assertIn(b"WAVEfmt", wav)
        self.assertIn(b"data", wav)


class ScreenStreamTests(unittest.TestCase):
    def test_view_and_scale_are_consistent_with_1440x900(self) -> None:
        with mock.patch("adlp_lfcc.screen_stream.get_screen_size", return_value=(2880, 1800)):
            stream = ScreenStream(view_width=1440, fps=4)
            self.assertEqual((stream.view_width, stream.view_height), (1440, 900))
            self.assertEqual((stream.scale_x, stream.scale_y), (2.0, 2.0))
            self.assertEqual(stream.fps, 4.0)
            self.assertEqual(stream.physical_width, 2880)

    def test_video_sheet_is_a_labelled_old_to_new_grid(self) -> None:
        from adlp_lfcc.screen_stream import build_video_sheet
        frames = [(1.25 - i * 0.25, i + 1, Image.new("RGB", (1440, 900), (i * 20, 40, 50))) for i in range(6)]
        sheet = build_video_sheet(frames)
        self.assertEqual(sheet.size, (1448, 604))
        self.assertEqual(sheet.getpixel((480 + 2, 0)), (20, 20, 20))

    def test_recent_frames_filters_by_window(self) -> None:
        import io, time as _time
        with mock.patch("adlp_lfcc.screen_stream.get_screen_size", return_value=(2880, 1800)):
            stream = ScreenStream(view_width=1440, fps=4)
        buf = io.BytesIO(); Image.new("RGB", (32, 32), "red").save(buf, format="JPEG")
        now = _time.monotonic()
        stream._history.append((now - 9.0, 1, buf.getvalue()))
        stream._history.append((now - 0.4, 2, buf.getvalue()))
        stream._history.append((now - 0.1, 3, buf.getvalue()))
        out = stream.recent_frames(seconds=1.5, max_frames=6)
        self.assertEqual([item[1] for item in out], [2, 3])
        self.assertEqual(out[0][2].size, (32, 32))


if __name__ == "__main__":
    unittest.main()


class ChangeDetectTests(unittest.TestCase):
    def test_identical_frames_produce_no_boxes(self) -> None:
        a = Image.new("RGB", (1440, 900), (10, 10, 10))
        self.assertEqual(diff_boxes(a, a.copy()), [])

    def test_changed_rectangle_is_found(self) -> None:
        from PIL import ImageDraw
        a = Image.new("RGB", (1440, 900), (10, 10, 10))
        b = a.copy()
        ImageDraw.Draw(b).rectangle((600, 300, 780, 390), fill=(240, 240, 240))
        boxes = diff_boxes(a, b)
        self.assertGreaterEqual(len(boxes), 1)
        first = boxes[0]
        self.assertLessEqual(first["x"], 600)
        self.assertLessEqual(first["y"], 300)
        self.assertGreaterEqual(first["x"] + first["w"], 780)
        self.assertGreaterEqual(first["y"] + first["h"], 390)
        self.assertLessEqual(first["w"], 1440)

    def test_size_mismatch_returns_empty(self) -> None:
        a = Image.new("RGB", (100, 100), "black")
        b = Image.new("RGB", (101, 100), "black")
        self.assertEqual(diff_boxes(a, b), [])


class LookBackTests(unittest.TestCase):
    def test_look_back_returns_nearest_history_frame(self) -> None:
        import time as _time
        with mock.patch("adlp_lfcc.screen_stream.get_screen_size", return_value=(2880, 1800)):
            stream = ScreenStream(view_width=1440, fps=4.0, history_seconds=20.0)
        now = _time.monotonic()
        stream._history.append((now - 10.0, 7, b"tenseconds"))
        stream._history.append((now - 3.0, 15, b"threeseconds"))
        item = stream.look_back(9.0)
        self.assertIsNotNone(item)
        self.assertEqual(item[0], b"tenseconds")
        self.assertEqual(item[2], 7)
        self.assertGreaterEqual(item[1], 9.0)

    def test_empty_history_returns_none(self) -> None:
        with mock.patch("adlp_lfcc.screen_stream.get_screen_size", return_value=(2880, 1800)):
            stream = ScreenStream(view_width=1440, fps=4.0)
        self.assertIsNone(stream.look_back(4.0))


class ToolSchemaTests(unittest.TestCase):
    def test_live_tool_schema_includes_look_back(self) -> None:
        from adlp_lfcc.live_session import LIVE_TOOL_SCHEMAS
        names = [t["function"]["name"] for t in LIVE_TOOL_SCHEMAS]
        self.assertIn("look_back", names)
        self.assertIn("computer", names)
