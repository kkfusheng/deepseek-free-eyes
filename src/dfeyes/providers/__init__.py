"""通道注册表。"""

from .baidu import BaiduOcrProvider
from .local import LocalProvider
from .mineru import MineruProvider
from .windows_ocr import WindowsOcrProvider
from .zhipu import ZhipuProvider


def all_providers() -> list:
    return [
        ZhipuProvider("glm"),
        ZhipuProvider("glm-strong"),
        ZhipuProvider("glm-thinking"),
        MineruProvider("flash"),
        BaiduOcrProvider(),
        WindowsOcrProvider(),
        LocalProvider(),
    ]


__all__ = [
    "ZhipuProvider",
    "MineruProvider",
    "BaiduOcrProvider",
    "WindowsOcrProvider",
    "LocalProvider",
    "all_providers",
]
