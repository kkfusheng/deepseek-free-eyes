"""本地 Ollama 视觉通道（OpenAI 兼容 /v1/chat/completions，数据不出设备）。

自动探测 11434 端口；检测到才启用（可选兜底，不是必装项）。
"""

import base64
import json
import os
import socket
import time
import urllib.error
import urllib.request

from .base import Provider, ProviderResult

LOCAL_URL = "http://127.0.0.1:11434/v1/chat/completions"
DEFAULT_MODEL = "qwen3-vl:4b"


def _env(name):
    return os.environ.get(name) or ""


def port_open(host: str = "127.0.0.1", port: int = 11434, timeout: float = 0.7) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class LocalProvider(Provider):
    name = "local"
    priority = 90
    model = DEFAULT_MODEL
    task_types = ("image_reasoning",)

    def available(self) -> bool:
        return port_open(port=11434)

    def call(self, image_path: str, prompt: str, timeout: int = 120, **kwargs) -> ProviderResult:
        attempts = ["local"]
        if not self.available():
            return ProviderResult(False, error="ollama not running on 11434", error_kind="network", attempts=attempts)
        model = _env("VISION_LOCAL_MODEL") or DEFAULT_MODEL
        start = time.monotonic()
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        body = {
            "model": model,
            "messages": [
                {"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    {"type": "text", "text": prompt},
                ]}
            ],
            "stream": False,
        }
        req = urllib.request.Request(
            LOCAL_URL, data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            content = data["choices"][0]["message"]["content"]
            return ProviderResult(True, text=content, latency_ms=int((time.monotonic() - start) * 1000), attempts=attempts)
        except urllib.error.HTTPError as e:
            kind = "rate_limit" if e.code == 429 else "network"
            return ProviderResult(False, error=f"local status={e.code}", error_kind=kind, latency_ms=int((time.monotonic() - start) * 1000), attempts=attempts)
        except Exception as e:
            return ProviderResult(False, error=f"local failed: {e}", error_kind="network", latency_ms=int((time.monotonic() - start) * 1000), attempts=attempts)
