from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path


_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.append(str(_PROJECT_ROOT))

from generators.core.config_paths import resolve_config_path

_CONFIG_PATH = resolve_config_path("semantic_chunker")


def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


_SEMANTIC_CHUNKER_CFG = _load_json(_CONFIG_PATH)
_THRESHOLDS_CFG = _SEMANTIC_CHUNKER_CFG.get("thresholds", {}) if isinstance(_SEMANTIC_CHUNKER_CFG, dict) else {}
_ANCHOR_OVERLAP_THRESHOLD = float(_THRESHOLDS_CFG.get("anchor_overlap_threshold", 0.08) or 0.08)
_DEFAULT_BREAK_PERCENTILE = float(_THRESHOLDS_CFG.get("default_break_percentile", 0.78) or 0.78)
_DEFAULT_MIN_LEN_RATIO = float(_THRESHOLDS_CFG.get("default_min_len_ratio", 0.55) or 0.55)
_DEFAULT_OVERLAP_SENTENCES = int(_THRESHOLDS_CFG.get("default_overlap_sentences", 0) or 0)
_SENTENCE_END_CORE = set("。！？；…!?")
_TRAILING_CLOSERS = set('”’」』】）》〕）)]')
_QUOTE_PAIRS = {
    "“": "”",
    "‘": "’",
    "「": "」",
    "『": "』",
    "《": "》",
}
_QUOTE_CLOSE_TO_OPEN = {close: open_ for open_, close in _QUOTE_PAIRS.items()}


def _cosine(left: list[float], right: list[float]) -> float:
    if not left or not right:
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    norm_left = math.sqrt(sum(a * a for a in left))
    norm_right = math.sqrt(sum(b * b for b in right))
    if norm_left <= 1e-9 or norm_right <= 1e-9:
        return 0.0
    return dot / (norm_left * norm_right)


def _percentile(values: list[float], ratio: float) -> float:
    if not values:
        return 1.0
    ordered = sorted(values)
    idx = int(max(0, min(len(ordered) - 1, round((len(ordered) - 1) * ratio))))
    return ordered[idx]


def _ngrams(text: str) -> set[str]:
    compact = "".join(_TOKEN_RE.findall(str(text or "").lower()))
    grams: set[str] = set()
    for n in (2, 3):
        if len(compact) < n:
            continue
        for idx in range(len(compact) - n + 1):
            grams.add(compact[idx: idx + n])
    return grams


def _overlap_score(left: str, right: str) -> float:
    lg = _ngrams(left)
    rg = _ngrams(right)
    if not lg or not rg:
        return 0.0
    inter = len(lg & rg)
    return inter / max(min(len(lg), len(rg)), 1)


def _unclosed_quotes(text: str) -> list[str]:
    stack: list[str] = []
    for ch in str(text or ""):
        if ch in _QUOTE_PAIRS:
            stack.append(ch)
            continue
        if ch in _QUOTE_CLOSE_TO_OPEN:
            if stack and stack[-1] == _QUOTE_CLOSE_TO_OPEN[ch]:
                stack.pop()
            continue
        if ch == '"':
            if stack and stack[-1] == '"':
                stack.pop()
            else:
                stack.append(ch)
    return stack


def _is_complete_overlap_sentence(sentence: str) -> bool:
    text = str(sentence or "").strip()
    if not text:
        return False
    if text[0] in _TRAILING_CLOSERS or text[0] in _SENTENCE_END_CORE:
        return False
    if _unclosed_quotes(text):
        return False
    if text[-1] in _SENTENCE_END_CORE:
        return True
    if text[-1] in _TRAILING_CLOSERS and any(ch in _SENTENCE_END_CORE for ch in text[-6:]):
        return True
    return False


def _pick_overlap_tail(sentences: list[str], max_count: int) -> list[str]:
    if max_count <= 0 or not sentences:
        return []
    picked: list[str] = []
    for sent in reversed(sentences):
        if not _is_complete_overlap_sentence(sent):
            continue
        picked.insert(0, sent)
        if len(picked) >= max_count:
            break
    return picked


def _anchor_sentence_indexes(sentences: list[str], anchor_texts: list[str], threshold: float = _ANCHOR_OVERLAP_THRESHOLD) -> set[int]:
    indexes: set[int] = set()
    clean_anchors = [text for text in (anchor_texts or []) if str(text or "").strip()]
    if not clean_anchors:
        return indexes
    for idx, sentence in enumerate(sentences):
        best = 0.0
        for anchor in clean_anchors:
            best = max(best, _overlap_score(sentence, anchor))
        if best >= threshold:
            indexes.add(idx)
    return indexes


def build_semantic_scene_entries(
    sentences: list[str],
    *,
    embedder,
    min_len: int,
    max_len: int,
    min_sentences: int,
    max_sentences: int,
    break_percentile: float = _DEFAULT_BREAK_PERCENTILE,
    min_len_ratio: float = _DEFAULT_MIN_LEN_RATIO,
    overlap_sentences: int = _DEFAULT_OVERLAP_SENTENCES,
    anchor_texts: list[str] | None = None,
):
    if not sentences:
        return []
    if len(sentences) <= max_sentences:
        text = "".join(sentences).strip()
        return [{
            "text": text,
            "sentence_start": 0,
            "sentence_end": len(sentences) - 1,
            "sentence_count": len(sentences),
        }] if text else []

    vectors = embedder(sentences)
    adjacent_deltas = []
    for idx in range(len(vectors) - 1):
        adjacent_deltas.append(max(0.0, 1.0 - _cosine(vectors[idx], vectors[idx + 1])))
    threshold = _percentile(adjacent_deltas, break_percentile)
    boundary_indexes = {
        idx + 1
        for idx, delta in enumerate(adjacent_deltas)
        if delta >= threshold
    }
    anchor_indexes = _anchor_sentence_indexes(sentences, anchor_texts or [])

    entries = []
    cur_sents = []
    start_idx = 0
    cur_len = 0

    def flush():
        nonlocal cur_sents, cur_len, start_idx
        if not cur_sents:
            return
        text = "".join(cur_sents).strip()
        if text:
            entries.append({
                "text": text,
                "sentence_start": start_idx,
                "sentence_end": start_idx + len(cur_sents) - 1,
                "sentence_count": len(cur_sents),
            })
        cur_sents = []
        cur_len = 0

    for idx, sent in enumerate(sentences):
        sent_len = len(sent)
        if not cur_sents:
            cur_sents = [sent]
            start_idx = idx
            cur_len = sent_len
            continue

        next_len = cur_len + sent_len
        next_count = len(cur_sents) + 1
        should_force_break = next_count > max_sentences or next_len > max_len
        should_semantic_break = (
            idx in boundary_indexes
            and len(cur_sents) >= min_sentences
            and cur_len >= int(min_len * min_len_ratio)
        )
        should_anchor_break = (
            idx in anchor_indexes
            and len(cur_sents) >= min_sentences
            and cur_len >= int(min_len * min_len_ratio)
        )

        if should_force_break or should_semantic_break or should_anchor_break:
            overlap_tail = _pick_overlap_tail(cur_sents, min(overlap_sentences, len(cur_sents)))
            flush()
            cur_sents = list(overlap_tail) + [sent]
            start_idx = max(0, idx - len(overlap_tail))
            cur_len = sum(len(item) for item in cur_sents)
            continue

        cur_sents.append(sent)
        cur_len = next_len

        if idx in anchor_indexes and len(cur_sents) >= min_sentences and cur_len >= min_len:
            flush()

    if cur_sents:
        if entries and len(cur_sents) < min_sentences:
            prev = entries[-1]
            merged = sentences[prev["sentence_start"]: prev["sentence_end"] + 1] + cur_sents
            prev["text"] = "".join(merged).strip()
            prev["sentence_end"] = start_idx + len(cur_sents) - 1
            prev["sentence_count"] = prev["sentence_end"] - prev["sentence_start"] + 1
        else:
            flush()

    return entries
