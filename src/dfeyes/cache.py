"""缓存层：按 图片 SHA256 + 规范化 prompt + 通道 + 模型 缓存，带 TTL 与 LRU 容量清理。

设计要点（修复原方案三个实测缺陷）：
- prompt 先规范化再进 key -> 同义不同写法也能命中；
- TTL 7 天 + 容量 5000 条，超限按最近最少使用清理；
- 命中时记录真实磁盘读取耗时（毫秒级），不是首次调用的 API 延迟。
"""

import hashlib
import json
import os
import time

from .normalize import normalize_prompt

DEFAULT_TTL_SECONDS = 7 * 24 * 3600
DEFAULT_MAX_ENTRIES = 5000


def cache_dir() -> str:
    base = os.environ.get("DFEYES_HOME") or os.path.join(
        os.path.expanduser("~"), ".deepseek-free-eyes"
    )
    return os.path.join(base, "cache")


def _key(image_hash: str, prompt: str, channel: str, model: str) -> str:
    payload = f"{image_hash}|{normalize_prompt(prompt)}|{channel}|{model}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _entry_path(ckey: str) -> str:
    return os.path.join(cache_dir(), ckey + ".json")


def lookup(image_hash: str, prompt: str, channel: str, model: str):
    """命中返回 (result_dict, elapsed_ms, True)，未命中返回 (None, 0, False)。"""
    start = time.monotonic()
    path = _entry_path(_key(image_hash, prompt, channel, model))
    if not os.path.exists(path):
        return None, 0, False
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        age = time.time() - data.get("ts", 0)
        if age > DEFAULT_TTL_SECONDS:
            os.remove(path)
            return None, 0, False
        os.utime(path, None)  # 刷新 LRU
        elapsed_ms = int((time.monotonic() - start) * 1000)
        return data, elapsed_ms, True
    except Exception:
        return None, 0, False


def store(image_hash: str, prompt: str, channel: str, model: str, result: dict) -> None:
    try:
        os.makedirs(cache_dir(), exist_ok=True)
        data = dict(result)
        data["ts"] = time.time()
        path = _entry_path(_key(image_hash, prompt, channel, model))
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
        _enforce_capacity()
    except Exception:
        pass  # 缓存失败不阻塞主流程


def _enforce_capacity() -> None:
    try:
        files = [
            (os.path.getmtime(os.path.join(cache_dir(), f)), os.path.join(cache_dir(), f))
            for f in os.listdir(cache_dir())
            if f.endswith(".json")
        ]
        if len(files) > DEFAULT_MAX_ENTRIES:
            files.sort()  # 最旧在前
            for _, path in files[: len(files) - DEFAULT_MAX_ENTRIES]:
                os.remove(path)
    except Exception:
        pass
