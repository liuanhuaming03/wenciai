from __future__ import annotations

import json
from typing import Any


def fix_unescaped_quotes(text: str) -> str:
    """Replace bare double quotes inside JSON string values with Chinese quotes."""
    try:
        json.loads(text)
        return text
    except json.JSONDecodeError:
        pass

    result: list[str] = []
    i = 0
    n = len(text)
    in_str = False
    while i < n:
        ch = text[i]
        if not in_str:
            result.append(ch)
            if ch == '"':
                in_str = True
            i += 1
            continue

        if ch == "\\" and i + 1 < n:
            result.append(ch)
            result.append(text[i + 1])
            i += 2
        elif ch == '"':
            j = i + 1
            while j < n and text[j] in " \t\r\n":
                j += 1
            nxt = text[j] if j < n else ""
            if nxt in ",:}]" or j >= n:
                in_str = False
                result.append(ch)
            else:
                result.append("“")
            i += 1
        else:
            result.append(ch)
            i += 1
    return "".join(result)


def copy_jsonable(value: Any) -> Any:
    """Deep-copy a value through JSON serialization to strip non-serializable types."""
    return json.loads(json.dumps(value, ensure_ascii=False))


def parse_json_block(raw: str, default: Any) -> Any:
    text = str(raw or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    for old, new in {"，": ",", "：": ":"}.items():
        text = text.replace(old, new)
    brackets = ("[", "]") if isinstance(default, list) else ("{", "}")
    start, end = text.find(brackets[0]), text.rfind(brackets[1])
    if start != -1 and end != -1:
        text = text[start : end + 1]
    try:
        return json.loads(text)
    except Exception:
        pass
    try:
        return json.loads(fix_unescaped_quotes(text))
    except Exception:
        return default

