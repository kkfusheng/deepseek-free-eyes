"""智谱 GLM 视觉理解通道（OpenAI 兼容 chat/completions，纯 urllib）。

三个模型实例：
- glm           glm-4v-flash            免费·稳定（默认）
- glm-strong    glm-4.6v-flash          免费·更强·易限流（强备）
- glm-thinking  glm-4.1v-thinking-flash 免费·复杂推理
"""

import base64
import json
import os
import time
import urllib.error
import urllib.request

from .base import Provider, ProviderResult

API_URL = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
MAX_IMAGE_MB = 15


def _env(name):
    return os.environ.get(name) or ""


def _classify(status: int, body_text: str):
    """把 HTTP 状态码与响应体映射为错误类别。"""
    if status in (401, 403):
        return "auth", f"status={status} auth failed"
    if status == 429:
        return "rate_limit", f"status=429 rate limited"
    if status >= 500:
        return "network", f"status={status} server error"
    return "rejected", f"status={status} rejected: {body_text[:200]}"


class ZhipuProvider(Provider):
    def __init__(self, channel: str):
        self.channel = channel
        if channel == "glm":
            self.name, self.model, self.priority = "glm", "glm-4v-flash", 10
        elif channel == "glm-strong":
            self.name, self.model, self.priority = "glm-strong", "glm-4.6v-flash", 20
        elif channel == "glm-thinking":
            self.name, self.model, self.priority = "glm-thinking", "glm-4.1v-thinking-flash", 30
        else:
            raise ValueError(f"unknown zhipu channel: {channel}")

    def available(self) -> bool:
        return bool(_env("GLM_API_KEY"))

    def call(self, image_path: str, prompt: str, timeout: int = 90) -> ProviderResult:
        attempts = [f"{self.name}:{self.model}"]
        start = time.monotonic()
        api_key = _env("GLM_API_KEY")
        if not api_key:
            return ProviderResult(False, error="GLM_API_KEY not set", error_kind="auth", attempts=attempts)

        size_mb = os.path.getsize(image_path) / (1024 * 1024)
        if size_mb > MAX_IMAGE_MB:
            return ProviderResult(
                False,
                error=f"image too large ({size_mb:.1f}MB > {MAX_IMAGE_MB}MB); downscale or use `vision doc`",
                error_kind="rejected",
                attempts=attempts,
            )

        mime = {
            ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
            ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp",
        }.get(os.path.splitext(image_path)[1].lower(), "image/png")
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")

        body = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
        }
        req = urllib.request.Request(
            API_URL,
            data=json.dumps(body).encode("utf-8"),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            latency = int((time.monotonic() - start) * 1000)
            try:
                content = data["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError):
                return ProviderResult(False, error="empty response content", error_kind="empty", latency_ms=latency, attempts=attempts)
            if not content:
                return ProviderResult(False, error="empty response content", error_kind="empty", latency_ms=latency, attempts=attempts)
            return ProviderResult(True, text=content, latency_ms=latency, attempts=attempts)
        except urllib.error.HTTPError as e:
            latency = int((time.monotonic() - start) * 1000)
            try:
                body_text = e.read().decode("utf-8", "replace")
            except Exception:
                body_text = ""
            kind, msg = _classify(e.code, body_text)
            return ProviderResult(False, error=msg, error_kind=kind, latency_ms=latency, attempts=attempts)
        except urllib.error.URLError as e:
            latency = int((time.monotonic() - start) * 1000)
            return ProviderResult(False, error=f"network: {e.reason}", error_kind="network", latency_ms=latency, attempts=attempts)
        except Exception as e:
            latency = int((time.monotonic() - start) * 1000)
            return ProviderResult(False, error=f"request failed: {e}", error_kind="network", latency_ms=latency, attempts=attempts)
