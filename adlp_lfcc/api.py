"""Minimal stdlib DeepSeek Chat Completions client (no vendor SDK downloads)."""
from __future__ import annotations

import base64
import json
import socket
import time
import urllib.error
import urllib.request
import uuid
from typing import Any, Mapping, Sequence

DEFAULT_TIMEOUT = 150
RETRYABLE_STATUS = frozenset((429, 500, 502, 503, 504))


class DeepSeekAPIError(RuntimeError):
    """A request that DeepSeek could not complete."""

    def __init__(self, message: str, *, status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


class CancelledError(RuntimeError):
    """Raised when the user presses Stop between steps or during a retry."""


def api_root(base_url: str) -> str:
    """Accept base URLs, /v1 roots, or a full chat-completions endpoint."""
    root = (base_url or "").strip().rstrip("/")
    for suffix in ("/chat/completions", "/models"):
        if root.endswith(suffix):
            root = root[: -len(suffix)]
            break
    return root


def chat_endpoint(base_url: str) -> str:
    return api_root(base_url) + "/chat/completions"


def models_endpoint(base_url: str) -> str:
    return api_root(base_url) + "/models"


def asr_endpoint(base_url: str) -> str:
    root = api_root(base_url)
    if root.endswith("/v1"):
        return root + "/tools/asr"
    return root + "/v1/tools/asr"


def image_data_url(image_bytes: bytes, mime: str = "image/jpeg") -> str:
    return "data:" + mime + ";base64," + base64.b64encode(image_bytes).decode("ascii")


def image_part(image_bytes: bytes, mime: str = "image/jpeg") -> dict[str, Any]:
    return {"type": "image_url", "image_url": {"url": image_data_url(image_bytes, mime), "detail": "high"}}


def _error_detail(raw: bytes) -> tuple[str, str | None]:
    text = raw.decode("utf-8", errors="replace").strip()
    try:
        data = json.loads(text)
        error = data.get("error") if isinstance(data, dict) else None
        if isinstance(error, dict):
            code = error.get("code")
            return str(error.get("message") or text), str(code) if code is not None else None
        if isinstance(error, str):
            return error, None
    except ValueError:
        pass
    return (text[:1000] or "empty response body"), None


class DeepSeekClient:
    """Small blocking client. The UI runs it on a worker thread."""

    def __init__(self, *, api_key: str, base_url: str, model: str, reasoning_effort: str = "low",
                 timeout: int = DEFAULT_TIMEOUT):
        if not api_key.strip():
            raise ValueError("DeepSeek API Key 为空：请先在设置里填写或设置 DEEPSEEK_API_KEY。")
        self.api_key = api_key.strip()
        self.base_url = base_url.strip().rstrip("/") or "https://api.deepseek.com"
        self.model = model.strip() or "deepseek-flash"
        self.reasoning_effort = reasoning_effort.strip() or "low"
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": "Bearer " + self.api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "ADLP-LFCC/1.0",
        }

    def _read_json(self, req: urllib.request.Request) -> Any:
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read()
            except Exception:
                raw = b""
            detail, code = _error_detail(raw)
            try:
                exc.close()
            except Exception:
                pass
            raise DeepSeekAPIError(f"DeepSeek API HTTP {exc.code}: {detail}", status=exc.code, code=code) from exc
        except (TimeoutError, socket.timeout) as exc:
            raise DeepSeekAPIError("请求 DeepSeek API 超时，请检查网络后重试。") from exc
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            raise DeepSeekAPIError(f"无法连接 DeepSeek API：{reason}") from exc
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            preview = raw.decode("utf-8", errors="replace")[:500]
            raise DeepSeekAPIError(f"DeepSeek API 返回的不是 JSON：{preview}") from exc

    def chat(self, messages: Sequence[Mapping[str, Any]], tools: Sequence[Mapping[str, Any]] | None = None, *,
             cancel_event: Any = None) -> dict[str, Any]:
        """Return the assistant message object, including reasoning_content/tool_calls when present."""
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": list(messages),
            "reasoning_effort": self.reasoning_effort,
            "stream": False,
        }
        if tools:
            payload["tools"] = list(tools)
            payload["tool_choice"] = "auto"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        url = chat_endpoint(self.base_url)
        last_error: DeepSeekAPIError | None = None
        for attempt in range(3):
            if cancel_event is not None and cancel_event.is_set():
                raise CancelledError("已停止")
            req = urllib.request.Request(url, data=data, headers=self._headers(), method="POST")
            try:
                response = self._read_json(req)
                choices = response.get("choices") if isinstance(response, dict) else None
                if not isinstance(choices, list) or not choices:
                    message = response.get("error", {}).get("message") if isinstance(response, dict) and isinstance(response.get("error"), dict) else None
                    raise DeepSeekAPIError("DeepSeek API 没有返回 choices" + (f"：{message}" if message else ""))
                choice = choices[0]
                message = choice.get("message") if isinstance(choice, dict) else None
                if not isinstance(message, dict):
                    raise DeepSeekAPIError("DeepSeek API 的 choices[0].message 格式异常")
                return message
            except DeepSeekAPIError as exc:
                last_error = exc
                if exc.status not in RETRYABLE_STATUS or attempt == 2:
                    raise
                delay = 1.5 * (2 ** attempt)
                if cancel_event is not None:
                    if cancel_event.wait(delay):
                        raise CancelledError("已停止")
                else:
                    time.sleep(delay)
        assert last_error is not None
        raise last_error

    def list_models(self) -> list[str]:
        req = urllib.request.Request(models_endpoint(self.base_url), headers=self._headers(), method="GET")
        data = self._read_json(req)
        values = data.get("data") if isinstance(data, dict) else None
        if not isinstance(values, list):
            return []
        return [str(item["id"]) for item in values if isinstance(item, dict) and "id" in item]

    def chat_stream(
        self,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]] | None = None,
        *,
        cancel_event: Any = None,
        on_delta: Any = None,
    ) -> dict[str, Any]:
        """Stream one assistant message via SSE and return the accumulated message.

        ``on_delta`` receives each raw delta dict.  The final object matches the
        non-streaming message shape so the same conversation history can be used.
        """
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": list(messages),
            "reasoning_effort": self.reasoning_effort,
            "stream": True,
        }
        if tools:
            payload["tools"] = list(tools)
            payload["tool_choice"] = "auto"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = self._headers()
        headers["Accept"] = "text/event-stream"
        req = urllib.request.Request(chat_endpoint(self.base_url), data=data, headers=headers, method="POST")
        content: list[str] = []
        reasoning: list[str] = []
        calls: dict[int, dict[str, Any]] = {}
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                for raw_line in response:
                    if cancel_event is not None and cancel_event.is_set():
                        raise CancelledError("已停止")
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    data_text = line[5:].strip()
                    if data_text == "[DONE]":
                        break
                    try:
                        event = json.loads(data_text)
                    except ValueError:
                        continue
                    choices = event.get("choices") if isinstance(event, dict) else None
                    if not isinstance(choices, list) or not choices:
                        continue
                    choice = choices[0] if isinstance(choices[0], dict) else {}
                    delta = choice.get("delta")
                    if not isinstance(delta, dict):
                        continue
                    part = delta.get("content")
                    if isinstance(part, str):
                        content.append(part)
                    part_reasoning = delta.get("reasoning_content")
                    if isinstance(part_reasoning, str):
                        reasoning.append(part_reasoning)
                    for item in delta.get("tool_calls") or []:
                        if not isinstance(item, dict):
                            continue
                        try:
                            idx = int(item.get("index", 0))
                        except (TypeError, ValueError):
                            idx = 0
                        slot = calls.setdefault(idx, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                        if isinstance(item.get("id"), str):
                            slot["id"] = item["id"]
                        if isinstance(item.get("type"), str):
                            slot["type"] = item["type"]
                        function = item.get("function") if isinstance(item.get("function"), dict) else {}
                        if isinstance(function.get("name"), str):
                            slot["function"]["name"] += function["name"]
                        if isinstance(function.get("arguments"), str):
                            slot["function"]["arguments"] += function["arguments"]
                    if callable(on_delta):
                        on_delta(delta)
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read()
            except Exception:
                raw = b""
            detail, code = _error_detail(raw)
            try:
                exc.close()
            except Exception:
                pass
            raise DeepSeekAPIError(f"DeepSeek API HTTP {exc.code}: {detail}", status=exc.code, code=code) from exc
        except (TimeoutError, socket.timeout) as exc:
            raise DeepSeekAPIError("流式请求 DeepSeek API 超时，请检查网络后重试。") from exc
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            raise DeepSeekAPIError(f"无法连接 DeepSeek API：{reason}") from exc

        message: dict[str, Any] = {"role": "assistant", "content": "".join(content)}
        if reasoning:
            message["reasoning_content"] = "".join(reasoning)
        if calls:
            message["tool_calls"] = [calls[idx] for idx in sorted(calls)]
        return message

    def transcribe(self, wav_bytes: bytes, *, filename: str = "speech.wav") -> str:
        """Transcribe a 16-bit PCM WAV recording using DeepSeek ASR (non-streaming)."""
        boundary = "----ADLP-LFCC-" + uuid.uuid4().hex
        head = (
            "--" + boundary + "\r\n"
            "Content-Disposition: form-data; name=\"file\"; filename=\"" + filename + "\"\r\n"
            "Content-Type: audio/wav\r\n\r\n"
        ).encode("utf-8")
        body = head + wav_bytes + ("\r\n--" + boundary + "--\r\n").encode("utf-8")
        headers = self._headers()
        headers["Content-Type"] = "multipart/form-data; boundary=" + boundary
        headers["Accept"] = "application/json"
        req = urllib.request.Request(asr_endpoint(self.base_url), data=body, headers=headers, method="POST")
        data = self._read_json(req)
        if not isinstance(data, dict) or not isinstance(data.get("text"), str):
            raise DeepSeekAPIError("DeepSeek ASR 返回格式异常：缺少 text")
        return data["text"].strip()

    def test_connection(self) -> list[str]:
        try:
            models = self.list_models()
            if models:
                return models
        except DeepSeekAPIError as exc:
            # Some compatible relays do not implement GET /models. In that case a tiny chat is the honest probe.
            if exc.status not in (404, 405):
                raise
        self.chat([{"role": "user", "content": "只回复 OK"}], None)
        return []
