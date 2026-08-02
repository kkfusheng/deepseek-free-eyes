"""Provider 抽象基类与统一返回结构。"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ProviderResult:
    ok: bool
    text: str = ""
    error: str = ""
    error_kind: str = ""  # "", "rate_limit", "auth", "network", "empty", "rejected"
    latency_ms: int = 0
    attempts: list = field(default_factory=list)


class Provider(ABC):
    """一个视觉通道。实现 call() 并在内部完成错误分类。"""

    name: str = ""
    priority: int = 100  # 越小越优先
    model: str = ""
    task_types = ("image_reasoning",)  # 该通道可服务的任务类型

    @abstractmethod
    def call(self, **kwargs) -> ProviderResult:
        ...

    def available(self) -> bool:
        """通道是否可用（key 是否配置、运行时是否在跑）。默认 True，子类按需覆盖。"""
        return True
