"""Source novel progress helpers for generation-time chapter grounding."""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any


CHAPTER_HEADER_RE = re.compile(
    r"^\s*(?:第\s*([零一二两三四五六七八九十百\d]{1,4})\s*[章节回]|0*(\d{1,4})\s*[\.．、]|0*(\d{1,4}))(?:\s*[:：\-—]\s*.*|\s+.*)?\s*$"
)
_CN_NUMS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}

DEFAULT_SOURCE_PROGRESS_RULES = {
    "scene_boundary": {
        "min_units": 4,
        "starts_with_hints": [],
        "early_contains_hints": [],
    },
    "scene_function_rules": [],
    "preserve_segment_rules": [],
    "scene_group_rules": [],
    "beat_split": {
        "target_units_per_beat": 5,
        "max_beats_per_scene": 3,
    },
    "default_dialogue_scene": {
        "key": "dialogue_scene",
        "function": "现场对峙",
        "title": "正面对峙",
    },
    "default_scene_function": "情节推进/状态变化",
}


def _cn_to_int(raw: str) -> int:
    text = str(raw or "").strip()
    if not text:
        return 0
    if text.isdigit():
        return int(text)
    if text == "十":
        return 10
    if "十" in text:
        left, _, right = text.partition("十")
        tens = _CN_NUMS.get(left, 1) if left else 1
        ones = _CN_NUMS.get(right, 0) if right else 0
        return tens * 10 + ones
    return _CN_NUMS.get(text, 0)


def _plain_rtf_to_text(raw: str) -> str:
    text = raw.replace("\\par", "\n").replace("\\line", "\n")
    text = re.sub(r"\\par[d]?\s*", "\n", text)
    text = re.sub(r"\\line\s*", "\n", text)
    text = re.sub(r"\\'[0-9a-fA-F]{2}", "", text)
    text = re.sub(r"\\u(-?\d+)\??", lambda m: chr(int(m.group(1)) % 65536), text)
    text = re.sub(r"\\[a-zA-Z]+\d* ?", "", text)
    text = re.sub(r"[{}]", "", text)
    return text


def read_source_text_file(path: str | Path) -> str:
    source_path = Path(path).expanduser()
    if not source_path.is_file():
        raise FileNotFoundError(f"原文文件不存在：{source_path}")
    suffix = source_path.suffix.lower()
    if suffix == ".rtf":
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                out = Path(tmpdir) / "source.txt"
                with out.open("wb") as fh:
                    subprocess.run(
                        ["textutil", "-convert", "txt", "-stdout", str(source_path)],
                        check=True,
                        stdout=fh,
                        stderr=subprocess.DEVNULL,
                    )
                text = out.read_text(encoding="utf-8", errors="ignore")
                if text.strip():
                    return normalize_source_text(text)
        except Exception:
            raw = source_path.read_text(encoding="utf-8", errors="ignore")
            return normalize_source_text(_plain_rtf_to_text(raw))
    return normalize_source_text(source_path.read_text(encoding="utf-8", errors="ignore"))


def normalize_source_text(text: str) -> str:
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    raw = re.sub(r"[ \t]+", " ", raw)
    raw = re.sub(r"\n{3,}", "\n\n", raw)
    return raw.strip()


def _as_list(value: object) -> list:
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if value in (None, "", {}):
        return []
    return [value]


def _as_str_list(value: object) -> list[str]:
    return [str(item).strip() for item in _as_list(value) if str(item or "").strip()]


def _source_progress_rules(config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = config if isinstance(config, dict) else {}
    merged = {
        key: (dict(value) if isinstance(value, dict) else list(value) if isinstance(value, list) else value)
        for key, value in DEFAULT_SOURCE_PROGRESS_RULES.items()
    }
    for key, value in cfg.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            base = dict(merged[key])
            base.update(value)
            merged[key] = base
        else:
            merged[key] = value
    return merged


def split_source_chapters(source_text: str) -> list[dict[str, Any]]:
    text = normalize_source_text(source_text)
    if not text:
        return []
    lines = text.splitlines()
    chapters: list[dict[str, Any]] = []
    current_no = 1
    current_title = "全文"
    current_lines: list[str] = []
    seen_header = False

    def flush() -> None:
        nonlocal current_lines
        content = "\n".join(current_lines).strip()
        if content:
            chapters.append({"chapter_no": current_no, "title": current_title, "content": content})
        current_lines = []

    for raw_line in lines:
        line = raw_line.strip()
        match = CHAPTER_HEADER_RE.match(line)
        if match:
            if seen_header:
                flush()
            else:
                # Text before the first explicit chapter heading is the novel intro/preface.
                # It should not be merged into chapter 1 scene progression.
                current_lines = []
            seen_header = True
            current_no = _cn_to_int(match.group(1) or match.group(2) or match.group(3) or "") or (len(chapters) + 1)
            current_title = line
            continue
        current_lines.append(raw_line)
    flush()
    if not seen_header:
        return [{"chapter_no": 1, "title": "全文", "content": text}]
    return chapters


def _split_sentences_keep_quotes(text: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    quote_depth = 0
    for ch in str(text or ""):
        buf.append(ch)
        if ch in {"“", "‘"}:
            quote_depth += 1
            continue
        if ch in {'"', "'"}:
            quote_depth = 0 if quote_depth > 0 else 1
            if quote_depth == 0 and len(buf) >= 2 and buf[-2] in "。！？!?；;":
                sentence = "".join(buf).strip()
                if sentence:
                    parts.append(sentence)
                buf = []
            continue
        if ch in {"”", "’"} and quote_depth > 0:
            quote_depth -= 1
            if len(buf) >= 2 and buf[-2] in "。！？!?；;":
                sentence = "".join(buf).strip()
                if sentence:
                    parts.append(sentence)
                buf = []
            continue
        if ch in "。！？!?；;" and quote_depth <= 0:
            sentence = "".join(buf).strip()
            if sentence:
                parts.append(sentence)
            buf = []
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _split_units(text: str) -> list[str]:
    units: list[str] = []
    source = re.sub(r"\s*//+\s*", "\n", str(text or ""))
    for para in re.split(r"\n+", source):
        para = para.strip()
        if not para:
            continue
        parts = [item.strip() for item in _split_sentences_keep_quotes(para) if item.strip()]
        if len(parts) <= 1 and len(para) > 180:
            parts = [seg.strip() for seg in re.split(r"(?<=[，,])", para) if seg.strip()]
        units.extend(parts or [para])
    return units


def _clip(text: str, limit: int) -> str:
    raw = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(raw) <= limit:
        return raw
    cut = raw[:limit]
    for mark in ("。", "！", "？", "；", "，", ","):
        idx = cut.rfind(mark)
        if idx >= max(24, int(limit * 0.55)):
            return cut[: idx + 1].strip()
    return cut.rstrip()


def _pick_representative_units(units: list[str], limit: int = 6) -> list[str]:
    clean = [_clip(item, 90) for item in units if str(item or "").strip()]
    clean = [item for item in clean if item]
    if not clean:
        return []
    indexes = [0, len(clean) // 3, len(clean) // 2, int(len(clean) * 0.75), len(clean) - 1]
    picked: list[str] = []
    for idx in indexes:
        if 0 <= idx < len(clean) and clean[idx] not in picked:
            picked.append(clean[idx])
        if len(picked) >= limit:
            break
    return picked


def _pick_dialogue(units: list[str], limit: int = 3) -> list[str]:
    picked = []
    for item in units:
        if "“" in item or '"' in item or "：" in item:
            text = _clip(item, 100)
            if text and text not in picked:
                picked.append(text)
        if len(picked) >= limit:
            break
    return picked


def _unique(items: list[str], limit: int) -> list[str]:
    result: list[str] = []
    for item in items:
        text = _clip(item, 120)
        if text and text not in result:
            result.append(text)
        if len(result) >= limit:
            break
    return result


def _scene_function(text: str, rules: dict[str, Any] | None = None) -> str:
    cfg = _source_progress_rules(rules)
    best_label = ""
    best_score = 0
    for item in _as_list(cfg.get("scene_function_rules")):
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip()
        hints = _as_str_list(item.get("hints"))
        if not label or not hints:
            continue
        score = sum(1 for hint in hints if hint in text)
        if score > best_score:
            best_label = label
            best_score = score
    if best_label:
        return best_label
    if "“" in text or "”" in text:
        default_dialogue = cfg.get("default_dialogue_scene") if isinstance(cfg.get("default_dialogue_scene"), dict) else {}
        return str(default_dialogue.get("function") or "现场对峙")
    return str(cfg.get("default_scene_function") or "情节推进/状态变化")


def _is_scene_boundary(text: str, current_size: int, rules: dict[str, Any] | None = None) -> bool:
    cfg = _source_progress_rules(rules)
    boundary_cfg = cfg.get("scene_boundary") if isinstance(cfg.get("scene_boundary"), dict) else {}
    clean = str(text or "").strip()
    min_units = int(boundary_cfg.get("min_units") or 4)
    if current_size < min_units:
        return False
    if any(clean.startswith(hint) for hint in _as_str_list(boundary_cfg.get("starts_with_hints"))):
        return True
    if any(hint in clean[:28] for hint in _as_str_list(boundary_cfg.get("early_contains_hints"))):
        return True
    return False


def _merge_short_segments(segments: list[list[str]], min_size: int = 3) -> list[list[str]]:
    merged: list[list[str]] = []
    for segment in segments:
        if merged and len(segment) < min_size:
            merged[-1].extend(segment)
        else:
            merged.append(segment)
    return merged


def _split_evenly(items: list[str], parts: int) -> list[list[str]]:
    if not items:
        return []
    count = max(1, min(parts, len(items)))
    segments: list[list[str]] = []
    for idx in range(count):
        start = int(round(len(items) * idx / count))
        end = int(round(len(items) * (idx + 1) / count))
        end = max(start + 1, min(len(items), end))
        segments.append(items[start:end])
    return segments


def _limit_segments(segments: list[list[str]], limit: int, rules: dict[str, Any] | None = None) -> list[list[str]]:
    limited = [list(segment) for segment in segments if segment]
    while len(limited) > limit:
        merged = False
        labels = [_scene_function("".join(segment), rules) for segment in limited]
        for idx in range(len(limited) - 1):
            if labels[idx] == labels[idx + 1]:
                limited[idx].extend(limited.pop(idx + 1))
                merged = True
                break
        if merged:
            continue
        smallest_idx = min(range(len(limited) - 1), key=lambda i: len(limited[i]) + len(limited[i + 1]))
        limited[smallest_idx].extend(limited.pop(smallest_idx + 1))
    return limited


def _preserve_priority_segments(segments: list[list[str]], limit: int, rules: dict[str, Any] | None = None) -> list[list[str]]:
    preserve_rules = [
        item for item in _as_list(_source_progress_rules(rules).get("preserve_segment_rules"))
        if isinstance(item, dict) and _as_str_list(item.get("hints"))
    ]
    adjusted = [list(segment) for segment in segments if segment]
    if not preserve_rules:
        return adjusted
    for idx, segment in enumerate(list(adjusted)):
        split_at = -1
        for unit_idx, text in enumerate(segment):
            if any(hint in text for rule in preserve_rules for hint in _as_str_list(rule.get("hints"))):
                split_at = unit_idx
                break
        if split_at <= 0:
            continue
        prefix = segment[:split_at]
        rescue = segment[split_at:]
        if len(adjusted) < limit:
            adjusted[idx:idx + 1] = [prefix, rescue]
        elif idx > 0:
            adjusted[idx - 1].extend(prefix)
            adjusted[idx] = rescue
        else:
            adjusted[idx] = rescue
        break
    return adjusted


def _segment_payload(segment: list[str], index: int, rules: dict[str, Any] | None = None) -> dict[str, Any]:
    segment_text = "".join(segment)
    dialogue = [item for item in segment if "“" in item or "”" in item or '"' in item]
    action = [
        item for item in segment
        if any(word in item for word in ("走", "拉", "按", "甩", "拎", "拖", "拨", "挂", "拿", "坐", "起身", "冲", "抱住"))
    ]
    result_candidates = [
        item for item in reversed(segment)
        if any(word in item for word in ("离开", "消失", "接通", "答应", "消息", "知道", "停", "完", "结果", "所以", "现在"))
    ]
    if not result_candidates and segment:
        result_candidates = [segment[-1]]
    return {
        "index": index,
        "beat": _clip(segment_text, 220),
        "beat_function": _scene_function(segment_text, rules),
        "anchors": _pick_representative_units(segment, limit=3),
        "dialogue_excerpts": _unique(dialogue, 2),
        "action_excerpts": _unique(action, 2),
        "result_excerpts": _unique(result_candidates, 1),
        "_units": segment,
    }


def _matched_scene_group(segment: list[str], rules: dict[str, Any] | None = None) -> dict[str, str]:
    text = "".join(segment)
    cfg = _source_progress_rules(rules)
    for rule in _as_list(cfg.get("scene_group_rules")):
        if not isinstance(rule, dict):
            continue
        hints = _as_str_list(rule.get("hints"))
        if hints and any(hint in text for hint in hints):
            key = str(rule.get("key") or rule.get("function") or "").strip()
            function = str(rule.get("function") or key).strip()
            title = str(rule.get("title") or function or key).strip()
            return {"key": key, "function": function, "title": title}
    if "“" in text or "”" in text:
        default_dialogue = cfg.get("default_dialogue_scene") if isinstance(cfg.get("default_dialogue_scene"), dict) else {}
        key = str(default_dialogue.get("key") or "dialogue_scene")
        function = str(default_dialogue.get("function") or "现场对峙")
        title = str(default_dialogue.get("title") or function)
        return {"key": key, "function": function, "title": title}
    function = _scene_function(text, cfg)
    return {"key": function, "function": function, "title": function}


def _group_segments_into_scenes(segments: list[list[str]], *, limit: int, rules: dict[str, Any] | None = None) -> list[list[list[str]]]:
    if not segments:
        return []
    grouped: list[list[list[str]]] = []
    current: list[list[str]] = []
    current_key = ""
    for segment in segments:
        key = _matched_scene_group(segment, rules).get("key", "")
        if current and key != current_key:
            grouped.append(current)
            current = []
        current.append(segment)
        current_key = key
    if current:
        grouped.append(current)

    while len(grouped) > limit:
        best_idx = min(
            range(len(grouped) - 1),
            key=lambda idx: sum(len(seg) for seg in grouped[idx]) + sum(len(seg) for seg in grouped[idx + 1]),
        )
        grouped[best_idx].extend(grouped.pop(best_idx + 1))
    return grouped


def _split_scene_group_into_beat_segments(group: list[list[str]], rules: dict[str, Any] | None = None) -> list[list[str]]:
    if len(group) != 1:
        return group
    segment = group[0]
    cfg = _source_progress_rules(rules)
    split_cfg = cfg.get("beat_split") if isinstance(cfg.get("beat_split"), dict) else {}
    try:
        target_units = max(3, int(split_cfg.get("target_units_per_beat") or 5))
    except Exception:
        target_units = 5
    try:
        max_beats = max(1, int(split_cfg.get("max_beats_per_scene") or 3))
    except Exception:
        max_beats = 3
    if len(segment) < target_units * 2:
        return group
    beat_count = min(max_beats, max(2, round(len(segment) / target_units)))
    return _split_evenly(segment, beat_count)


def _build_source_scene_blocks(window: list[dict[str, Any]], *, limit: int = 6, rules: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    cfg = _source_progress_rules(rules)
    texts = [str(item.get("text", "") or "").strip() for item in window if str(item.get("text", "") or "").strip()]
    if not texts:
        return []

    raw_segments: list[list[str]] = []
    current: list[str] = []
    for text in texts:
        if current and _is_scene_boundary(text, len(current), cfg):
            raw_segments.append(current)
            current = []
        current.append(text)
    if current:
        raw_segments.append(current)

    segments = _limit_segments(_merge_short_segments(raw_segments), limit, cfg)
    segments = _preserve_priority_segments(segments, limit, cfg)
    if len(segments) < 3 and len(texts) >= 9:
        segments = _split_evenly(texts, min(5, max(3, len(texts) // 8)))

    scene_groups = _group_segments_into_scenes(segments, limit=max(2, min(4, limit)), rules=cfg)
    blocks: list[dict[str, Any]] = []
    beat_index = 1
    for idx, group in enumerate(scene_groups, 1):
        scene_units = [unit for segment in group for unit in segment]
        scene_text = "".join(scene_units)
        scene_group = _matched_scene_group(scene_units, cfg)
        beat_segments = _split_scene_group_into_beat_segments(group, cfg)
        beats: list[dict[str, Any]] = []
        for segment in beat_segments:
            beat = _segment_payload(segment, beat_index, cfg)
            beat.pop("_units", None)
            beats.append(beat)
            beat_index += 1
        blocks.append({
            "index": idx,
            "scene_title": scene_group.get("title") or _scene_function(scene_text, cfg),
            "scene_function": scene_group.get("function") or _scene_function(scene_text, cfg),
            "plot_window": _clip(scene_text, 360),
            "anchors": _pick_representative_units(scene_units, limit=4),
            "dialogue_excerpts": _unique([item for item in scene_units if "“" in item or "”" in item or '"' in item], 3),
            "action_excerpts": _unique([
                item for item in scene_units
                if any(word in item for word in ("走", "拉", "按", "甩", "拎", "拖", "拨", "挂", "拿", "坐", "起身", "冲", "抱住"))
            ], 3),
            "result_excerpts": beats[-1].get("result_excerpts", []) if beats else [],
            "beats": beats,
        })
    return blocks


def _split_background_and_scene_units(window: list[dict[str, Any]], rules: dict[str, Any] | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not window:
        return [], []
    cfg = _source_progress_rules(rules)
    background_cfg = cfg.get("background_split") if isinstance(cfg.get("background_split"), dict) else {}
    start_hints = _as_str_list(background_cfg.get("scene_start_hints"))
    if not start_hints:
        return [], window
    start_idx = -1
    for idx, item in enumerate(window):
        text = str(item.get("text", "") or "")
        if any(hint in text for hint in start_hints):
            start_idx = idx
            break
    if 0 < start_idx < max(2, int(len(window) * 0.65)):
        return window[:start_idx], window[start_idx:]
    return [], window


def build_source_progress_contexts(
    source_text: str,
    total_chapters: int = 10,
    *,
    config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    rules = _source_progress_rules(config)
    chapters = split_source_chapters(source_text)
    if not chapters:
        return []

    chapter_groups: list[dict[str, Any]] = []
    units: list[dict[str, Any]] = []
    for chapter in chapters:
        chapter_units = _split_units(chapter.get("content", ""))
        group_units: list[dict[str, Any]] = []
        for local_idx, unit in enumerate(chapter_units):
            payload = {
                "source_chapter_no": chapter.get("chapter_no", 1),
                "source_chapter_title": chapter.get("title", ""),
                "local_index": local_idx,
                "text": unit,
            }
            units.append(payload)
            group_units.append(payload)
        if group_units:
            chapter_groups.append({
                "chapter_no": chapter.get("chapter_no", len(chapter_groups) + 1),
                "title": chapter.get("title", ""),
                "units": group_units,
            })
    if not units:
        return []

    total = max(1, int(total_chapters or 10))
    contexts: list[dict[str, Any]] = []
    for idx in range(total):
        if len(chapter_groups) > 1:
            group_count = len(chapter_groups)
            start = min(group_count - 1, int(round(group_count * idx / total)))
            end = int(round(group_count * (idx + 1) / total))
            if idx == total - 1:
                end = group_count
            end = min(group_count, max(start + 1, end))
            selected_groups = chapter_groups[start:end]
            window = [unit for group in selected_groups for unit in group.get("units", [])]
        else:
            unit_count = len(units)
            start = min(unit_count - 1, int(round(unit_count * idx / total)))
            end = int(round(unit_count * (idx + 1) / total))
            if idx == total - 1:
                end = unit_count
            end = min(unit_count, max(start + 1, end))
            window = units[start:end]
        source_chapter_nos = []
        for item in window:
            no = item["source_chapter_no"]
            if no not in source_chapter_nos:
                source_chapter_nos.append(no)
        background_window, scene_window = _split_background_and_scene_units(window, rules)
        texts = [item["text"] for item in scene_window]
        if not texts:
            texts = [item["text"] for item in window]
            scene_window = window
        background_texts = [item["text"] for item in background_window]
        contexts.append({
            "target_chapter": idx + 1,
            "source_chapter_range": f"{source_chapter_nos[0]}-{source_chapter_nos[-1]}" if len(source_chapter_nos) > 1 else str(source_chapter_nos[0]),
            "source_chapter_titles": [
                str(item.get("source_chapter_title", "") or "")
                for item in window
                if str(item.get("source_chapter_title", "") or "")
            ][:3],
            "background_context": _clip("".join(background_texts), 360) if background_texts else "",
            "anchors": _pick_representative_units(texts, limit=6),
            "dialogue_or_action": _pick_dialogue(texts, limit=3),
            "source_scene_blocks": _build_source_scene_blocks(scene_window, limit=6, rules=rules),
            "progress_excerpt": _clip("".join(texts), 420),
            "unit_count": len(window),
        })
    return contexts


def format_source_progress_for_prompt(context: dict[str, Any] | None) -> str:
    if not isinstance(context, dict) or not context:
        return ""
    lines = [
        "【原文情节发展参考】",
        "用途：只用于把握原文当前进度、事件顺序和冲突递进；不得照抄原文句子，不得提前使用后续原文情节。",
        f"对应生成章：第{context.get('target_chapter', '')}章",
        f"对应原文章节范围：{context.get('source_chapter_range', '')}",
    ]
    titles = [item for item in context.get("source_chapter_titles", []) or [] if str(item).strip()]
    if titles:
        lines.append("原文章节标题：" + " / ".join(titles[:3]))
    background = str(context.get("background_context", "") or "").strip()
    if background:
        lines.append("前情/前世背景：" + background)
    scene_blocks = [
        item for item in context.get("source_scene_blocks", []) or []
        if isinstance(item, dict)
    ]
    if scene_blocks:
        lines.append("原文场面块：")
        for block in scene_blocks[:6]:
            title = str(block.get("scene_title", "") or "").strip()
            title_part = f"｜{title}" if title else ""
            lines.append(f"{block.get('index', '')}. 场面功能：{block.get('scene_function', '')}{title_part}")
            plot_window = str(block.get("plot_window", "") or "").strip()
            if plot_window:
                lines.append(f"   - 场面窗口：{plot_window}")
            anchors = [item for item in block.get("anchors", []) or [] if str(item).strip()]
            if anchors:
                lines.append("   - 场面锚点：" + " / ".join(anchors[:4]))
            dialogue = [item for item in block.get("dialogue_excerpts", []) or [] if str(item).strip()]
            action = [item for item in block.get("action_excerpts", []) or [] if str(item).strip()]
            result = [item for item in block.get("result_excerpts", []) or [] if str(item).strip()]
            if dialogue:
                lines.append("   - 关键对白：" + " / ".join(dialogue[:3]))
            if action:
                lines.append("   - 关键动作：" + " / ".join(action[:3]))
            if result:
                lines.append("   - 结果落点：" + " / ".join(result[:2]))
            beats = [item for item in block.get("beats", []) or [] if isinstance(item, dict)]
            if beats:
                lines.append("   - 场面内拍点：")
                for beat in beats[:4]:
                    beat_text = str(beat.get("beat", "") or "").strip()
                    if beat_text:
                        lines.append(f"     * {_clip(beat_text, 120)}")
    anchors = [item for item in context.get("anchors", []) or [] if str(item).strip()]
    if anchors:
        lines.append("情节锚点：")
        lines.extend(f"- {item}" for item in anchors[:6])
    dialogue = [item for item in context.get("dialogue_or_action", []) or [] if str(item).strip()]
    if dialogue:
        lines.append("关键对白/动作摘录：")
        lines.extend(f"- {item}" for item in dialogue[:3])
    excerpt = str(context.get("progress_excerpt", "") or "").strip()
    if excerpt:
        lines.append("原文进度摘要：" + excerpt)
    return "\n".join(lines)


__all__ = [
    "build_source_progress_contexts",
    "format_source_progress_for_prompt",
    "read_source_text_file",
    "split_source_chapters",
]
