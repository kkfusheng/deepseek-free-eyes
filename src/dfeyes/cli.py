"""vision CLI：统一入口（识图 / ocr / doc / status / stats / self-test）。

用法：
  vision <image> ["问题"]        图片理解（自动路由简单/复杂）
  vision --ocr <image>           只要文字（百度 -> Windows -> MinerU）
  vision --doc <file>            PDF/文档解析（MinerU）
  vision status                  通道健康度
  vision stats                   命中率/降级率统计
  vision self-test               部署自检
  vision --json ...              输出原始 JSON
"""

import argparse
import hashlib
import os
import struct
import sys
import time
import zlib

from . import cache, stats
from .normalize import normalize_prompt
from .providers import all_providers
from .providers.baidu import BaiduOcrProvider
from .providers.local import LocalProvider
from .providers.mineru import MineruProvider
from .providers.windows_ocr import WindowsOcrProvider
from .providers.zhipu import ZhipuProvider
from .router import Router

COMPLEX_HINTS = ["分析", "解释", "为什么", "推理", "趋势", "数学", "对比", "总结", "原理", "逻辑", "计算", "设计"]

SUBCOMMANDS = {"ocr", "doc", "status", "stats", "self-test"}


# ---------- 图片哈希 ----------
def image_hash(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------- 缓存 ----------
def _lookup_cached(img_hash: str, prompt: str, task_type: str):
    return cache.lookup(img_hash, prompt, task_type, "auto")


def _store_cached(img_hash: str, prompt: str, task_type: str, envelope: dict) -> None:
    cache.store(img_hash, prompt, task_type, "auto", envelope)


# ---------- 通道池 ----------
def image_pools():
    simple = [ZhipuProvider("glm"), ZhipuProvider("glm-strong"), ZhipuProvider("glm-thinking"), LocalProvider()]
    complex_ = [ZhipuProvider("glm-thinking"), ZhipuProvider("glm-strong"), ZhipuProvider("glm"), LocalProvider()]
    return simple, complex_


def ocr_pool():
    return [BaiduOcrProvider(), WindowsOcrProvider(), MineruProvider("flash")]


def doc_pool():
    return [MineruProvider("flash"), MineruProvider("extract")]


# ---------- 输出 ----------
def envelope(task_type, result, attempts, degraded, cached, latency_ms):
    tool_used = attempts[-1] if attempts else "none"
    confidence = {"image_reasoning": "high", "document_parsing": "high", "ocr": "medium"}.get(task_type, "medium")
    return {
        "task_type": task_type,
        "result": result.text if result.ok else "",
        "tool_used": tool_used,
        "confidence": confidence,
        "latency_ms": latency_ms,
        "degraded": degraded,
        "metadata": {"cache": "hit" if cached else "miss", "attempts": attempts},
        "error": result.error if not result.ok else "",
    }


def emit(env, json_out: bool):
    if json_out:
        import json
        print(json.dumps(env, ensure_ascii=False, indent=2))
    else:
        if env.get("error"):
            print(f"[{env['task_type']}] 失败: {env['error']}")
            if env["metadata"].get("attempts"):
                print(f"  尝试过: {', '.join(env['metadata']['attempts'])}")
            return 1
        print(env["result"])
        meta = []
        if env["metadata"].get("cache") == "hit":
            meta.append("缓存命中")
        if env.get("degraded"):
            meta.append(f"降级(尝试: {', '.join(env['metadata']['attempts'])})")
        print(f"[{env['tool_used']} | {env['latency_ms']}ms" + (" | " + ", ".join(meta) if meta else "") + "]")
    return 0


# ---------- 命令实现 ----------
def cmd_image(image: str, prompt: str, json_out: bool, no_cache: bool):
    if not os.path.exists(image):
        print(f"错误: 文件不存在 {image}")
        return 2
    prompt = prompt or "请用中文详细描述这张图片的内容"
    img_hash = image_hash(image)
    if not no_cache:
        data, elapsed, hit = _lookup_cached(img_hash, prompt, "image_reasoning")
        if hit:
            data["metadata"]["cache"] = "hit"
            data["latency_ms"] = elapsed
            stats.record(task_type="image_reasoning", tool_used=data.get("tool_used"), latency_ms=elapsed,
                         cached=True, degraded=data.get("degraded", False), attempts=data.get("metadata", {}).get("attempts"))
            return emit(data, json_out)
    # 复杂任务启发式：命中关键词直接从 thinking 开始
    pools = image_pools()
    pool = pools[1] if any(k in prompt for k in COMPLEX_HINTS) else pools[0]
    router = Router(pool)
    start = time.monotonic()
    result, attempts, degraded = router.fallback("image_reasoning", {"image_path": image, "prompt": prompt})
    latency = int((time.monotonic() - start) * 1000)
    env = envelope("image_reasoning", result, attempts, degraded, False, latency)
    if result.ok and not no_cache:
        _store_cached(img_hash, prompt, "image_reasoning", env)
    stats.record(task_type="image_reasoning", tool_used=env["tool_used"], latency_ms=latency,
                 cached=False, degraded=degraded, attempts=attempts,
                 error_kind=result.error_kind if not result.ok else None, error=result.error if not result.ok else None)
    return emit(env, json_out)


def cmd_ocr(image: str, json_out: bool, no_cache: bool):
    if not os.path.exists(image):
        print(f"错误: 文件不存在 {image}")
        return 2
    img_hash = image_hash(image)
    prompt = "ocr"
    if not no_cache:
        data, elapsed, hit = _lookup_cached(img_hash, prompt, "ocr")
        if hit:
            data["metadata"]["cache"] = "hit"
            data["latency_ms"] = elapsed
            stats.record(task_type="ocr", tool_used=data.get("tool_used"), latency_ms=elapsed,
                         cached=True, degraded=data.get("degraded", False), attempts=data.get("metadata", {}).get("attempts"))
            return emit(data, json_out)
    router = Router(ocr_pool())
    start = time.monotonic()
    result, attempts, degraded = router.fallback("ocr", {"image_path": image})
    latency = int((time.monotonic() - start) * 1000)
    env = envelope("ocr", result, attempts, degraded, False, latency)
    if result.ok and not no_cache:
        _store_cached(img_hash, prompt, "ocr", env)
    stats.record(task_type="ocr", tool_used=env["tool_used"], latency_ms=latency,
                 cached=False, degraded=degraded, attempts=attempts,
                 error_kind=result.error_kind if not result.ok else None, error=result.error if not result.ok else None)
    return emit(env, json_out)


def cmd_doc(file_path: str, json_out: bool):
    if not os.path.exists(file_path):
        print(f"错误: 文件不存在 {file_path}")
        return 2
    router = Router(doc_pool())
    start = time.monotonic()
    result, attempts, degraded = router.fallback("document_parsing", {"file_path": file_path})
    latency = int((time.monotonic() - start) * 1000)
    env = envelope("document_parsing", result, attempts, degraded, False, latency)
    stats.record(task_type="document_parsing", tool_used=env["tool_used"], latency_ms=latency,
                 cached=False, degraded=degraded, attempts=attempts,
                 error_kind=result.error_kind if not result.ok else None, error=result.error if not result.ok else None)
    return emit(env, json_out)


def cmd_status(json_out: bool):
    lines = []
    for p in all_providers():
        ok = p.available()
        state = "可用" if ok else "不可用"
        lines.append(f"  {p.name:14s} 优先级{p.priority:3d}  {state}")
    if json_out:
        import json
        print(json.dumps([{"name": p.name, "priority": p.priority, "available": p.available()} for p in all_providers()], ensure_ascii=False, indent=2))
    else:
        print("## 通道状态")
        print("\n".join(lines))
        print("\n提示: 配置 GLM_API_KEY 后 `glm` 通道可用；百度 OCR 需 BAIDU_API_KEY + BAIDU_SECRET_KEY。")
    return 0


def cmd_stats(json_out: bool):
    s = stats.summary()
    if json_out:
        import json
        print(json.dumps(s, ensure_ascii=False, indent=2))
        return 0
    print("## 统计")
    print(f"总调用 {s['total']} | 缓存命中 {s['cache_hits']} ({s['cache_rate']*100:.1f}%) | 平均延迟 {s['avg_latency_ms']:.0f}ms")
    print(f"降级触发 {s['degraded']} 次 ({s['degraded_rate']*100:.1f}%)")
    if s["channels"]:
        print("\n各通道:")
        for tool, c in sorted(s["channels"].items(), key=lambda kv: -kv[1]["calls"]):
            print(f"  {tool:20s} 调用 {c['calls']:4d} 失败 {c['failures']}")
    if s["errors"]:
        print("\n错误分布:")
        for k, v in sorted(s["errors"].items(), key=lambda kv: -kv[1]):
            print(f"  {k}: {v}")
    if s["total"] == 0:
        print("\n(还没有调用记录，先跑一次 vision 试试)")
    return 0


# ---------- self-test ----------
def _make_test_png(path: str, w: int = 200, h: int = 100, rgb=(220, 30, 30)) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def _make_test_pdf(path: str) -> None:
    stream = b"BT /F1 24 Tf 72 700 Td (free-eyes vision test 12345) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode()
        out += obj + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += b"trailer\n<< /Size " + str(len(objects) + 1).encode() + b" /Root 1 0 R >>\nstartxref\n" + str(xref_pos).encode() + b"\n%%EOF"
    with open(path, "wb") as f:
        f.write(bytes(out))


def cmd_self_test(json_out: bool):
    import tempfile

    report = []
    tmp = tempfile.mkdtemp(prefix="dfeyes-selftest-")
    ok_all = True

    # 1. GLM 识图
    key_ok = bool(os.environ.get("GLM_API_KEY"))
    if key_ok:
        png = os.path.join(tmp, "test.png")
        _make_test_png(png)
        p = ZhipuProvider("glm")
        r = p.call(image_path=png, prompt="这张图片是什么颜色？用中文回答。")
        if r.ok:
            report.append(f"  glm (glm-4v-flash): OK ({r.latency_ms}ms) -> {r.text.strip()[:40]}")
        else:
            ok_all = False
            report.append(f"  glm (glm-4v-flash): FAIL ({r.error_kind}) {r.error}")
    else:
        ok_all = False
        report.append("  glm (glm-4v-flash): 未配置 GLM_API_KEY")

    # 2. MinerU 文档解析
    from .providers.mineru import find_mineru_cli
    cli = find_mineru_cli()
    if cli:
        pdf = os.path.join(tmp, "test.pdf")
        _make_test_pdf(pdf)
        p = MineruProvider("flash")
        r = p.call(file_path=pdf)
        if r.ok:
            report.append(f"  mineru (flash): OK ({r.latency_ms}ms) -> {r.text.strip()[:40]}")
        else:
            ok_all = False
            report.append(f"  mineru (flash): FAIL ({r.error_kind}) {r.error}")
    else:
        ok_all = False
        report.append("  mineru: 未安装 mineru-open-api (npm install -g mineru-open-api)")

    # 3. OCR 通道
    baidu_ok = bool(os.environ.get("BAIDU_API_KEY") and os.environ.get("BAIDU_SECRET_KEY"))
    report.append(f"  baidu-ocr: {'OK (key 已配置)' if baidu_ok else '未配置（可用 Windows OCR 兜底）'}")
    wo = WindowsOcrProvider()
    report.append(f"  windows-ocr: {'可用（离线）' if wo.available() else '不可用（非 Windows）'}")

    # 4. 本地 Ollama
    from .providers.local import port_open
    report.append(f"  local (ollama 11434): {'运行中' if port_open() else '未运行（可选）'}")

    if json_out:
        import json
        print(json.dumps({"self_test_ok": ok_all, "checks": report}, ensure_ascii=False, indent=2))
    else:
        print("## self-test")
        print("\n".join(report))
        print(f"\n结果: {'[OK] 全部通过' if ok_all else '[FAIL] 有失败项（按 SKILL.md 部署协议修复后重跑）'}")
    return 0 if ok_all else 1


# ---------- 入口 ----------
def _force_utf8() -> None:
    """Windows 控制台默认 GBK，UTF-8 内容会乱码/崩溃；统一改为 UTF-8 输出。"""
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _merge_user_env() -> None:
    """Windows 上把注册表里的用户环境变量（HKCU\\Environment）合并进当前进程，
    使此前用 setup/注册表配置的 key 无需重新 export 即可生效。"""
    if sys.platform != "win32":
        return
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            i = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(k, i)
                except OSError:
                    break
                i += 1
                if name.upper() not in os.environ:
                    os.environ[name] = value
    except Exception:
        pass


def main(argv=None) -> int:
    _force_utf8()
    _merge_user_env()
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__)
        return 0

    # 子命令分流（支持 `vision ocr` 与 `vision --ocr` 两种写法）
    if argv[0] in SUBCOMMANDS or argv[0].lstrip("-") in SUBCOMMANDS:
        cmd, rest = argv[0].lstrip("-"), argv[1:]
        parser = argparse.ArgumentParser(prog=f"vision {cmd}")
        parser.add_argument("--json", action="store_true")
        if cmd == "ocr":
            parser.add_argument("image")
            parser.add_argument("--no-cache", action="store_true")
            args = parser.parse_args(rest)
            return cmd_ocr(args.image, args.json, args.no_cache)
        if cmd == "doc":
            parser.add_argument("file")
            args = parser.parse_args(rest)
            return cmd_doc(args.file, args.json)
        if cmd == "status":
            args = parser.parse_args(rest)
            return cmd_status(args.json)
        if cmd == "stats":
            args = parser.parse_args(rest)
            return cmd_stats(args.json)
        if cmd == "self-test":
            args = parser.parse_args(rest)
            return cmd_self_test(args.json)

    # 默认识图
    parser = argparse.ArgumentParser(prog="vision")
    parser.add_argument("image")
    parser.add_argument("prompt", nargs="?")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--no-cache", action="store_true")
    args = parser.parse_args(argv)
    return cmd_image(args.image, args.prompt, args.json, args.no_cache)


if __name__ == "__main__":
    sys.exit(main())
