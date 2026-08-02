"""百度 OCR 通道（标准库 urllib：OAuth token + OCR 请求）。"""

import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from .base import Provider, ProviderResult

TOKEN_URL = "https://aip.baidubce.com/oauth/2.0/token"
OCR_URL = "https://aip.baidubce.com/rest/2.0/ocr/v1/{api}"


def _env(name):
    return os.environ.get(name) or ""


class BaiduOcrProvider(Provider):
    name = "baidu-ocr"
    priority = 50
    model = "general_basic"
    task_types = ("ocr",)

    def available(self) -> bool:
        return bool(_env("BAIDU_API_KEY") and _env("BAIDU_SECRET_KEY"))

    def call(self, image_path: str, accurate: bool = False, timeout: int = 60, **kwargs) -> ProviderResult:
        attempts = [f"baidu-ocr:{'accurate_basic' if accurate else 'general_basic'}"]
        if not self.available():
            return ProviderResult(False, error="BAIDU_API_KEY / BAIDU_SECRET_KEY not set", error_kind="auth", attempts=attempts)
        start = time.monotonic()
        try:
            ak, sk = _env("BAIDU_API_KEY"), _env("BAIDU_SECRET_KEY")
            token_url = f"{TOKEN_URL}?grant_type=client_credentials&client_id={urllib.parse.quote(ak)}&client_secret={urllib.parse.quote(sk)}"
            with urllib.request.urlopen(token_url, timeout=30) as resp:
                token = json.loads(resp.read().decode("utf-8")).get("access_token", "")
            if not token:
                return ProviderResult(False, error="baidu token fetch returned empty", error_kind="auth", latency_ms=int((time.monotonic() - start) * 1000), attempts=attempts)
            api = "accurate_basic" if accurate else "general_basic"
            with open(image_path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")
            body = urllib.parse.urlencode({
                "image": b64,
                "language_type": "CHN_ENG",
                "detect_direction": "true",
            }).encode("utf-8")
            url = OCR_URL.format(api=api) + f"?access_token={urllib.parse.quote(token)}"
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                r = json.loads(resp.read().decode("utf-8"))
            latency = int((time.monotonic() - start) * 1000)
            if r.get("error_code"):
                code = r["error_code"]
                kind = "rate_limit" if code in (17, 18) else ("auth" if code in (110, 111) else "rejected")
                return ProviderResult(False, error=f"baidu-ocr error={code} {r.get('error_msg','')}", error_kind=kind, latency_ms=latency, attempts=attempts)
            lines = [w.get("words", "") for w in r.get("words_result", [])]
            return ProviderResult(True, text="\n".join(lines), latency_ms=latency, attempts=attempts)
        except urllib.error.HTTPError as e:
            return ProviderResult(False, error=f"baidu-ocr status={e.code}", error_kind="rate_limit" if e.code == 429 else "network", latency_ms=int((time.monotonic() - start) * 1000), attempts=attempts)
        except Exception as e:
            return ProviderResult(False, error=f"baidu-ocr failed: {e}", error_kind="network", latency_ms=int((time.monotonic() - start) * 1000), attempts=attempts)
