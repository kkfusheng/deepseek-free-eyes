"""MinerU 文档解析通道（subprocess 调 mineru-open-api CLI）。

已知坑（实测修复）：npm 全局 bin 目录可能不在 PATH（如 ~/.npm-global）。
启动前探测 npm prefix -g / %APPDATA%\\npm / ~/.npm-global 并加入 PATH。
"""

import glob
import os
import shutil
import subprocess
import sys
import tempfile
import time

from .base import Provider, ProviderResult

NPM_GLOBAL_CANDIDATES = [
    "%APPDATA%\\npm",  # Windows npm 默认
    "~/.npm-global",
    "~/npm",
]


def _expand(p: str) -> str:
    return os.path.expandvars(os.path.expanduser(p))


def find_mineru_cli() -> str:
    """返回 mineru-open-api 可执行名（cmd/ps1/exe），找不到返回空串。"""
    exe = shutil.which("mineru-open-api")
    if exe:
        return exe
    # npm prefix -g
    try:
        prefix = subprocess.run(
            ["npm", "prefix", "-g"], capture_output=True, text=True, timeout=30
        ).stdout.strip()
        if prefix:
            for name in ("mineru-open-api.cmd", "mineru-open-api.ps1", "mineru-open-api.exe", "mineru-open-api"):
                cand = os.path.join(prefix, name)
                if os.path.exists(cand):
                    return cand
    except Exception:
        pass
    for base in NPM_GLOBAL_CANDIDATES:
        d = _expand(base)
        if os.path.isdir(d):
            for name in ("mineru-open-api.cmd", "mineru-open-api.ps1", "mineru-open-api.exe", "mineru-open-api"):
                cand = os.path.join(d, name)
                if os.path.exists(cand):
                    return cand
    return ""


class MineruProvider(Provider):
    name = "mineru"
    priority = 40
    model = "mineru-open-api"
    task_types = ("document_parsing",)

    def __init__(self, mode: str = "flash"):
        self.mode = mode
        self.cli = find_mineru_cli()

    def available(self) -> bool:
        if not self.cli:
            self.cli = find_mineru_cli()
        return bool(self.cli)

    def call(self, file_path: str, timeout: int = 600, **kwargs) -> ProviderResult:
        attempts = [f"mineru-{self.mode}"]
        if not self.available():
            return ProviderResult(
                False,
                error="mineru-open-api CLI not found; run: npm install -g mineru-open-api",
                error_kind="rejected",
                attempts=attempts,
            )
        start = time.monotonic()
        out_dir = tempfile.mkdtemp(prefix="dfeyes-mineru-")
        cmd = [self.cli, "flash-extract" if self.mode == "flash" else "extract", file_path, "-o", out_dir]
        if self.mode == "extract":
            cmd += ["-f", "md"]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
            if proc.returncode != 0:
                return ProviderResult(
                    False,
                    error=f"mineru {self.mode} failed (exit {proc.returncode}): {proc.stderr[-300:]}",
                    error_kind="network",
                    latency_ms=int((time.monotonic() - start) * 1000),
                    attempts=attempts,
                )
            mds = glob.glob(os.path.join(out_dir, "**", "*.md"), recursive=True)
            if not mds:
                return ProviderResult(
                    False,
                    error="mineru produced no markdown",
                    error_kind="empty",
                    latency_ms=int((time.monotonic() - start) * 1000),
                    attempts=attempts,
                )
            with open(mds[0], "r", encoding="utf-8") as f:
                text = f.read()
            return ProviderResult(
                True,
                text=text,
                latency_ms=int((time.monotonic() - start) * 1000),
                attempts=attempts,
            )
        except subprocess.TimeoutExpired:
            return ProviderResult(False, error=f"mineru timeout after {timeout}s", error_kind="network", latency_ms=int((time.monotonic() - start) * 1000), attempts=attempts)
        except Exception as e:
            return ProviderResult(False, error=f"mineru failed: {e}", error_kind="network", latency_ms=int((time.monotonic() - start) * 1000), attempts=attempts)
