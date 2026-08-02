"""文本规范化：prompt 规范化和 OCR 后处理（全角转半角 / CJK 空格清理）。

Windows WinRT OCR 会在 CJK 字符与全角标点之间插入空格（如 "99 ． 2 ％"），
且同一问题的 prompt 不同写法会降低缓存命中率。这里统一处理。
"""

import re

# CJK 汉字、CJK 标点、全角形式
_CJK_RE = re.compile(
    "[\u4E00-\u9FFF\u3000-\u303F\uFF00-\uFFEF]"
)
_ASCII_LETTER_RE = re.compile(r"[a-zA-Z]")
_MULTI_SPACE_RE = re.compile(r"[ \t\r\n]+")


def normalize_prompt(prompt: str) -> str:
    """规范化 prompt：trim、压缩空白、全角转半角。用于缓存 key 与请求体。"""
    if prompt is None:
        return ""
    return fullwidth_to_halfwidth(_MULTI_SPACE_RE.sub(" ", prompt.strip()))


def fullwidth_to_halfwidth(text: str) -> str:
    """全角字符转半角：FF01-FF5E 映射到 ASCII 21-7E，U+3000 全角空格转普通空格。"""
    out = []
    for ch in text:
        code = ord(ch)
        if code == 0x3000:
            out.append(" ")
        elif 0xFF01 <= code <= 0xFF5E:
            out.append(chr(code - 0xFEE0))
        else:
            out.append(ch)
    return "".join(out)


def is_cjk(ch: str) -> bool:
    return bool(_CJK_RE.fullmatch(ch))


def is_ascii_letter(ch: str) -> bool:
    return bool(_ASCII_LETTER_RE.fullmatch(ch))


def normalize_ocr_text(text: str) -> str:
    """OCR 后处理：删除与 CJK/全角标点相邻（且非 ASCII 字母边界）的空格，再全角转半角。

    实测案例：'缓 存 命 中 率 99 ． 2 ％' -> '缓存命中率99.2%'；
    'Hello World 12345' 的英文单词边界保持不变。
    """
    chars = list(text)
    out = []
    for i, ch in enumerate(chars):
        if ch == " " and 0 < i < len(chars) - 1:
            prev, nxt = chars[i - 1], chars[i + 1]
            if (is_cjk(prev) or is_cjk(nxt)) and not is_ascii_letter(prev):
                continue  # 丢弃该空格
        out.append(ch)
    return fullwidth_to_halfwidth("".join(out))
