"""Local text feature extraction used by scoring and diagnosis scripts."""

from __future__ import annotations

import re
from statistics import pstdev
from typing import Any


SENTENCE_RE = re.compile(r"[^。！？!?]+[。！？!?]?")
CHAPTER_RE = re.compile(r"^\s*(第[一二三四五六七八九十百千万0-9]+章|[0-9]{1,2}[、.．]|Chapter\s+\d+)\s*", re.I | re.M)
DIALOGUE_RE = re.compile(r"[“\"']([^”\"']{1,120})[”\"']")
TOKEN_RE = re.compile(r"[\u4e00-\u9fff]|[A-Za-z0-9_]+")

FACT_HINTS = ("证据", "截图", "录音", "监控", "合同", "转账", "报警", "立案", "判决", "病历", "报告", "名单", "聊天记录")
PLOT_HINTS = ("发现", "看见", "听见", "拿出", "递给", "报警", "冲进", "转身", "离开", "签字", "曝光", "承认", "揭穿", "反击")
TURN_HINTS = ("可", "但", "却", "只是", "没想到", "下一秒", "直到", "原来", "反而", "偏偏", "谁知")
HOOK_HINTS = ("手机", "电话", "门", "消息", "名字", "录音", "监控", "证据", "下一秒", "就在这时", "突然", "没想到")
SUMMARY_END_HINTS = ("结束了", "终于", "后来", "从此", "再也", "新生活", "尘埃落定")
NEG_EMOTION_HINTS = ("愤怒", "恶心", "委屈", "崩溃", "绝望", "害怕", "发抖", "冷", "疼", "慌", "羞辱")
POS_EMOTION_HINTS = ("痛快", "扬眉吐气", "松了口气", "笑了", "赢", "自由", "干净", "安心", "爽")
MONOLOGUE_HINTS = ("我想", "我知道", "我明白", "我以为", "我突然", "心里", "脑子", "原来", "终于懂")
FIRST_PERSON_HINTS = ("我", "我的", "我们")


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def split_paragraphs(text: str) -> list[str]:
    return [item.strip() for item in re.split(r"\n{1,}", str(text or "")) if item.strip()]


def split_sentences(text: str) -> list[str]:
    result = []
    for item in SENTENCE_RE.findall(str(text or "")):
        s = item.strip()
        if s:
            result.append(s)
    return result


def estimate_chapter_count(text: str) -> int:
    hits = CHAPTER_RE.findall(str(text or ""))
    return len(hits) if hits else 1


def dialogue_char_ratio(text: str) -> float:
    clean_len = max(len(normalize_text(text)), 1)
    dialogue_chars = sum(len(match.group(0)) for match in DIALOGUE_RE.finditer(str(text or "")))
    return dialogue_chars / clean_len


def keyword_density(text: str, hints: tuple[str, ...]) -> float:
    clean_len = max(len(normalize_text(text)), 1)
    count = sum(str(text or "").count(word) for word in hints)
    return count * 1000.0 / clean_len


def _question_ratio(sentences: list[str]) -> float:
    if not sentences:
        return 0.0
    return sum(1 for s in sentences if s.endswith(("?", "？"))) / len(sentences)


def _exclaim_ratio(sentences: list[str]) -> float:
    if not sentences:
        return 0.0
    return sum(1 for s in sentences if s.endswith(("!", "！"))) / len(sentences)


def _top_repeat_ratio(text: str) -> float:
    tokens = TOKEN_RE.findall(str(text or ""))
    if not tokens:
        return 0.0
    counts: dict[str, int] = {}
    for token in tokens:
        counts[token] = counts.get(token, 0) + 1
    top_count = sum(value for _, value in sorted(counts.items(), key=lambda item: item[1], reverse=True)[:10])
    return top_count / len(tokens)


def _redup_density(text: str) -> float:
    clean = normalize_text(text)
    if not clean:
        return 0.0
    aa = len(re.findall(r"([\u4e00-\u9fff])\1", clean))
    abb = len(re.findall(r"([\u4e00-\u9fff])([\u4e00-\u9fff])\2", clean))
    return (aa + abb) * 1000.0 / len(clean)


def _first_person_density(text: str) -> float:
    no_dialogue = DIALOGUE_RE.sub("", str(text or ""))
    clean_len = max(len(normalize_text(no_dialogue)), 1)
    return sum(no_dialogue.count(word) for word in FIRST_PERSON_HINTS) * 1000.0 / clean_len


def _ending_hook_strength(text: str) -> float:
    paragraphs = split_paragraphs(text)
    tail = "\n".join(paragraphs[-3:])[-500:] if paragraphs else str(text or "")[-500:]
    hook_score = sum(tail.count(word) for word in HOOK_HINTS)
    summary_penalty = sum(tail.count(word) for word in SUMMARY_END_HINTS)
    return max(0.0, float(hook_score - summary_penalty))


def _narrative_turn_density(text: str) -> float:
    chapters = max(estimate_chapter_count(text), 1)
    count = sum(1 for word in TURN_HINTS if word in str(text or ""))
    return count / chapters


def _paragraph_sentence_std(paragraphs: list[str]) -> float:
    counts = [len(split_sentences(item)) for item in paragraphs if item.strip()]
    return float(pstdev(counts)) if len(counts) >= 2 else 0.0


def extract_features(text: str, characters: list[str] | None = None) -> dict[str, Any]:
    paragraphs = split_paragraphs(text)
    sentences = split_sentences(text)
    clean_len = max(len(normalize_text(text)), 1)
    sentence_lens = [len(normalize_text(item)) for item in sentences if normalize_text(item)]
    paragraph_lens = [len(normalize_text(item)) for item in paragraphs if normalize_text(item)]

    avg_sentence_len = sum(sentence_lens) / max(len(sentence_lens), 1)
    paragraph_len_std = float(pstdev(paragraph_lens)) if len(paragraph_lens) >= 2 else 0.0
    monologue_count = sum(1 for sentence in sentences if any(word in sentence for word in MONOLOGUE_HINTS))

    return {
        "P01_sentence_avg_len": avg_sentence_len,
        "P02_paragraph_len_std": paragraph_len_std,
        "P03_para_sentence_std": _paragraph_sentence_std(paragraphs),
        "P04_monologue_ratio": monologue_count / max(len(sentences), 1),
        "P05_redup_density": _redup_density(text),
        "P06_pos_emotion_density": keyword_density(text, POS_EMOTION_HINTS),
        "P07_neg_emotion_density": keyword_density(text, NEG_EMOTION_HINTS),
        "P08_top10_repeat_ratio": _top_repeat_ratio(text),
        "P09_first_person_density": _first_person_density(text),
        "P11_exclaim_ratio": _exclaim_ratio(sentences),
        "P12_question_ratio": _question_ratio(sentences),
        "I1_fact_anchor_density": keyword_density(text, FACT_HINTS),
        "I3_narrative_turn_density": _narrative_turn_density(text),
        "I4_plot_progress_density": keyword_density(text, PLOT_HINTS),
        "S02_ending_hook_strength": _ending_hook_strength(text),
        "chapter_count": estimate_chapter_count(text),
        "char_count": clean_len,
        "paragraph_count": len(paragraphs),
        "sentence_count": len(sentences),
        "dialogue_char_ratio": dialogue_char_ratio(text),
    }
