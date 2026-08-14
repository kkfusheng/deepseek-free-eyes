"""Windows 离线 OCR 通道：subprocess 调内嵌 PowerShell（WinRT OcrEngine，不出网）。

保持"零第三方 Python 依赖"：WinRT 在纯 Python 标准库中不可用，因此内嵌
一份 PowerShell 脚本（含中文空格/全角后处理，实测修复过）。非 Windows 返回不可用。
"""

import os
import platform
import subprocess
import tempfile
import time

from .base import Provider, ProviderResult

_PS_SCRIPT = r"""
param([string]$ImagePath, [switch]$Json)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Foundation, ContentType = WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await([object]$WinRtTask, [Type]$ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImagePath)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage((New-Object Windows.Globalization.Language('zh-Hans')))
if (-not $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if (-not $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage((New-Object Windows.Globalization.Language('en-US'))) }
if (-not $engine) { Write-Error 'No OCR language engine available'; exit 1 }
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
if (-not $result) { exit 0 }
$lines = @(); foreach ($line in $result.Lines) { $lines += $line.Text }
$text = $lines -join "`n"
function Test-CjkChar([char]$c) { $code = [int]$c; return ($code -ge 0x4E00 -and $code -le 0x9FFF) -or ($code -ge 0x3000 -and $code -le 0x303F) -or ($code -ge 0xFF00 -and $code -le 0xFFEF) }
function Convert-FullWidthToHalfWidth([string]$s) {
    $sb2 = New-Object System.Text.StringBuilder
    foreach ($ch in $s.ToCharArray()) {
        $code = [int]$ch
        if ($code -eq 0x3000) { $null = $sb2.Append(' '); continue }
        if ($code -ge 0xFF01 -and $code -le 0xFF5E) { $null = $sb2.Append([char]($code - 0xFEE0)); continue }
        $null = $sb2.Append($ch)
    }
    return $sb2.ToString()
}
$chars = $text.ToCharArray(); $sb = New-Object System.Text.StringBuilder
for ($i = 0; $i -lt $chars.Length; $i++) {
    if ($chars[$i] -eq ' ' -and $i -gt 0 -and $i -lt $chars.Length - 1) {
        $prev = $chars[$i-1]; $next = $chars[$i+1]
        $prevCjk = Test-CjkChar $prev; $nextCjk = Test-CjkChar $next
        $prevAsciiLetter = ($prev -match '[a-zA-Z]')
        if (($prevCjk -or $nextCjk) -and -not $prevAsciiLetter) { continue }
    }
    $null = $sb.Append($chars[$i])
}
$text = Convert-FullWidthToHalfWidth $sb.ToString()
if ($Json) {
    $envelope = [ordered]@{ task_type='ocr'; tool_used='windows-ocr'; confidence='medium'; result=$text; metadata=@{ lines=$lines.Count; offline=$true } }
    Write-Output ($envelope | ConvertTo-Json -Depth 5)
} else {
    Write-Output $text
}
"""


class WindowsOcrProvider(Provider):
    name = "windows-ocr"
    priority = 60
    model = "winrt"
    task_types = ("ocr",)

    def available(self) -> bool:
        return platform.system() == "Windows"

    def call(self, image_path: str, timeout: int = 60, **kwargs) -> ProviderResult:
        attempts = ["windows-ocr"]
        if not self.available():
            return ProviderResult(False, error="windows-ocr only available on Windows", error_kind="rejected", attempts=attempts)
        # WinRT StorageFile.GetFileFromPathAsync 只接受反斜杠绝对路径；
        # 正斜杠路径（如 Git Bash / Claude Code 传入 C:/...）会直接抛异常。
        image_path = os.path.normpath(image_path)
        start = time.monotonic()
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".ps1", delete=False, encoding="utf-8") as f:
                f.write(_PS_SCRIPT)
                ps_path = f.name
            try:
                proc = subprocess.run(
                    ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps_path,
                     "-ImagePath", image_path, "-Json"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                )
            finally:
                os.remove(ps_path)
            latency = int((time.monotonic() - start) * 1000)
            if proc.returncode != 0:
                return ProviderResult(False, error=f"windows-ocr failed: {proc.stderr[-300:]}", error_kind="rejected", latency_ms=latency, attempts=attempts)
            import json as _json
            try:
                parsed = _json.loads(proc.stdout)
                text = parsed.get("result", "").strip()
            except Exception:
                text = proc.stdout.strip()  # 非 JSON 时退化为原始输出
            if not text:
                return ProviderResult(False, error="no text found", error_kind="empty", latency_ms=latency, attempts=attempts)
            return ProviderResult(True, text=text, latency_ms=latency, attempts=attempts)
        except Exception as e:
            return ProviderResult(False, error=f"windows-ocr failed: {e}", error_kind="network", latency_ms=int((time.monotonic() - start) * 1000), attempts=attempts)
