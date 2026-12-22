"""Interacts with the local-only ComfyUI service."""

from __future__ import annotations

import json
import time
from threading import Event
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4


def _format_validation_error(response: dict) -> str:
    """Condense ComfyUI /prompt node validation failures into a short readable reason."""
    parts: list[str] = []
    node_errors = response.get("node_errors")
    if isinstance(node_errors, dict):
        for node_id, detail in node_errors.items():
            if not isinstance(detail, dict):
                continue
            class_type = str(detail.get("class_type") or f"#{node_id}")
            errors = detail.get("errors")
            if isinstance(errors, list) and errors:
                for item in errors[:3]:
                    if not isinstance(item, dict):
                        continue
                    msg = str(item.get("message") or "").strip()
                    extra = str(item.get("details") or "").strip()
                    piece = f"{msg}（{extra}）" if (msg and extra) else (msg or extra)
                    if piece:
                        parts.append(f"{class_type}: {piece}")
            elif detail.get("message"):
                parts.append(f"{class_type}: {detail['message']}")
    top = response.get("error")
    if not parts and isinstance(top, dict):
        msg = str(top.get("message") or "").strip()
        extra = str(top.get("details") or "").strip()
        if msg or extra:
            parts.append(f"{msg}（{extra}）" if (msg and extra) else (msg or extra))
    elif not parts and top:
        parts.append(str(top).strip())
    return "；".join(parts[:3]) if parts else str(response)[:400]


def _format_execution_error(status: dict) -> str:
    """Extract the actually failing node and exception message from ComfyUI /history status.messages."""
    messages = status.get("messages")
    if isinstance(messages, list):
        for entry in reversed(messages):
            if not (isinstance(entry, (list, tuple)) and len(entry) >= 2):
                continue
            kind, payload = entry[0], entry[1]
            if kind == "execution_error" and isinstance(payload, dict):
                node = str(payload.get("node_type") or payload.get("node_id") or "").strip()
                exc_type = str(payload.get("exception_type") or "").strip()
                exc_msg = str(payload.get("exception_message") or "").strip()
                first_line = next((line.strip() for line in exc_msg.splitlines() if line.strip()), "")
                if node and first_line:
                    return f"{node} ({exc_type}): {first_line}" if exc_type else f"{node}: {first_line}"
                if first_line:
                    return f"{exc_type}: {first_line}" if exc_type else first_line
                if node or exc_type:
                    return f"{node} ({exc_type})" if (node and exc_type) else (node or exc_type)
            if kind == "execution_interrupted":
                return "任务已被中断"
    status_str = str(status.get("status_str") or "").strip()
    return f"状态={status_str}" if status_str else "后端未返回具体异常信息"


class ComfyError(RuntimeError):
    pass


class ComfyBackend:
    def __init__(self, port: int = 8188) -> None:
        self.base = f"http://127.0.0.1:{port}"
        self.opener = build_opener(ProxyHandler({}))

    def _request(self, route: str, payload: dict | None = None, *, timeout: float = 10) -> bytes:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {} if data is None else {"Content-Type": "application/json"}
        return self._send(route, data, headers, timeout)

    def _send(self, route: str, data: bytes | None, headers: dict, timeout: float) -> bytes:
        try:
            with self.opener.open(Request(self.base + route, data=data, headers=headers),
                                  timeout=timeout) as response:
                return response.read()
        except HTTPError as exc:
            raw = exc.read(4096).decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw)
                reason = _format_validation_error(parsed) if isinstance(parsed, dict) else raw
            except ValueError:
                reason = raw
            raise ComfyError(f"ComfyUI HTTP {exc.code}: {reason}") from exc
        except OSError as exc:
            raise ComfyError(f"ComfyUI 请求失败：{exc}") from exc

    def status(self) -> dict:
        return json.loads(self._request("/system_stats"))

    def upload_png(self, image: bytes) -> str:
        boundary = uuid4().hex
        filename = f"sd-studio-{uuid4().hex}.png"
        data = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="image"; '
            f'filename="{filename}"\r\nContent-Type: image/png\r\n\r\n'
        ).encode("ascii") + image + f"\r\n--{boundary}--\r\n".encode("ascii")
        result = json.loads(self._send(
            "/upload/image", data, {"Content-Type": f"multipart/form-data; boundary={boundary}"}, 60,
        ))
        if result.get("type") != "input" or result.get("subfolder") or result.get("name") != filename:
            raise ComfyError("ComfyUI 未按预期登记输入图")
        return filename

    def submit(self, graph: dict, *, client_id: str) -> str:
        response = json.loads(self._request("/prompt", {"prompt": graph, "client_id": client_id}))
        prompt_id = response.get("prompt_id")
        if not isinstance(prompt_id, str) or not prompt_id or response.get("node_errors"):
            raise ComfyError(f"工作流未通过验证：{_format_validation_error(response)}")
        return prompt_id

    def cancel(self, prompt_id: str) -> None:
        if not prompt_id:
            raise ValueError("取消任务必须指定 ComfyUI 任务 ID")
        # Delete the waiting item first, and if the task is already running the second request only interrupts that ID.
        self._request("/queue", {"delete": [prompt_id]})
        self._request("/interrupt", {"prompt_id": prompt_id})

    def wait_image(self, prompt_id: str, output_node: str, *, timeout: float = 900,
                   canceled: Event | None = None, completed: Event | None = None) -> bytes:
        route = "/history/" + quote(prompt_id, safe="")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if canceled is not None and canceled.is_set():
                raise ComfyError("ComfyUI 任务已取消")
            result = json.loads(self._request(route)).get(prompt_id)
            if result is None:
                delay = min(0.5, max(0, deadline - time.monotonic()))
                if completed is None:
                    time.sleep(delay)
                else:
                    completed.wait(delay)
                    completed.clear()
                continue
            status = result.get("status", {})
            if not status.get("completed") or status.get("status_str") != "success":
                raise ComfyError(f"ComfyUI 生成失败：{_format_execution_error(status)}")
            images = result.get("outputs", {}).get(output_node, {}).get("images", [])
            if len(images) != 1 or images[0].get("type") != "output":
                raise ComfyError("ComfyUI 未返回预期的单张输出图")
            image = images[0]
            query = urlencode({
                "filename": image["filename"], "subfolder": image.get("subfolder", ""),
                "type": "output",
            })
            return self._request("/view?" + query, timeout=60)
        raise ComfyError(f"等待 ComfyUI 任务超时：{prompt_id}")

    def wait_text(self, prompt_id: str, output_node: str, *, timeout: float = 180,
                  canceled: Event | None = None, completed: Event | None = None) -> str:
        route = "/history/" + quote(prompt_id, safe="")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if canceled is not None and canceled.is_set():
                raise ComfyError("ComfyUI 任务已取消")
            result = json.loads(self._request(route)).get(prompt_id)
            if result is None:
                delay = min(0.5, max(0, deadline - time.monotonic()))
                if completed is None:
                    time.sleep(delay)
                else:
                    completed.wait(delay)
                    completed.clear()
                continue
            status = result.get("status", {})
            if not status.get("completed") or status.get("status_str") != "success":
                raise ComfyError(f"ComfyUI 文本生成失败：{_format_execution_error(status)}")
            texts = result.get("outputs", {}).get(output_node, {}).get("text", [])
            if not isinstance(texts, list) or not texts:
                raise ComfyError("ComfyUI 未返回预期的文本输出")
            return str(texts[0] or "")
        raise ComfyError(f"等待 ComfyUI 文本生成超时：{prompt_id}")
