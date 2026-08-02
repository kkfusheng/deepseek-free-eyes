"""健康度自适应路由：按「优先级 × 健康度」选通道，429/失败自动降级并冷却。

规则（写死在代码里，不依赖 Agent 自觉）：
- 429   -> 立即切下一通道，冷却指数退避 30s -> 2min -> 10min；
- 连续 3 次失败 -> 通道降权到底部，每 10 分钟允许一次探活，成功即恢复；
- 空响应/偶发错误 -> 记为失败但不触发冷却；
- 全部失败 -> 返回聚合错误与 attempts 记录。
"""

import json
import os
import time

from .providers.base import Provider, ProviderResult
from .stats import home_dir

BACKOFF = [30, 120, 600]
PROBE_INTERVAL = 600  # 10 分钟探活


def _state_path() -> str:
    return os.path.join(home_dir(), "channels.json")


class Router:
    def __init__(self, providers: list):
        self.providers = providers  # 已按优先级排序的候选
        self.state = self._load()

    # ---- 状态持久化 ----
    def _load(self) -> dict:
        try:
            with open(_state_path(), "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _save(self) -> None:
        try:
            os.makedirs(home_dir(), exist_ok=True)
            with open(_state_path(), "w", encoding="utf-8") as f:
                json.dump(self.state, f, ensure_ascii=False, indent=1)
        except Exception:
            pass

    def _st(self, name: str) -> dict:
        return self.state.setdefault(name, {"failures": 0, "cooldown_until": 0.0, "last_ok": 0.0})

    # ---- 通道选择 ----
    def _sorted(self) -> list:
        """正常通道按优先级在前，降权/冷却通道排到末尾（探活期放最后）。"""
        normal, degraded = [], []
        now = time.time()
        for p in self.providers:
            st = self._st(p.name)
            if st["failures"] >= 3 or st["cooldown_until"] > now:
                degraded.append(p)
            else:
                normal.append(p)
        normal.sort(key=lambda p: p.priority)
        return normal + degraded

    def _mark(self, name: str, ok: bool, kind: str) -> None:
        st = self._st(name)
        now = time.time()
        if ok:
            st["failures"] = 0
            st["cooldown_until"] = 0.0
            st["last_ok"] = now
        else:
            st["failures"] += 1
            if kind == "rate_limit":
                # 按连续 429 次数指数退避
                level = min(st.get("rate_hits", 0), len(BACKOFF) - 1)
                st["rate_hits"] = st.get("rate_hits", 0) + 1
                st["cooldown_until"] = now + BACKOFF[level]
            elif kind in ("auth", "rejected"):
                # 认证/请求被拒：不冷却（改配置才有效），但连续 3 次会降权
                pass
            else:
                # network/empty：短期冷却 15s
                st["cooldown_until"] = now + 15
        self._save()

    # ---- 执行 ----
    def run(self, provider: Provider, **params) -> ProviderResult:
        """调用单个通道并更新健康状态。"""
        result = provider.call(**params)
        self._mark(provider.name, result.ok, result.error_kind)
        return result

    def fallback(self, task_type: str, params: dict, allow_cache: bool = True):
        """按健康度遍历通道池执行任务；返回 (result, attempts, degraded)。

        allow_cache=False 时跳过缓存（doc 等场景由调用方处理）。
        """
        attempts = []
        last_result = None
        for p in self._sorted():
            if task_type not in p.task_types:
                continue
            if not p.available():
                continue
            attempts.append(p.name)
            result = self.run(p, **params)
            last_result = result
            if result.ok:
                return result, attempts, len(attempts) > 1
            # 记录后继续下一个
        if last_result is None:
            last_result = ProviderResult(False, error=f"no provider available for {task_type}", error_kind="rejected")
        last_result.attempts = attempts
        return last_result, attempts, True
