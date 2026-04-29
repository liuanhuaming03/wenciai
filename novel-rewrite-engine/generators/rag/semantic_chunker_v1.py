from __future__ import annotations

import math
import re


_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")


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


def _anchor_sentence_indexes(sentences: list[str], anchor_texts: list[str], threshold: float = 0.08) -> set[int]:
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
    break_percentile: float = 0.78,
    min_len_ratio: float = 0.55,
    overlap_sentences: int = 0,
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
            overlap_tail = []
            if overlap_sentences > 0 and cur_sents:
                overlap_tail = cur_sents[-min(overlap_sentences, len(cur_sents)):]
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
