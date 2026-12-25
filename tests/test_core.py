"""Unit tests for ADLP-LFCC. These never call the real DeepSeek API or move the mouse."""
from __future__ import annotations

import base64
import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from PIL import Image

from adlp_lfcc.agent import new_conversation, prune_old_screenshots, run_turn
from adlp_lfcc.api import (
    DeepSeekAPIError, DeepSeekClient, api_root, chat_endpoint, image_part, models_endpoint,
)
from adlp_lfcc.capture import crop_rect, encode_screenshot
from adlp_lfcc.config import AppConfig, mask_secret
from adlp_lfcc import tools as tools_mod
from adlp_lfcc.tools import (
    TOOL_SCHEMAS, ToolError, ToolExecutor, _parse_key_chunks, _vk_for, get_screen_size,
    sensitivity_reason,
)


class ConfigTests(unittest.TestCase):
    def test_defaults_and_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "config.json")
            config = AppConfig(api_key="sk-test-key-not-real", base_url="https://api.deepseek.com/",
                               model="deepseek-flash", reasoning_effort="low", max_steps=12,
                               confirm_sensitive=False, auto_screen=False)
            self.assertEqual(config.save(path).name, "config.json")
            loaded = AppConfig.load(path)
            self.assertEqual(loaded.api_key, "sk-test-key-not-real")
            self.assertEqual(loaded.base_url, "https://api.deepseek.com")
            self.assertEqual(loaded.max_steps, 12)
            self.assertFalse(loaded.confirm_sensitive)
            self.assertFalse(loaded.auto_screen)

    def test_environment_wins_over_saved_key(self) -> None:
        config = AppConfig(api_key="saved-key")
        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "env-key"}, clear=False):
            self.assertEqual(config.effective_api_key(), "env-key")
            self.assertEqual(config.key_source(), "DEEPSEEK_API_KEY")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(config.effective_api_key(), "saved-key")
            self.assertEqual(config.key_source(), "config")

    def test_invalid_values_fall_back(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "config.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"reasoning_effort": "invalid", "max_steps": 9999, "base_url": "example.com"}, handle)
            loaded = AppConfig.load(path)
            self.assertEqual(loaded.reasoning_effort, "low")
            self.assertEqual(loaded.max_steps, 60)
            self.assertEqual(loaded.base_url, "https://example.com")

    def test_mask(self) -> None:
        self.assertEqual(mask_secret(""), "")
        self.assertEqual(mask_secret("12345678"), "•" * 8)
        self.assertEqual(mask_secret("sk-abcdefghijklmnop"), "sk-…nop")


class _MockServer:
    def __init__(self, handler):
        self.requests: list[dict] = []
        requests_log = self.requests

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return None

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                requests_log.append({"method": "POST", "path": self.path,
                                     "headers": dict(self.headers), "json": payload})
                status, answer = handler("POST", self.path, payload)
                data = answer if isinstance(answer, bytes) else json.dumps(answer).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                requests_log.append({"method": "GET", "path": self.path,
                                     "headers": dict(self.headers)})
                status, answer = handler("GET", self.path, None)
                data = answer if isinstance(answer, bytes) else json.dumps(answer).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


class ApiTests(unittest.TestCase):
    def test_endpoint_normalization(self) -> None:
        self.assertEqual(chat_endpoint("https://api.deepseek.com/"), "https://api.deepseek.com/chat/completions")
        self.assertEqual(chat_endpoint("https://api.deepseek.com/v1"), "https://api.deepseek.com/v1/chat/completions")
        self.assertEqual(api_root("https://api.deepseek.com/v1/chat/completions"), "https://api.deepseek.com/v1")
        self.assertEqual(models_endpoint("https://api.deepseek.com/v1"), "https://api.deepseek.com/v1/models")

    def test_chat_request_and_response(self) -> None:
        def handler(method, path, payload):
            self.assertEqual(path, "/chat/completions")
            self.assertEqual(payload["model"], "deepseek-flash")
            self.assertEqual(payload["reasoning_effort"], "low")
            self.assertIn("tools", payload)
            self.assertEqual(payload["messages"][0]["role"], "user")
            return 200, {"choices": [{"message": {"role": "assistant", "content": "你好",
                                                     "reasoning_content": "think", "tool_calls": None}}]}

        with _MockServer(handler) as server:
            client = DeepSeekClient(api_key="test-key", base_url=server.base_url,
                                    model="deepseek-flash", reasoning_effort="low", timeout=5)
            message = client.chat([{"role": "user", "content": "你好"}], TOOL_SCHEMAS)
            self.assertEqual(message["content"], "你好")
            self.assertEqual(message["reasoning_content"], "think")
            self.assertEqual(server.requests[0]["headers"].get("Authorization"), "Bearer test-key")
            self.assertEqual(server.requests[0]["json"]["tool_choice"], "auto")
            self.assertEqual(server.requests[0]["json"]["stream"], False)

    def test_image_content_part(self) -> None:
        part = image_part(b"abc", "image/jpeg")
        self.assertEqual(part["type"], "image_url")
        self.assertEqual(part["image_url"]["url"], "data:image/jpeg;base64,YWJj")

    def test_401_is_not_retried(self) -> None:
        def handler(method, path, payload):
            return 401, {"error": {"message": "invalid key", "code": "invalid_api_key"}}

        with _MockServer(handler) as server:
            client = DeepSeekClient(api_key="bad", base_url=server.base_url, model="deepseek-flash", timeout=5)
            with self.assertRaises(DeepSeekAPIError) as context:
                client.chat([{"role": "user", "content": "hi"}])
            self.assertEqual(context.exception.status, 401)
            self.assertIn("invalid key", str(context.exception))
            self.assertEqual(len(server.requests), 1)

    def test_500_retry_then_success(self) -> None:
        state = {"calls": 0}

        def handler(method, path, payload):
            state["calls"] += 1
            if state["calls"] == 1:
                return 500, {"error": {"message": "temporary"}}
            return 200, {"choices": [{"message": {"role": "assistant", "content": "ok"}}]}

        with _MockServer(handler) as server:
            client = DeepSeekClient(api_key="k", base_url=server.base_url, model="deepseek-flash", timeout=5)
            with mock.patch("adlp_lfcc.api.time.sleep", lambda _: None):
                self.assertEqual(client.chat([{"role": "user", "content": "hi"}])["content"], "ok")
            self.assertEqual(state["calls"], 2)

    def test_list_models(self) -> None:
        def handler(method, path, payload):
            return 200, {"data": [{"id": "deepseek-flash"}, {"id": "deepseek-v4-pro"}]}

        with _MockServer(handler) as server:
            client = DeepSeekClient(api_key="k", base_url=server.base_url, model="deepseek-flash", timeout=5)
            self.assertEqual(client.list_models(), ["deepseek-flash", "deepseek-v4-pro"])
            self.assertEqual(server.requests[0]["path"], "/models")


class ToolSchemaTests(unittest.TestCase):
    def test_schema_exposes_computer_tool(self) -> None:
        names = [item["function"]["name"] for item in TOOL_SCHEMAS]
        self.assertEqual(names, ["computer", "open_url"])
        actions = TOOL_SCHEMAS[0]["function"]["parameters"]["properties"]["action"]["enum"]
        for required in ("left_click", "double_click", "type", "key", "scroll", "wait"):
            self.assertIn(required, actions)

    def test_keys_parsing_and_mapping(self) -> None:
        self.assertEqual(_parse_key_chunks(["ctrl", "c"]), [["ctrl", "c"]])
        self.assertEqual(_parse_key_chunks(["ctrl+c"]), [["ctrl", "c"]])
        self.assertEqual(_parse_key_chunks("enter"), [["enter"]])
        with self.assertRaises(ToolError):
            _parse_key_chunks([])
        self.assertEqual(_vk_for("enter"), 0x0D)
        self.assertEqual(_vk_for("f12"), 0x7B)
        self.assertEqual(_vk_for("a"), ord("A"))

    def test_sensitivity_heuristic(self) -> None:
        self.assertIsNotNone(sensitivity_reason("computer", {"action": "type", "text": "确认删除文件"}))
        self.assertIsNone(sensitivity_reason("computer", {"action": "type", "text": "hello world"}))
        self.assertIsNone(sensitivity_reason("computer", {"action": "left_click", "x": 10, "y": 10}))

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_windows_screen_metrics(self) -> None:
        width, height = get_screen_size()
        self.assertGreater(width, 0)
        self.assertGreater(height, 0)


class AgentLoopTests(unittest.TestCase):
    class FakeClient:
        def __init__(self, replies):
            self.replies = list(replies)
            self.seen = []

        def chat(self, messages, tools, cancel_event=None):
            self.seen.append(json.loads(json.dumps(messages)))
            if not self.replies:
                raise AssertionError("no more queued replies")
            return self.replies.pop(0)

    class FakeExecutor:
        def __init__(self):
            self.calls = []

        def execute(self, name, args):
            self.calls.append((name, args))
            return {"ok": True, "action": args.get("action")}

    @staticmethod
    def image_reply(name="computer", args=None):
        return {"role": "assistant", "content": "我先点一下。", "tool_calls": [{
            "id": "call_1", "type": "function",
            "function": {"name": name, "arguments": json.dumps(args or {"action": "left_click", "x": 5, "y": 6})},
        }]}

    def test_two_step_loop_attaches_fresh_screenshot(self) -> None:
        client = self.FakeClient([self.image_reply(), {"role": "assistant", "content": "已经完成。"}])
        executor = self.FakeExecutor()
        events = []
        shots = []
        conversation = new_conversation()
        final = run_turn(conversation, client=client, executor=executor, text="点一下按钮",
                         initial_image=(b"first", "image/jpeg"),
                         screenshot_request=lambda: (shots.append(1) or b"shot", "image/jpeg"),
                         emit=events.append, max_steps=5)
        self.assertEqual(final, "已经完成。")
        self.assertEqual(executor.calls, [("computer", {"action": "left_click", "x": 5, "y": 6})])
        self.assertEqual(shots, [1])
        tool_messages = [m for m in conversation if m.get("role") == "tool"]
        self.assertEqual(len(tool_messages), 1)
        content = tool_messages[0]["content"]
        self.assertIsInstance(content, list)
        self.assertEqual(content[1]["type"], "image_url")
        self.assertTrue(any(e.get("type") == "assistant" and e.get("final") for e in events))

    def test_sensitive_action_requires_confirmation(self) -> None:
        calls = []
        client = self.FakeClient([
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {
                "name": "computer", "arguments": json.dumps({"action": "type", "text": "删除这个文件"})}}]},
            {"role": "assistant", "content": "已停下来。"},
        ])
        executor = self.FakeExecutor()
        conversation = new_conversation()
        final = run_turn(conversation, client=client, executor=executor, text="处理一下", max_steps=3,
                         ask_confirm=lambda reason: calls.append(reason) or False, confirm_sensitive=True)
        self.assertEqual(final, "已停下来。")
        self.assertEqual(executor.calls, [])
        self.assertEqual(len(calls), 1)
        tool_message = [m for m in conversation if m.get("role") == "tool"][0]
        payload = json.loads(tool_message["content"])
        self.assertFalse(payload["ok"])
        self.assertIn("用户没有批准", payload["error"])

    def test_prune_old_images_keeps_structure(self) -> None:
        conversation = [{"role": "system", "content": "s"}]
        for i in range(4):
            conversation.append({"role": "user", "content": [{"type": "text", "text": str(i)}, image_part(b"x")]})
        prune_old_screenshots(conversation, keep_images=2)
        count = sum(1 for m in conversation if isinstance(m.get("content"), list)
                    for p in m["content"] if isinstance(p, dict) and p.get("type") == "image_url")
        self.assertEqual(count, 2)
        self.assertEqual(len(conversation), 5)


class CaptureTests(unittest.TestCase):
    def test_crop_either_direction_and_tiny_ignored(self) -> None:
        img = Image.new("RGB", (100, 80), "red")
        cropped = crop_rect(img, (70, 60), (20, 10))
        self.assertIsNotNone(cropped)
        self.assertEqual(cropped.size, (50, 50))
        self.assertIsNone(crop_rect(img, (10, 10), (12, 12)))

    def test_encode_jpeg(self) -> None:
        data, mime, width, height = encode_screenshot(Image.new("RGB", (64, 32), "blue"))
        self.assertEqual((mime, width, height), ("image/jpeg", 64, 32))
        self.assertTrue(data.startswith(b"\xff\xd8"))


class ContinuousInputTests(unittest.TestCase):
    def tearDown(self) -> None:
        tools_mod._HELD_VKS.clear()
        tools_mod._HELD_BUTTONS.clear()

    def test_schema_lists_continuous_input_actions(self) -> None:
        actions = TOOL_SCHEMAS[0]["function"]["parameters"]["properties"]["action"]["enum"]
        for name in ("middle_click", "key_down", "key_up", "hold", "mouse_down", "mouse_up", "move_relative"):
            self.assertIn(name, actions)
        props = TOOL_SCHEMAS[0]["function"]["parameters"]["properties"]
        for name in ("dx", "dy", "duration", "button", "axis"):
            self.assertIn(name, props)

    def test_key_down_up_hold_tracking_and_flags(self) -> None:
        with mock.patch("adlp_lfcc.tools._send_inputs") as send:
            self.assertEqual(tools_mod.key_down(["w"]), ["w"])
            self.assertIn(0x57, tools_mod._HELD_VKS)
            down_events = send.call_args[0][0]
            self.assertEqual(down_events[0].ki.wVk, 0x57)
            self.assertEqual(down_events[0].ki.dwFlags, 0)
            tools_mod.key_up(["w"])
            self.assertNotIn(0x57, tools_mod._HELD_VKS)
            up_events = send.call_args[0][0]
            self.assertEqual(up_events[0].ki.dwFlags, 2)
        with mock.patch("adlp_lfcc.tools._send_inputs"), mock.patch("adlp_lfcc.tools.time.sleep"):
            tools_mod.hold_keys(["shift", "w"], 0.05)
        self.assertEqual(tools_mod._HELD_VKS, set())

    def test_relative_move_scales_delta_and_mouse_holds_call_helpers(self) -> None:
        with mock.patch("adlp_lfcc.tools.get_screen_size", return_value=(2000, 1000)):
            executor = ToolExecutor(view_size=(1000, 500))
            with mock.patch("adlp_lfcc.tools.move_mouse_relative") as mm:
                result = executor.execute("computer", {"action": "move_relative", "dx": 100, "dy": -50})
            mm.assert_called_once_with(200, -100)
            self.assertEqual(result["dx"], 100)
            with mock.patch("adlp_lfcc.tools.mouse_down", return_value="left") as md:
                executor.execute("computer", {"action": "mouse_down"})
            md.assert_called_once_with("left")
            with mock.patch("adlp_lfcc.tools.mouse_up", return_value="right") as mu:
                executor.execute("computer", {"action": "mouse_up", "button": "right"})
            mu.assert_called_once_with("right")
            with mock.patch("adlp_lfcc.tools.key_down", return_value=["w"]) as kd:
                result = executor.execute("computer", {"action": "key_down", "keys": ["w"]})
            kd.assert_called_once_with(["w"])
            self.assertEqual(result["keys"], ["w"])
            with mock.patch("adlp_lfcc.tools.hold_keys", return_value=["w"]) as hk:
                executor.execute("computer", {"action": "hold", "keys": ["w"], "seconds": 1.2})
            self.assertEqual(hk.call_args[0][:2], (["w"], 1.2))

    def test_sequence_runs_steps_locally_and_scans_sensitivity(self) -> None:
        with mock.patch("adlp_lfcc.tools.get_screen_size", return_value=(2000, 1000)):
            executor = ToolExecutor(view_size=(1000, 500))
            with mock.patch("adlp_lfcc.tools.key_down", return_value=["w"]) as kd, \
                 mock.patch("adlp_lfcc.tools.key_up", return_value=["w"]) as ku:
                result = executor.execute("computer", {"action": "sequence", "steps": [
                    {"action": "key_down", "keys": ["w"]},
                    {"action": "wait", "seconds": 0.01},
                    {"action": "key_up", "keys": ["w"]},
                ]})
            self.assertEqual(result["count"], 3)
            self.assertEqual(kd.call_count, 1)
            self.assertEqual(ku.call_count, 1)
            with self.assertRaises(ToolError):
                executor.execute("computer", {"action": "sequence", "steps": [{"action": "sequence", "steps": []}]})
            self.assertIsNotNone(sensitivity_reason("computer", {"action": "sequence", "steps": [
                {"action": "type", "text": "确认删除这封邮件"}]}))

    def test_sequence_releases_held_keys_when_a_later_step_fails(self) -> None:
        with mock.patch("adlp_lfcc.tools.get_screen_size", return_value=(2000, 1000)):
            executor = ToolExecutor(view_size=(1000, 500))
        with mock.patch("adlp_lfcc.tools.key_down", return_value=["w"]) as kd, \
             mock.patch("adlp_lfcc.tools.release_all_inputs") as rel:
            with self.assertRaises(ToolError):
                executor.execute("computer", {"action": "sequence", "steps": [
                    {"action": "key_down", "keys": ["w"]},
                    {"action": "left_click", "x": -5, "y": 0},
                ]})
            rel.assert_called_once()

    def test_release_all_releases_keys_and_buttons(self) -> None:
        with mock.patch("adlp_lfcc.tools._send_inputs") as send, \
             mock.patch("adlp_lfcc.tools._mouse_button") as button:
            tools_mod._HELD_VKS.update({0x57, 0x10})
            tools_mod._HELD_BUTTONS.update({"left", "right"})
            tools_mod.release_all_inputs()
            self.assertEqual(tools_mod._HELD_VKS, set())
            self.assertEqual(tools_mod._HELD_BUTTONS, set())
            self.assertEqual(button.call_count, 2)
            self.assertTrue(send.called)

if __name__ == "__main__":
    unittest.main()
