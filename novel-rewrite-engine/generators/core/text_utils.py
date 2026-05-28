from __future__ import annotations


def count_chars(text: str) -> int:
    return sum(1 for char in str(text or "") if not char.isspace())


def hard_trim(text: str, max_chars: int) -> str:
    if count_chars(text) <= max_chars:
        return text
    non_space_indices = [idx for idx, char in enumerate(text) if not char.isspace()]
    if len(non_space_indices) < max_chars:
        return text
    cut = non_space_indices[max_chars - 1]
    sentence_end = "。！？…"
    closing = "”’」』】）》〕）)]\"'"
    best = -1
    for idx in range(cut, max(cut - 400, -1), -1):
        if idx < len(text) and text[idx] in sentence_end:
            best = idx + 1
            while best < len(text) and text[best] in closing:
                best += 1
            break
    if best < 0:
        for idx in range(cut, -1, -1):
            if text[idx] in sentence_end:
                best = idx + 1
                while best < len(text) and text[best] in closing:
                    best += 1
                break
    if best > 0:
        return text[:best].rstrip()
    return text[:cut].rstrip("，,、：:；;") + "。"
