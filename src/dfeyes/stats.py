"""统计：JSONL 事件日志 + 聚合（命中率 / 降级率 / 通道健康度 / 估算成本）。"""

import json
import os
import time

_EVENT_FIELDS = [
    "ts", "task_type", "tool_used", "latency_ms", "cached",
    "degraded", "attempts", "error_kind", "error",
]


def home_dir() -> str:
    return os.environ.get("DFEYES_HOME") or os.path.join(
        os.path.expanduser("~"), ".deepseek-free-eyes"
    )


def log_path() -> str:
    return os.path.join(home_dir(), "events.jsonl")


def record(**kwargs) -> None:
    try:
        os.makedirs(home_dir(), exist_ok=True)
        evt = {"ts": time.time()}
        for k in _EVENT_FIELDS:
            if k in kwargs and kwargs[k] is not None:
                evt[k] = kwargs[k]
        with open(log_path(), "a", encoding="utf-8") as f:
            f.write(json.dumps(evt, ensure_ascii=False) + "\n")
    except Exception:
        pass


def summary() -> dict:
    """聚合事件日志，返回统计摘要。"""
    total = 0
    cached = 0
    degraded = 0
    latency_sum = 0.0
    latency_n = 0
    by_channel = {}
    errors = {}
    try:
        with open(log_path(), "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    e = json.loads(line)
                except Exception:
                    continue
                total += 1
                if e.get("cached"):
                    cached += 1
                if e.get("degraded"):
                    degraded += 1
                if e.get("latency_ms"):
                    latency_sum += e["latency_ms"]
                    latency_n += 1
                tool = e.get("tool_used", "?")
                c = by_channel.setdefault(tool, {"calls": 0, "failures": 0})
                c["calls"] += 1
                if e.get("error_kind"):
                    c["failures"] += 1
                    errors[e["error_kind"]] = errors.get(e["error_kind"], 0) + 1
    except FileNotFoundError:
        pass
    return {
        "total": total,
        "cache_hits": cached,
        "cache_rate": (cached / total) if total else 0.0,
        "degraded": degraded,
        "degraded_rate": (degraded / total) if total else 0.0,
        "avg_latency_ms": (latency_sum / latency_n) if latency_n else 0,
        "channels": by_channel,
        "errors": errors,
    }
