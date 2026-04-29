"""
片段库构建脚本 v25

按照《小说梗概模板字段设计 + 章节剧情卡 Schema + 正文 Chunk 标签规范》
重建正文库：
  1. 每章仅保留 L1 scene chunk
  2. L1 走 scene LLM 标注并映射到章节剧情卡
  3. 不再生成 L2 子块与 L2 标签
  4. 保留 legacy semantic_tag / story_phase_tag 等兼容字段
"""

import argparse
import os
import re
import sys
from pathlib import Path

from tqdm import tqdm

from chunk_labeler_v1 import label_scene_chunks
from semantic_chunker_v1 import build_semantic_scene_entries
from vector_store_adapter import create_vector_store

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.append(str(_PROJECT_ROOT))

from generators.outline_schema_v1 import (
    build_chapter_card_retrieval_text,
    chapter_card_map,
    detect_conflict_types,
    detect_evidence_tags,
    detect_scene_tags,
    parse_outline_book,
    source_name_to_book_id,
)

# ============================================================
# 配置
# ============================================================
DB_DIR = Path(
    os.getenv(
        "CHUNK_DB_DIR",
        str(_PROJECT_ROOT / "data" / "rag_db" / "qdrant_db"),
    )
).expanduser()
COLLECTION_NAME = "tomato_novels"
RESET_COLLECTION = True
EMBED_MODEL = os.getenv(
    "RAG_EMBED_MODEL",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
)

# 切分参数
L1_CHUNK_MIN = 320
L1_CHUNK_MAX = 1200
L1_CHUNK_MIN_SENTENCES = 4
L1_CHUNK_MAX_SENTENCES = 12
INTRO_MAX_SENTENCES = 5
CHUNK_MIN = L1_CHUNK_MIN
CHUNK_MAX = L1_CHUNK_MAX
CHUNK_MIN_SENTENCES = L1_CHUNK_MIN_SENTENCES
CHUNK_MAX_SENTENCES = L1_CHUNK_MAX_SENTENCES
CHUNK_SPLIT_MODE = os.getenv("CHUNK_SPLIT_MODE", "semantic").strip().lower() or "semantic"
SEMANTIC_BREAK_PERCENTILE = float(os.getenv("SEMANTIC_BREAK_PERCENTILE", "0.78") or 0.78)
CHUNK_OVERLAP_SENTENCES = int(os.getenv("CHUNK_OVERLAP_SENTENCES", "2") or 2)

# 付费卡点参数（可按需调整）
PAYWALL_CHAPTER = "4"       # 哪一章视为付费卡点章节
PAYWALL_TAIL_CHUNKS = 2     # 该章节末尾几个 scene chunk 标记为 paywall_candidate

# 输入目录：小说原文 .txt 文件所在目录
INPUT_DIR = Path(
    os.getenv(
        "CHUNK_INPUT_DIR",
        str(_PROJECT_ROOT / "data" / "bestseller"),
    )
).expanduser()
DEFAULT_LABEL_MODEL = os.getenv("CHUNK_LABEL_MODEL", "volc").strip() or "volc"

# ============================================================
# 章节识别 & 噪声过滤（与 v19 一致）
# ============================================================
CHAPTER_HEADER_PATTERNS = [
    re.compile(r"^\s*第0*(\d{1,3})章(?:\s*[:：\-—]\s*.*|\s+.*)?\s*$"),
    re.compile(r"^\s*\*+\s*0*(\d{1,3})\s*[\.．、]\s*$"),
]

NOISE_PATTERNS = [
    r"^\s*[=\-_*~─═—━·•]{3,}\s*$",
    r"^\s*(?:[=\-_*~─═—━]{2,}\s*){2,}\s*$",
    r"^\s*作者有话说.*$",
    r"^\s*读者.*?互动.*$",
    r"^\s*本章完.*$",
    r"^\s*全文完\s*$",
    r"^\s*[(（]?\s*全文完\s*[)）]?\s*$",
    r"^\s*[—\- ]*END[—\- ]*\s*$",
    r"^\s*[—\- ]*完[—\- ]*\s*$",
    r"^\s*感谢.*(收藏|月票|推荐|打赏).*$",
    r"^\s*欢迎.*(评论|收藏|打赏).*$",
    r"^\s*平台.*(规则|审核|提示).*$",
]

# ============================================================
# 语义标签词表（v20：合并为 5 组，每组对应一个标签）
# ============================================================
CONFLICT_KEYWORDS = [
    "揭穿", "反杀", "凭什么", "翻盘", "当众", "打脸", "算账",
    "反击", "质问", "讽刺", "冷笑", "挑衅", "威胁",
    "你敢", "闭嘴", "滚",
]
PLOT_KEYWORDS = [
    "发现", "知道", "原来", "竟然", "显示", "记录", "转账",
    "证据", "监控", "合同", "报告", "结果", "消息", "通知",
    "突然", "就在这时", "下一秒", "门开了", "手机震了",
    "电话响了", "他来了", "递过来",
]
CHARACTER_KEYWORDS = [
    "她是", "他是", "向来", "一向", "从来", "骨子里",
    "习惯", "性子", "脾气", "眼神", "嘴角", "声音",
    "模样", "性格", "冷静", "隐忍", "偏执", "温柔",
]
EMOTION_KEYWORDS = [
    "委屈", "崩溃", "绝望", "心凉", "心冷", "难受",
    "慌", "紧张", "害怕", "不甘", "恨", "愤怒",
    "甜", "酸", "心疼", "发抖", "发寒",
    "眼眶", "鼻尖", "哽咽", "窒息", "心口",
    "疼", "痛", "怕", "汗", "抖", "颤", "冷", "麻",
]
SETTING_KEYWORDS = [
    "客厅", "卧室", "医院", "学校", "教室", "公司",
    "办公室", "别墅", "走廊", "门口", "群里", "同学群",
    "深夜", "清晨", "回国", "婚礼", "宴会", "雨夜",
]

ACTION_VERBS = (
    "抓", "拽", "扯", "按", "推", "撞", "退", "避", "躲", "抽回", "甩开",
    "攥", "掐", "压", "逼", "堵", "扑", "跪", "抬", "掀", "甩", "拍",
    "砸", "冲", "盯", "钉", "转身", "绕开", "离开", "放下", "抬手", "扣住",
)
ACTION_NOISE_WORDS = (
    "存款", "生活费", "工资", "工作", "辞职", "辞了工作", "备孕", "财产",
    "转账", "首付", "每月", "开始给", "发现家庭", "一点点被",
)

_BODY_REACTION_HINTS = {
    "攥紧": ("攥紧", "攥成", "攥住", "掐进", "指节发白"),
    "后退": ("后退", "退开", "退后", "往后退", "退了半步"),
    "避开": ("避开", "躲开", "偏开", "侧身", "绕开"),
    "发僵": ("僵住", "发僵", "僵硬", "愣住"),
    "抬眼": ("抬眼", "抬起眼", "抬头看", "抬眸"),
    "压声": ("压低声音", "压着嗓子", "声音发紧", "声音发哑"),
    "发抖": ("发抖", "手抖", "指尖发颤", "发颤", "哆嗦"),
    "抽回": ("抽回", "抽出", "猛地抽回"),
    "转身": ("转身", "扭头就走", "没回头", "头也不回"),
}

_ACTION_PATTERN_HINTS = {
    "逼近压迫": ("逼近", "堵住", "按住", "抓住", "拽住", "扯住", "压过来", "掐住"),
    "后撤防御": ("后退", "退开", "躲开", "避开", "抽回", "甩开", "挣开"),
    "冷处理离场": ("放下", "转身", "离开", "绕开", "没回头", "头也不回"),
    "动作反击": ("甩过去", "推开", "砸过去", "掀开", "按回去", "踹", "撞开"),
    "取证操作": ("截图", "录音", "调监控", "保存", "拍下", "翻出", "点开"),
    "照料安抚": ("扶住", "抱起", "拍了拍", "擦掉", "护在身后", "搂住"),
}

# 标签判定的固定优先级（命中数相同时按此排序）
_TAG_PRIORITY = {"Conflict": 0, "Plot": 1, "Character": 2, "Emotion": 3, "Setting": 4}
_TAG_WORDLISTS = {
    "Conflict": CONFLICT_KEYWORDS,
    "Plot": PLOT_KEYWORDS,
    "Character": CHARACTER_KEYWORDS,
    "Emotion": EMOTION_KEYWORDS,
    "Setting": SETTING_KEYWORDS,
}

# ============================================================
# 句子切分常量
# ============================================================
_SENTENCE_END_CORE = set("。！？；…!?")
_TRAILING_CLOSERS = set('”’」』】）》〕）)]')
_OPENING_QUOTES = set('“‘「『《（([「')
_CLOSING_QUOTES = set('”’」』》）)]')


# ============================================================
# 语义标签判定（v20 精简版）
# ============================================================
def _tag_semantic(text: str, section_type: str = "") -> str:
    """
    五大语义标签：Conflict / Plot / Character / Emotion / Setting
    判定方式：统计各词表命中数，取最高者；平局按固定优先级。
    导语段落特殊处理：优先 Setting / Character。
    """
    if not text:
        return "Setting"

    counts = {}
    for tag, words in _TAG_WORDLISTS.items():
        counts[tag] = sum(1 for w in words if w in text)

    # 导语段落：若 Setting 或 Character 有命中，优先返回
    if section_type == "intro":
        if counts["Setting"] >= 1:
            return "Setting"
        if counts["Character"] >= 1:
            return "Character"
        if counts["Emotion"] >= 1:
            return "Emotion"
        if counts["Plot"] >= 1:
            return "Plot"
        return "Setting"

    # 正文：取命中数最大的标签，平局按优先级
    best_tag = max(
        counts,
        key=lambda t: (counts[t], -_TAG_PRIORITY[t]),
    )
    return best_tag if counts[best_tag] >= 1 else "Setting"


# ============================================================
# 句子切分（与 v19 完全一致）
# ============================================================
def _extend_cut_to_sentence_closers(text: str, cut: int) -> int:
    n = len(text)
    while cut < n and text[cut] in _TRAILING_CLOSERS:
        cut += 1
    return cut


def _split_sentences(text: str) -> list[str]:
    """按句末标点切分，保留后置引号，绝不降级到逗号。"""
    text = text.strip()
    if not text:
        return []
    sents: list[str] = []
    start = 0
    n = len(text)
    i = 0
    while i < n:
        if text[i] in _SENTENCE_END_CORE:
            cut = _extend_cut_to_sentence_closers(text, i + 1)
            seg = text[start:cut].strip()
            if seg:
                sents.append(seg)
            start = cut
            i = cut
            continue
        i += 1
    tail = text[start:].strip()
    if tail:
        sents.append(tail)
    return sents


def _has_sentence_end(text: str) -> bool:
    s = str(text or "").strip()
    if not s:
        return False
    if s[-1] in _SENTENCE_END_CORE:
        return True
    if s[-1] in _CLOSING_QUOTES:
        return any(ch in _SENTENCE_END_CORE for ch in s[-4:])
    return False


def _quote_balanced(text: str) -> bool:
    s = str(text or "")
    if s.count("“") != s.count("”"):
        return False
    if s.count("‘") != s.count("’"):
        return False
    if s.count('"') % 2:
        return False
    return True


def _clean_snippet_sentence(sent: str) -> str:
    s = str(sent or "").strip()
    if not s:
        return ""
    if not _has_sentence_end(s):
        return ""
    if not _quote_balanced(s):
        return ""
    if s[0] in _CLOSING_QUOTES:
        return ""
    if s[-1] in _OPENING_QUOTES:
        return ""
    return s


def _safe_join_complete_sentences(sentences: list[str], max_sentences: int = 3, max_chars: int = 220) -> str:
    picked: list[str] = []
    total = 0
    for sent in sentences or []:
        clean = _clean_snippet_sentence(sent)
        if not clean:
            continue
        if picked and total + len(clean) > max_chars:
            break
        if not picked and len(clean) > max_chars:
            continue
        picked.append(clean)
        total += len(clean)
        if len(picked) >= max_sentences:
            break
    return "".join(picked).strip()


def _last_sentence_cut_in_chunk(chunk: str) -> int:
    for i in range(len(chunk) - 1, -1, -1):
        if chunk[i] in _SENTENCE_END_CORE:
            return _extend_cut_to_sentence_closers(chunk, i + 1)
    return -1


def _force_sentence_ending(chunk: str) -> str:
    cur = chunk.strip()
    if not cur:
        return ""
    if cur[-1] in _SENTENCE_END_CORE or cur[-1] in _TRAILING_CLOSERS:
        return cur
    cut = _last_sentence_cut_in_chunk(cur)
    if cut > 0:
        cur = cur[:cut].strip()
    return cur


def _normalize_sentence(sentence: str) -> str:
    cur = re.sub(r"\s+", " ", str(sentence or "")).strip()
    if not cur:
        return ""
    return _force_sentence_ending(cur)


def _collect_sentences(text: str) -> list[str]:
    sentences = []
    for sent in _split_sentences(text):
        cur = _normalize_sentence(sent)
        if cur:
            sentences.append(cur)
    return sentences


# ============================================================
# chunk 组装（与 v19 完全一致）
# ============================================================
def _build_chunk_entries(
    sentences: list[str],
    *,
    min_len: int,
    max_len: int,
    min_sentences: int,
    max_sentences: int,
) -> list[dict]:
    if not sentences:
        return []

    entries: list[dict] = []
    cur_sents: list[str] = []
    start_idx = 0
    cur_len = 0

    def flush_cur():
        nonlocal cur_sents, start_idx, cur_len
        if not cur_sents:
            return
        text = "".join(cur_sents).strip()
        text = _force_sentence_ending(text)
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
        part = _normalize_sentence(sent)
        if not part:
            continue
        part_len = len(part)

        if not cur_sents:
            cur_sents = [part]
            start_idx = idx
            cur_len = part_len
            continue

        if len(cur_sents) >= max_sentences:
            flush_cur()
            cur_sents = [part]
            start_idx = idx
            cur_len = part_len
            continue

        next_count = len(cur_sents) + 1
        next_len = cur_len + part_len

        if next_count >= min_sentences and next_len >= max_len:
            cur_sents.append(part)
            cur_len = next_len
            flush_cur()
            continue

        cur_sents.append(part)
        cur_len = next_len

    # 尾部残余处理：不足 min_sentences 则合并到上一个 chunk
    if cur_sents:
        if entries and len(cur_sents) < min_sentences:
            prev = entries[-1]
            merged_sents = sentences[prev["sentence_start"]:prev["sentence_end"] + 1] + cur_sents
            merged_text = _force_sentence_ending("".join(merged_sents).strip())
            prev["text"] = merged_text
            prev["sentence_end"] = start_idx + len(cur_sents) - 1
            prev["sentence_count"] = prev["sentence_end"] - prev["sentence_start"] + 1
        else:
            flush_cur()

    return entries


# ============================================================
# 章节拆分 & 文本清洗（与 v19 完全一致）
# ============================================================
def _is_noise_line(s: str) -> bool:
    if not s:
        return True
    return any(re.match(pat, s) for pat in NOISE_PATTERNS)


def _detect_chapter_header(line: str) -> dict | None:
    s = line.strip()
    if not s:
        return None
    for pattern in CHAPTER_HEADER_PATTERNS:
        m = pattern.match(s)
        if not m:
            continue
        chapter_no = m.group(1).strip()
        chapter_title = ""
        if "章" in s:
            tail = s.split("章", 1)[1].strip(" ：:-—")
            chapter_title = tail
        return {
            "header_line": s,
            "chapter_no": chapter_no,
            "chapter_title": chapter_title,
        }
    return None


def _split_novel_sections(raw_text: str) -> list[dict]:
    """按"导语/章节"分段：第一章之前归为 intro，章节之间严格隔离。"""
    lines = raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    sections: list[dict] = []
    current: dict = {
        "section_type": "intro",
        "chapter_no": "",
        "chapter_title": "",
        "lines": [],
    }
    for line in lines:
        header = _detect_chapter_header(line)
        if header:
            if any(x.strip() for x in current["lines"]):
                sections.append(current)
            current = {
                "section_type": "chapter",
                "chapter_no": header["chapter_no"],
                "chapter_title": header["chapter_title"],
                "lines": [],
            }
            continue
        current["lines"].append(line)
    if any(x.strip() for x in current["lines"]):
        sections.append(current)
    # 没有显式章节头时，整本默认视为第1章，而不是导语。
    has_chapter = any(sec["section_type"] == "chapter" for sec in sections)
    if not has_chapter and sections:
        merged_lines: list[str] = []
        for sec in sections:
            merged_lines.extend(sec["lines"])
        return [{
            "section_type": "chapter",
            "chapter_no": "1",
            "chapter_title": "",
            "lines": merged_lines,
        }]
    return sections


def _clean_text(text: str) -> str:
    lines = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        s = line.strip()
        if _is_noise_line(s):
            continue
        s = re.sub(r"^[=\-─═—━_*~·•]{3,}\s*", "", s)
        s = re.sub(r"\s*[=\-─═—━_*~·•]{3,}$", "", s)
        s = re.sub(r"^\s*[、，；：:]+\s*", "", s)
        s = s.strip()
        if s:
            lines.append(s)
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    if cleaned and cleaned[-1] not in _SENTENCE_END_CORE and cleaned[-1] not in _TRAILING_CLOSERS:
        cleaned += "。"
    return cleaned


def _title_from_filename(name: str) -> str:
    base = os.path.splitext(name)[0]
    base = re.sub(r"^\d+[_-]?", "", base)
    return base.strip()


def _normalize_chapter_no(value: str) -> str:
    s = str(value or "").strip()
    if not s:
        return ""
    if s.isdigit():
        return str(int(s))
    cn_map = {
        "零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
        "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
    }
    if s in cn_map:
        return str(cn_map[s])
    if len(s) == 2 and s[0] == "十" and s[1] in cn_map:
        return str(10 + cn_map[s[1]])
    if len(s) == 2 and s[1] == "十" and s[0] in cn_map:
        return str(cn_map[s[0]] * 10)
    if len(s) == 3 and s[1] == "十" and s[0] in cn_map and s[2] in cn_map:
        return str(cn_map[s[0]] * 10 + cn_map[s[2]])
    return s


def _join_tags(tags: list[str] | tuple[str, ...] | None) -> str:
    if not tags:
        return ""
    clean = [str(tag).strip() for tag in tags if str(tag).strip()]
    return "|".join(clean)


def _clean_tag_values(tags: list[str] | tuple[str, ...] | None, limit: int = 4) -> list[str]:
    if not tags:
        return []
    clean: list[str] = []
    for tag in tags:
        val = str(tag).strip()
        if val and val not in clean:
            clean.append(val)
        if len(clean) >= limit:
            break
    return clean


def _build_retrieval_text(
    *,
    chunk_text: str,
    scene_summary: str,
    story_phase_tag: str,
    scene_function_tag: str,
    semantic_focus_tags: list[str] | tuple[str, ...] | None,
    matched_chapter_beat: str,
) -> str:
    parts = [
        f"摘要:{str(scene_summary or '').strip()}",
        f"阶段:{str(story_phase_tag or '').strip()}",
        f"功能:{str(scene_function_tag or '').strip()}",
        f"写法:{_join_tags(list(semantic_focus_tags or []))}",
        f"拍点:{str(matched_chapter_beat or '').strip()}",
        f"原文:{str(chunk_text or '').strip()[:180]}",
    ]
    return "\n".join([part for part in parts if part.strip()])


_EVENT_HINTS = {
    "收到指控": ("指控", "骚扰", "跟踪", "威胁报警"),
    "遭遇羞辱": ("羞辱", "辱骂", "嘲讽", "网暴"),
    "被迫离开": ("离开", "赶下车", "滚", "搬走"),
    "线索发现": ("发现", "看见", "异常", "不对劲"),
    "怀疑加深": ("怀疑", "疑惑", "确信有人"),
    "调查取证": ("调查", "调取", "核实", "查到"),
    "身份异常": ("冒用", "旧手机号", "身份", "复印件"),
    "证据对比": ("对比", "比对", "吻合", "截图"),
    "不在场证明": ("不在场", "出入境", "合影"),
    "社交舆论攻击": ("微博", "舆论", "热搜", "评论"),
    "职场受波及": ("HR", "公司", "匿名举报", "工作"),
    "监控调取": ("监控", "调取监控"),
    "证据锁定": ("锁定", "关键证据", "人脸比对"),
    "主角布局": ("布局", "设局", "安排"),
    "三方对峙": ("三方对峙", "对峙", "当众"),
    "宴会入场": ("宴会", "会场", "入场"),
    "证据公开": ("公开", "甩出", "展示证据"),
    "反派狡辩": ("狡辩", "哭诉", "委屈"),
    "反派崩溃": ("崩溃", "跪地", "绝望"),
    "真相自曝": ("自曝", "亲口承认", "承认"),
    "警方立案": ("立案", "警方", "报案", "笔录"),
    "舆论反转": ("舆论反转", "长微博", "传播"),
    "财产返还": ("返还", "退还", "还钱"),
    "最后通话": ("最后一通电话", "道歉", "挂断"),
    "关系切断": ("切断", "拒绝复合", "分手"),
    "新生开启": ("新生活", "重新开始", "回归正轨"),
    "生产危机": ("生产", "产房", "宫缩"),
    "孩子身世疑点": ("孩子身世", "一模一样", "亲子"),
    "关键信物揭示": ("名片", "信物", "玉佩"),
    "报案咨询": ("咨询", "律师", "警官"),
    "法律制裁": ("判刑", "制裁", "拘留"),
}
_EMOTION_HINTS = {
    "冷静": ("冷静", "平静", "理性"),
    "压抑": ("压抑", "沉默", "喘不过气"),
    "紧张": ("紧张", "绷住", "手心全是汗"),
    "不安": ("不安", "发慌", "心里发沉"),
    "困惑": ("困惑", "疑惑", "不明白"),
    "疏离": ("疏离", "冷淡", "陌生"),
    "心寒": ("心寒", "心冷", "寒意"),
    "愤怒": ("愤怒", "恨", "火气"),
    "决绝": ("决绝", "不再", "彻底"),
    "冰冷": ("冰冷", "冷冰冰"),
    "疲惫": ("疲惫", "倦", "累"),
    "释然": ("释然", "如释重负"),
    "温暖": ("温暖", "暖意"),
    "希望": ("希望", "期待", "新的开始"),
    "羞辱": ("羞辱", "难堪"),
    "绝望": ("绝望", "崩溃"),
    "坚定": ("坚定", "必须", "决定"),
    "悬疑": ("诡异", "悬疑", "异常"),
    "讽刺": ("讽刺", "冷笑"),
    "爽感": ("解气", "痛快", "打脸"),
}
_READER_EFFECT_HINTS = {
    "好奇": ("好奇", "悬念", "异常"),
    "疑惑": ("疑惑", "不解", "异常"),
    "揪心": ("揪心", "压抑", "紧张"),
    "愤怒": ("愤怒", "憋闷", "不公"),
    "不公感": ("冤", "诬陷", "不公"),
    "憋闷": ("压抑", "憋屈"),
    "期待反击": ("反击", "布局", "证据"),
    "解气": ("打脸", "翻盘", "崩溃"),
    "紧张期待": ("对峙", "即将", "马上"),
    "释然": ("释然", "恢复"),
    "畅快": ("痛快", "畅快", "清算"),
    "心疼主角": ("心疼", "委屈", "无助"),
    "厌恶反派": ("绿茶", "虚伪", "恶心"),
    "毛骨悚然": ("毛骨悚然", "后背发凉"),
    "豁然开朗": ("真相", "终于知道"),
    "对新关系期待": ("靠近", "守护", "新生活"),
}
_RELATION_STATE_HINTS = {
    "前任对立": ("前男友", "前夫", "前妻"),
    "婚姻破裂": ("离婚", "婚姻", "分开"),
    "母子依附": ("方母", "妈宝", "母亲说"),
    "闺蜜支持": ("闺蜜", "徐可", "朋友帮忙"),
    "被误解": ("误会", "被指控", "不相信"),
    "暂时合作": ("合作", "一起查", "配合"),
    "守护者介入": ("警官", "闺蜜", "帮她"),
    "公开决裂": ("公开翻脸", "众人面前"),
    "情感切断": ("拒绝", "挂断", "彻底结束"),
    "缓慢靠近": ("靠近", "陪着", "守着"),
    "信任建立": ("相信", "站在我这边"),
}
_HOOK_TAG_MAP = {
    "trigger_abnormal": ["悬念钩子", "危机钩子"],
    "evidence_drop": ["证据钩子"],
    "truth_reveal": ["反转钩子", "证据钩子"],
    "pressure_escalation": ["情绪钩子", "危机钩子"],
    "hook_suspend": ["悬念钩子"],
    "public_face_slap": ["反转钩子"],
    "ending_release": ["收束钩子"],
}


def _chapter_no_int(value: str | int | None) -> int:
    try:
        return int(str(value or "").strip() or "0")
    except Exception:
        return 0


def _tag_list_from_mapping(text: str, mapping: dict[str, tuple[str, ...]], fallback: list[str] | None = None, limit: int = 4) -> list[str]:
    hits: list[str] = []
    for tag, words in mapping.items():
        if any(word in text for word in words):
            hits.append(tag)
        if len(hits) >= limit:
            break
    if hits:
        return hits
    return list((fallback or [])[:limit])


def _pick_narrative_function(scene_function_tag: str, chapter_function: str, content_role: str) -> str:
    mapping = {
        "trigger_abnormal": "指控" if content_role == "intro" else "铺垫",
        "status_confirmation": "怀疑",
        "lie_coverup": "试探",
        "probe_questioning": "试探",
        "evidence_drop": "证据形成",
        "truth_reveal": "揭露",
        "pressure_escalation": "受压",
        "decision_commit": "设局",
        "counterattack_execute": "对峙",
        "public_face_slap": "打脸",
        "relationship_shift": "反转",
        "hook_suspend": "反转",
        "payoff_settlement": "追责",
        "ending_release": "收束",
    }
    if scene_function_tag in mapping:
        return mapping[scene_function_tag]
    chapter_map = {
        "开场指控": "指控",
        "危机降临": "受压",
        "初步怀疑": "怀疑",
        "主角受压": "受压",
        "初次反击": "对峙",
        "证据发现": "证据形成",
        "调查推进": "调查",
        "冲突升级": "对峙",
        "核心反转触发": "反转",
        "关键证据成型": "证据形成",
        "布局设局": "设局",
        "公开对峙": "对峙",
        "真相揭露": "揭露",
        "反派崩溃": "崩溃",
        "舆论反转": "反转",
        "法律推进": "追责",
        "名誉恢复": "收束",
        "情感切断": "收束",
        "结局收束": "收束",
        "新生开启": "新生",
    }
    return chapter_map.get(chapter_function, "铺垫")


def _derive_event_tags(text: str, narrative_function: str, chapter_card: dict | None) -> list[str]:
    fallback = list((chapter_card or {}).get("key_events", []) or [])[:2]
    hits = _tag_list_from_mapping(text, _EVENT_HINTS, fallback=[], limit=4)
    if hits:
        return hits
    event_map = {
        "指控": ["收到指控"],
        "受压": ["遭遇羞辱"],
        "怀疑": ["怀疑加深"],
        "调查": ["调查取证"],
        "证据形成": ["证据锁定"],
        "设局": ["主角布局"],
        "对峙": ["三方对峙"],
        "揭露": ["证据公开"],
        "打脸": ["反派崩溃"],
        "追责": ["法律制裁"],
        "收束": ["关系切断"],
        "新生": ["新生开启"],
    }
    return event_map.get(narrative_function, fallback or ["线索发现"])


def _derive_emotion_tags(text: str, legacy_semantic_tag: str, chapter_card: dict | None) -> list[str]:
    return _clean_tag_values((chapter_card or {}).get("article_emotion", []) or [], limit=4)


def _derive_reader_effect_tags(text: str, chapter_card: dict | None) -> list[str]:
    return _clean_tag_values((chapter_card or {}).get("reader_emotion", []) or [], limit=4)


def _derive_relation_state(text: str) -> list[str]:
    return _tag_list_from_mapping(text, _RELATION_STATE_HINTS, fallback=[], limit=3)


def _derive_dialogue_density(text: str) -> str:
    quotes = text.count("“") + text.count("\"")
    if quotes >= 6:
        return "高"
    if quotes >= 2:
        return "中"
    return "低"


def _derive_time_state(text: str) -> str:
    if any(word in text for word in ("回忆", "那一年", "当年", "曾经")):
        return "回忆"
    if any(word in text for word in ("插叙", "与此同时")):
        return "插叙"
    if any(word in text for word in ("倒回", "倒叙")):
        return "倒叙"
    return "现实"


def _derive_style_tags(semantic_focus_tags: list[str], dialogue_density: str) -> list[str]:
    mapping = {
        "dialogue_conflict": "高压对白",
        "evidence_logic": "证据推进",
        "emotion_pressure": "压迫情绪",
        "identity_status": "身份落差",
        "action_reaction": "动作推进",
        "relationship_tension": "关系拉扯",
        "setting_support": "环境承压",
        "hook_signal": "悬念停钩",
        "payoff_emotion": "清算释放",
        "transition_bridge": "过桥推进",
    }
    tags = [mapping[tag] for tag in semantic_focus_tags if tag in mapping][:2]
    if dialogue_density == "高" and "高压对白" not in tags:
        tags.append("高压对白")
    return tags[:3]


def _derive_action_density(text: str) -> str:
    action_count = sum(text.count(word) for word in ACTION_VERBS)
    if action_count >= 8:
        return "高"
    if action_count >= 4:
        return "中"
    return "低"


def _derive_body_reaction_tags(text: str) -> list[str]:
    return _tag_list_from_mapping(text, _BODY_REACTION_HINTS, fallback=[], limit=4)


def _derive_action_pattern_tag(
    text: str,
    scene_function_tag: str,
    conflict_types: list[str] | None = None,
) -> str:
    for tag, words in _ACTION_PATTERN_HINTS.items():
        if any(word in text for word in words):
            return tag
    if scene_function_tag in {"counterattack_execute", "public_face_slap"}:
        return "动作反击"
    if scene_function_tag in {"evidence_drop", "truth_reveal"}:
        return "取证操作"
    if scene_function_tag in {"pressure_escalation", "status_confirmation"}:
        return "逼近压迫"
    if any("肢体冲突" in str(item or "") for item in (conflict_types or [])):
        return "逼近压迫"
    return ""


def _extract_action_view_text(text: str, max_sentences: int = 3) -> str:
    sentences = _split_sentences(text)
    action_sents = []
    for sent in sentences:
        sent = _clean_snippet_sentence(sent)
        if not sent:
            continue
        if any(word in sent for word in ACTION_VERBS) or any(
            word in sent
            for words in _BODY_REACTION_HINTS.values()
            for word in words
        ):
            action_sents.append(sent)
        if len(action_sents) >= max_sentences:
            break
    if action_sents:
        return _safe_join_complete_sentences(action_sents, max_sentences=max_sentences, max_chars=220)
    return ""


def _is_action_view_quality(text: str, body_reaction_tags: list[str] | None, action_pattern_tag: str) -> bool:
    t = str(text or "").strip()
    if len(t) < 6:
        return False
    verb_hits = sum(t.count(word) for word in ACTION_VERBS)
    has_body = bool(body_reaction_tags)
    has_pattern = bool(str(action_pattern_tag or "").strip())
    if not (verb_hits or has_body or has_pattern):
        return False
    if any(word in t for word in ACTION_NOISE_WORDS) and verb_hits < 2 and not has_body:
        return False
    return True


def _derive_action_strength_bucket(
    action_density: str,
    body_reaction_tags: list[str] | None,
    action_pattern_tag: str,
    action_view_text: str = "",
) -> tuple[str, bool]:
    if action_view_text and not _is_action_view_quality(action_view_text, body_reaction_tags, action_pattern_tag):
        return "low", False
    score = 0
    if action_density == "高":
        score += 2
    elif action_density == "中":
        score += 1
    score += min(len(body_reaction_tags or []), 2)
    if action_pattern_tag in {"逼近压迫", "后撤防御", "冷处理离场", "动作反击", "照料安抚"}:
        score += 2
    elif action_pattern_tag:
        score += 1
    if score >= 4:
        return "high", True
    if score >= 2:
        return "mid", True
    return "low", False


def _join_sentences_for_snippet(sentences: list[str], max_sentences: int = 3, max_chars: int = 220) -> str:
    return _safe_join_complete_sentences(sentences or [], max_sentences=max_sentences, max_chars=max_chars)


def _extract_dialogue_view_text(text: str, max_sentences: int = 3) -> str:
    sentences = _split_sentences(text)
    picked = [
        sent for sent in sentences
        if _clean_snippet_sentence(sent) and (("“" in sent and "”" in sent) or ('"' in sent))
    ]
    if len(picked) < 1:
        return ""
    return _join_sentences_for_snippet(picked, max_sentences=max_sentences)


def _derive_dialogue_pressure(text: str) -> str:
    t = str(text or "")
    score = 0
    score += t.count("！") + t.count("!") + t.count("？") + t.count("?")
    score += sum(1 for word in ("凭什么", "你敢", "闭嘴", "解释", "现在轮到你", "滚", "自重") if word in t)
    if score >= 4:
        return "high"
    if score >= 2:
        return "mid"
    return "low"


def _derive_conflict_tone(text: str) -> str:
    mapping = {
        "羞辱": ("贱", "不要脸", "丢人", "算计", "笑话"),
        "试探": ("是不是", "怎么", "到底", "你说"),
        "对峙": ("凭什么", "解释", "现在轮到你", "你敢"),
        "揭露": ("证据", "截图", "录音", "我看见了"),
        "冷嘲": ("呵", "可笑", "真会", "倒是"),
    }
    for tone, words in mapping.items():
        if any(word in text for word in words):
            return tone
    return ""


def _derive_paired_action_flag(text: str) -> bool:
    return any(word in str(text or "") for word in ACTION_VERBS)


def _extract_emotion_view_text(text: str, max_sentences: int = 3) -> str:
    sentences = _split_sentences(text)
    picked = []
    for sent in sentences:
        if any(word in sent for word in EMOTION_KEYWORDS):
            picked.append(sent)
            continue
        if any(word in sent for words in _BODY_REACTION_HINTS.values() for word in words):
            picked.append(sent)
    if not picked:
        return ""
    return _join_sentences_for_snippet(picked, max_sentences=max_sentences)


def _derive_emotion_mode(text: str, emotion_tags: list[str] | None) -> str:
    joined = "|".join(emotion_tags or [])
    if any(word in joined or word in text for word in ("绝望", "崩溃", "心凉")):
        return "崩开"
    if any(word in joined or word in text for word in ("决绝", "冷", "心冷")):
        return "决绝"
    if any(word in joined or word in text for word in ("压抑", "慌", "紧张", "害怕")):
        return "压着"
    return ""


def _derive_abstract_statement_penalty(text: str) -> bool:
    t = str(text or "")
    return any(word in t for word in ("我很", "我觉得", "我感到", "我突然意识到", "我终于明白"))


def _extract_setting_view_text(text: str, max_sentences: int = 2) -> str:
    sentences = _split_sentences(text)
    picked = []
    for sent in sentences:
        sent = _clean_snippet_sentence(sent)
        if not sent:
            continue
        if any(word in sent for word in SETTING_KEYWORDS) and (
            any(word in sent for word in EMOTION_KEYWORDS)
            or any(word in sent for words in _BODY_REACTION_HINTS.values() for word in words)
            or any(word in sent for word in ("压", "冷", "空", "响", "亮了又灭", "门口"))
        ):
            picked.append(sent)
    if not picked:
        return ""
    return _join_sentences_for_snippet(picked, max_sentences=max_sentences)


def _derive_setting_pressure_flag(text: str) -> bool:
    t = str(text or "")
    concrete_place = any(word in t for word in ("走廊", "雨", "灯", "门口", "医院", "婚礼", "会议室", "卧室", "客厅", "办公室", "车里", "楼下"))
    pressure_signal = any(word in t for word in ("冷", "空", "压", "静", "响", "刺眼", "发抖", "发紧", "堵"))
    return concrete_place and pressure_signal


def _extract_hook_view_text(text: str, max_sentences: int = 2) -> str:
    sentences = _split_sentences(text)
    if not sentences:
        return ""
    tail = [_clean_snippet_sentence(sent) for sent in sentences[-max_sentences:]]
    return _join_sentences_for_snippet(tail, max_sentences=max_sentences)


def _build_snippet_retrieval_text(
    *,
    snippet_type: str,
    text: str,
    style_summary: str,
    emotion_tags: list[str],
    reader_effect_tags: list[str],
    pacing_tag: str,
    body_reaction_tags: list[str],
    action_pattern_tag: str,
    extra_meta: dict,
) -> str:
    snippet_type = str(snippet_type or "").strip()
    text = str(text or "").strip()
    style_summary = str(style_summary or "").strip()

    if snippet_type == "dialogue":
        parts = [
            "类型:dialogue",
            f"写法:{style_summary}",
            f"压迫等级:{str(extra_meta.get('dialogue_pressure', '') or '').strip()}",
            f"冲突语气:{str(extra_meta.get('conflict_tone', '') or '').strip()}",
            f"伴随动作:{'是' if extra_meta.get('paired_action_flag') else '否'}",
            f"情绪:{_join_tags(emotion_tags)}",
            f"读者反馈:{_join_tags(reader_effect_tags)}",
            f"片段:{text}",
        ]
    elif snippet_type == "action":
        parts = [
            "类型:action",
            f"写法:{style_summary}",
            f"动作模式:{action_pattern_tag}",
            f"身体反应:{_join_tags(body_reaction_tags)}",
            f"动作强度:{str(extra_meta.get('action_strength_bucket', '') or '').strip()}",
            f"情绪:{_join_tags(emotion_tags)}",
            f"节奏:{pacing_tag}",
            f"片段:{text}",
        ]
    elif snippet_type == "emotion":
        parts = [
            "类型:emotion",
            f"写法:{style_summary}",
            f"情绪方式:{str(extra_meta.get('emotion_mode', '') or '').strip()}",
            f"情绪:{_join_tags(emotion_tags)}",
            f"读者反馈:{_join_tags(reader_effect_tags)}",
            f"身体反应:{_join_tags(body_reaction_tags)}",
            f"片段:{text}",
        ]
    elif snippet_type == "setting":
        parts = [
            "类型:setting",
            f"写法:{style_summary}",
            f"环境承压:{'是' if extra_meta.get('setting_pressure_flag') else '否'}",
            f"情绪:{_join_tags(emotion_tags)}",
            f"读者反馈:{_join_tags(reader_effect_tags)}",
            f"节奏:{pacing_tag}",
            f"片段:{text}",
        ]
    elif snippet_type == "hook":
        parts = [
            "类型:hook",
            f"写法:{style_summary}",
            f"钩子强度:{str(extra_meta.get('hook_strength', '') or '').strip()}",
            f"读者反馈:{_join_tags(reader_effect_tags)}",
            f"情绪:{_join_tags(emotion_tags)}",
            f"片段:{text}",
        ]
    else:
        parts = [
            f"类型:{snippet_type}",
            f"写法:{style_summary}",
            f"情绪:{_join_tags(emotion_tags)}",
            f"读者反馈:{_join_tags(reader_effect_tags)}",
            f"片段:{text}",
        ]
    return "\n".join([part for part in parts if str(part).strip()])[:650]


def _build_style_snippets(
    *,
    source: str,
    title: str,
    book_id: str,
    parent_chunk_id: str,
    chapter_no: int,
    chapter_title: str,
    section_type: str,
    content_role: str,
    chunk_text: str,
    semantic_tag: str,
    primary_outline_tag: str,
    scene_summary: str,
    chapter_function: str,
    narrative_function: str,
    conflict_type_text: str,
    emotion_tags: list[str],
    reader_effect_tags: list[str],
    pacing_tag: str,
    story_phase_tag: str,
    scene_function_tag: str,
    semantic_focus_tags: list[str],
    matched_chapter_beat: str,
    action_density: str,
    body_reaction_tags: list[str],
    action_pattern_tag: str,
    action_view_text: str,
    scene_tag_text: str,
    evidence_tag_text: str,
    label_source: str,
    label_confidence: float,
    is_paywall_candidate: bool,
) -> list[dict]:
    snippets: list[dict] = []

    def add_snippet(snippet_type: str, text: str, extra_meta: dict):
        text = str(text or "").strip()
        if not text:
            return
        snippet_id = f"{parent_chunk_id}_{snippet_type}_01"
        style_summary = str(extra_meta.get("style_summary", "") or "").strip()
        retrieval_text = _build_snippet_retrieval_text(
            snippet_type=snippet_type,
            text=text,
            style_summary=style_summary,
            emotion_tags=emotion_tags,
            reader_effect_tags=reader_effect_tags,
            pacing_tag=pacing_tag,
            body_reaction_tags=body_reaction_tags,
            action_pattern_tag=action_pattern_tag,
            extra_meta=extra_meta,
        )
        meta = {
            "record_type": "style_snippet",
            "snippet_type": snippet_type,
            "source": source,
            "title": title,
            "book_id": book_id,
            "chunk_id": snippet_id,
            "parent_chunk_id": parent_chunk_id,
            "chapter_no": chapter_no,
            "chapter_title": chapter_title,
            "section_type": section_type,
            "chunk_level": "snippet",
            "content_role": content_role,
            "semantic_tag": semantic_tag,
            "primary_outline_tag": primary_outline_tag,
            "scene_summary": "",
            "chunk_summary": style_summary[:80],
            "chapter_function": "",
            "narrative_function": "",
            "conflict_type_text": "",
            "emotion_tag_text": _join_tags(emotion_tags),
            "reader_effect_tag_text": _join_tags(reader_effect_tags),
            "pacing_tag": pacing_tag,
            "story_phase_tag": "",
            "scene_function_tag": "",
            "semantic_focus_tags_text": "",
            "matched_chapter_beat": "",
            "action_density": action_density,
            "body_reaction_tags_text": _join_tags(body_reaction_tags),
            "action_pattern_tag": action_pattern_tag,
            "action_view_text": action_view_text,
            "scene_tag_text": "",
            "evidence_tag_text": "",
            "label_source": label_source,
            "label_confidence": label_confidence,
            "retrieval_text": retrieval_text,
            "sentence_count": len(_split_sentences(text)),
            "char_len": len(text),
            "is_paywall_candidate": bool(is_paywall_candidate),
            "retrieval_route": snippet_type,
            **extra_meta,
        }
        snippets.append({
            "doc": text,
            "id": f"s_{snippet_id}",
            "metadata": meta,
        })

    dialogue_text = _extract_dialogue_view_text(chunk_text)
    if dialogue_text:
        add_snippet("dialogue", dialogue_text, {
            "style_summary": "高压对白或带冲突意味的对话片段",
            "dialogue_pressure": _derive_dialogue_pressure(dialogue_text),
            "conflict_tone": _derive_conflict_tone(dialogue_text),
            "paired_action_flag": _derive_paired_action_flag(dialogue_text),
        })

    if action_view_text and _is_action_view_quality(action_view_text, body_reaction_tags, action_pattern_tag) and any((body_reaction_tags, action_pattern_tag, action_density in {"高", "中"})):
        add_snippet("action", action_view_text, {
            "style_summary": "动作带情绪和即时结果的近景片段",
            "dialogue_pressure": "low",
            "conflict_tone": "",
            "paired_action_flag": True,
            "action_strength_bucket": "high" if action_density == "高" else ("mid" if action_density == "中" else "low"),
            "action_candidate": True,
        })

    emotion_text = _extract_emotion_view_text(chunk_text)
    if emotion_text and not _derive_abstract_statement_penalty(emotion_text):
        add_snippet("emotion", emotion_text, {
            "style_summary": "情绪通过动作、感官和现场压力呈现",
            "emotion_mode": _derive_emotion_mode(emotion_text, emotion_tags),
            "abstract_statement_penalty": False,
        })

    setting_text = _extract_setting_view_text(chunk_text)
    if setting_text and _derive_setting_pressure_flag(setting_text):
        add_snippet("setting", setting_text, {
            "style_summary": "环境贴紧当下压力而非空镜头",
            "setting_pressure_flag": _derive_setting_pressure_flag(setting_text),
        })

    if scene_function_tag == "hook_suspend" or is_paywall_candidate or content_role == "paywall_candidate":
        hook_text = _extract_hook_view_text(chunk_text)
        if hook_text:
            add_snippet("hook", hook_text, {
                "style_summary": "章尾停顿、悬念或反转前的收束句",
                "hook_strength": "high" if is_paywall_candidate else "mid",
            })

    return snippets


def _derive_character_tags(text: str, chapter_card: dict | None, outline_book: dict | None) -> tuple[list[str], str]:
    names = [str(item.get("name", "")).strip() for item in (outline_book or {}).get("character_profiles", []) or [] if str(item.get("name", "")).strip()]
    tags = [name for name in names if name in text][:4]
    if not tags:
        tags = list((chapter_card or {}).get("key_characters", []) or [])[:3]
    dominant = tags[0] if tags else ""
    if not dominant and (chapter_card or {}).get("key_characters"):
        dominant = str((chapter_card or {}).get("key_characters", [""])[0] or "")
    return tags, dominant


def _derive_mapped_outline_events(text: str, chapter_card: dict | None) -> list[str]:
    key_events = list((chapter_card or {}).get("key_events", []) or [])
    hits = [event for event in key_events if event and (event[:6] in text or event[-6:] in text)]
    return hits[:4] or key_events[:2]


def _derive_quality_score(text: str, confidence: float, chunk_level: str) -> float:
    base = 0.62
    length_bonus = min(len(text) / 760, 1.0) * 0.18
    conf_bonus = min(max(float(confidence or 0.0), 0.0), 1.0) * 0.2
    return round(min(base + length_bonus + conf_bonus, 0.98), 3)


# ============================================================
# 主构建流程
# ============================================================
def build_vector_db(model_name: str = DEFAULT_LABEL_MODEL, limit: int = 0):
    print("=" * 50)
    print("片段库构建 v25 (L1 only + chapter-card schema)")
    print("=" * 50)

    if not INPUT_DIR.exists():
        print(f"未找到小说原文目录，请检查：{INPUT_DIR}")
        return

    try:
        DB_DIR.mkdir(parents=True, exist_ok=True)
        print(f"嵌入模型：{EMBED_MODEL}")
        print("向量后端：qdrant")
        print(f"标签模型：{model_name}")
        print(f"切块模式：{CHUNK_SPLIT_MODE}")
        print("首次运行可能需要下载模型，请耐心等待…")
        collection = create_vector_store(
            db_dir=DB_DIR,
            collection_name=COLLECTION_NAME,
            model_name=EMBED_MODEL,
            local_files_only=True,
            reset=RESET_COLLECTION,
        )
        embed_fn = collection.embedder
        _ = embed_fn(["warmup"])
    except Exception as e:
        print(f"【错误】嵌入模型加载失败：{e}")
        print("提示：请确认网络可用，或先手动下载模型，再设置 RAG_EMBED_MODEL 指向本地路径。")
        sys.exit(1)

    documents: list[str] = []
    metadatas: list[dict] = []
    ids: list[str] = []
    batch_size = 2000

    def flush_batch(force: bool = False):
        nonlocal documents, metadatas, ids
        if not documents:
            return
        if not force and len(documents) < batch_size:
            return
        collection.add(documents=documents, metadatas=metadatas, ids=ids)
        tqdm.write(f"  已写入 {len(documents)} 条 → 向量库")
        documents, metadatas, ids = [], [], []

    chunk_id = 0
    files_seen = 0
    outline_tag_counts: dict[str, int] = {}
    legacy_tag_counts: dict[str, int] = {t: 0 for t in _TAG_PRIORITY}
    story_phase_counts: dict[str, int] = {}
    scene_function_counts: dict[str, int] = {}
    semantic_focus_counts: dict[str, int] = {}
    label_source_counts: dict[str, int] = {}
    chunk_level_counts: dict[str, int] = {}
    narrative_function_counts: dict[str, int] = {}

    all_files = sorted(f for f in os.listdir(INPUT_DIR) if f.endswith(".txt"))
    if limit and limit > 0:
        all_files = all_files[:limit]
    progress = tqdm(all_files, desc="读取小说", unit="篇", mininterval=0.5, dynamic_ncols=True)

    for file_idx, filename in enumerate(progress, 1):
        filepath = INPUT_DIR / filename
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read()

        files_seen += 1
        title = _title_from_filename(filename)
        book_id = source_name_to_book_id(filename)
        sections = _split_novel_sections(text)
        chapter_occurrence_counts: dict[str, int] = {}
        outline_path = _PROJECT_ROOT / "data" / "outline" / f"{Path(filename).stem}_拆解结果.txt"
        outline_book = parse_outline_book(
            outline_path.read_text(encoding="utf-8", errors="ignore"),
            outline_path.name,
        ) if outline_path.exists() else {
            "book_id": book_id,
            "title": title,
            "chapter_cards": [],
            "character_profiles": [],
        }
        chapter_cards = chapter_card_map(outline_book)

        for sec_idx, sec in enumerate(sections):
            cleaned = _clean_text("\n".join(sec["lines"]))
            if not cleaned:
                continue

            chapter_no = _normalize_chapter_no(sec["chapter_no"])
            chapter_no_int = _chapter_no_int(chapter_no)
            is_intro = sec["section_type"] == "intro"
            chapter_card = chapter_cards.get(chapter_no_int, {}) if chapter_no_int > 0 else {}
            if not is_intro and chapter_no:
                chapter_occurrence_counts[chapter_no] = chapter_occurrence_counts.get(chapter_no, 0) + 1
            chapter_occurrence = chapter_occurrence_counts.get(chapter_no, 1) if chapter_no else 1
            sentences = _collect_sentences(cleaned)
            if not sentences:
                continue

            if is_intro:
                intro_text = _force_sentence_ending("".join(sentences).strip())
                chunk_entries = [{
                    "text": intro_text,
                    "sentence_start": 0,
                    "sentence_end": max(len(sentences) - 1, 0),
                    "sentence_count": len(sentences),
                }] if intro_text else []
            else:
                if CHUNK_SPLIT_MODE == "semantic":
                    try:
                        anchor_texts = []
                        if chapter_card:
                            anchor_texts.extend([
                                str(chapter_card.get("plot_summary", "") or ""),
                                str(chapter_card.get("chapter_function", "") or ""),
                                str(chapter_card.get("hook_type", "") or ""),
                            ])
                            anchor_texts.extend(list(chapter_card.get("key_events", []) or []))
                            anchor_texts.extend(list(chapter_card.get("scene_list", []) or []))
                            anchor_texts.extend(list(chapter_card.get("evidence_list", []) or []))
                            anchor_texts.extend(list(chapter_card.get("conflict_type", []) or []))
                        chunk_entries = build_semantic_scene_entries(
                            sentences,
                            embedder=embed_fn,
                            min_len=L1_CHUNK_MIN,
                            max_len=L1_CHUNK_MAX,
                            min_sentences=L1_CHUNK_MIN_SENTENCES,
                            max_sentences=L1_CHUNK_MAX_SENTENCES,
                            break_percentile=SEMANTIC_BREAK_PERCENTILE,
                            overlap_sentences=CHUNK_OVERLAP_SENTENCES,
                            anchor_texts=anchor_texts,
                        )
                    except Exception as exc:
                        tqdm.write(f"  【语义切块回退】{filename} 第{chapter_no or '?'}章: {exc}")
                        chunk_entries = []
                else:
                    chunk_entries = []
                if not chunk_entries:
                    chunk_entries = _build_chunk_entries(
                        sentences,
                        min_len=L1_CHUNK_MIN,
                        max_len=L1_CHUNK_MAX,
                        min_sentences=L1_CHUNK_MIN_SENTENCES,
                        max_sentences=L1_CHUNK_MAX_SENTENCES,
                    )

            scene_entries: list[dict] = []
            total_chunks = len(chunk_entries)
            for order_idx, entry in enumerate(chunk_entries):
                chunk_text = entry["text"]
                is_paywall = (
                    not is_intro
                    and chapter_no == PAYWALL_CHAPTER
                    and order_idx >= total_chunks - PAYWALL_TAIL_CHUNKS
                )
                content_role = (
                    "intro" if is_intro
                    else ("paywall_candidate" if is_paywall else "chapter_scene")
                )
                scene_entries.append({
                    "legacy_chunk_id": f"{filename}::{sec['section_type']}::{chapter_no or 'intro'}::{order_idx}",
                    "text": chunk_text,
                    "sentence_start": entry["sentence_start"],
                    "sentence_end": entry["sentence_end"],
                    "sentence_count": entry["sentence_count"],
                    "content_role": content_role,
                    "is_paywall_candidate": is_paywall,
                    "legacy_semantic_tag": _tag_semantic(chunk_text, sec["section_type"]),
                })

            scene_labels = label_scene_chunks(
                source_name=filename,
                title=title,
                section_type=sec["section_type"],
                chapter_no=chapter_no,
                section_text=cleaned,
                scene_chunks=[{
                    "chunk_id": str(item["legacy_chunk_id"]),
                    "text": item["text"],
                    "sentence_start": item["sentence_start"],
                    "sentence_end": item["sentence_end"],
                    "sentence_count": item["sentence_count"],
                    "content_role": item["content_role"],
                    "is_paywall_candidate": item["is_paywall_candidate"],
                    "legacy_semantic_tag": item["legacy_semantic_tag"],
                } for item in scene_entries],
                model_name=model_name,
            ) if scene_entries else {}

            chapter_card_id = str(chapter_card.get("chapter_card_id", "")) if chapter_no_int > 0 else ""
            chapter_prefix = (
                f"ch{chapter_no_int:02d}"
                if chapter_no_int > 0 and chapter_occurrence <= 1
                else (f"ch{chapter_no_int:02d}x{chapter_occurrence:02d}" if chapter_no_int > 0 else "intro")
            )
            section_records: list[dict] = []

            for order_idx, entry in enumerate(scene_entries, 1):
                chunk_text = entry["text"]
                scene_chunk_id = f"{book_id}_{chapter_prefix}_l1_{order_idx:02d}"
                inherited = scene_labels.get(str(entry["legacy_chunk_id"]), {})
                semantic_tag = _tag_semantic(chunk_text, sec["section_type"])
                primary_outline_tag = str(inherited.get("primary_outline_tag", "chapter_outline"))
                story_phase_tag = str(inherited.get("story_phase_tag", "status_lock"))
                scene_function_tag = str(inherited.get("scene_function_tag", "status_confirmation"))
                semantic_focus_tags = [
                    str(tag).strip()
                    for tag in inherited.get("semantic_focus_tags", []) or []
                    if str(tag).strip()
                ][:2]
                scene_summary = str(inherited.get("scene_summary", "")).strip()
                matched_chapter_beat = str(inherited.get("matched_chapter_beat", ""))[:80]
                label_source = str(inherited.get("label_source", "scene_fallback"))
                label_confidence = float(inherited.get("confidence", 0.35) or 0.35)
                if is_intro:
                    story_phase_tag = ""
                    scene_function_tag = ""
                    semantic_focus_tags = []
                    matched_chapter_beat = ""
                narrative_function = _pick_narrative_function(
                    scene_function_tag,
                    str(chapter_card.get("chapter_function", "") or ""),
                    entry["content_role"],
                )
                conflict_types = detect_conflict_types(chunk_text, limit=4) or list((chapter_card or {}).get("conflict_type", []) or [])[:3]
                event_tags = _derive_event_tags(chunk_text, narrative_function, chapter_card)
                emotion_tags = _derive_emotion_tags(chunk_text, semantic_tag, chapter_card)
                reader_effect_tags = _derive_reader_effect_tags(chunk_text, chapter_card)
                pacing_tag = str(chapter_card.get("pacing", "") or "")
                dialogue_density = _derive_dialogue_density(chunk_text)
                style_tags = _derive_style_tags(semantic_focus_tags, dialogue_density)
                character_tags, dominant_character = _derive_character_tags(chunk_text, chapter_card, outline_book)
                action_density = _derive_action_density(chunk_text)
                if is_intro:
                    emotion_tags = []
                    reader_effect_tags = []
                    pacing_tag = ""
                    character_tags = []
                    dominant_character = ""
                relation_state = _derive_relation_state(chunk_text)
                body_reaction_tags = _derive_body_reaction_tags(chunk_text)
                action_pattern_tag = _derive_action_pattern_tag(
                    chunk_text,
                    scene_function_tag,
                    conflict_types,
                )
                action_view_text = _extract_action_view_text(chunk_text)
                action_strength_bucket, action_candidate = _derive_action_strength_bucket(
                    action_density,
                    body_reaction_tags,
                    action_pattern_tag,
                    action_view_text,
                )
                scene_tags = detect_scene_tags(chunk_text, limit=4) or list((chapter_card or {}).get("scene_list", []) or [])[:3]
                evidence_tags = detect_evidence_tags(chunk_text, limit=4) or list((chapter_card or {}).get("evidence_list", []) or [])[:3]
                hook_tags = list(dict.fromkeys((_HOOK_TAG_MAP.get(scene_function_tag, []) or []) + ([str(chapter_card.get("hook_type", "")).strip()] if str(chapter_card.get("hook_type", "")).strip() else [])))[:3]
                mapped_outline_events = _derive_mapped_outline_events(chunk_text, chapter_card)
                retrieval_text = _build_retrieval_text(
                    chunk_text=chunk_text,
                    scene_summary=scene_summary,
                    story_phase_tag=story_phase_tag,
                    scene_function_tag=scene_function_tag,
                    semantic_focus_tags=semantic_focus_tags,
                    matched_chapter_beat=matched_chapter_beat,
                )
                retrieval_text = "\n".join([
                    retrieval_text,
                    f"章节功能:{str(chapter_card.get('chapter_function', '') or '')}",
                    f"叙事功能:{narrative_function}",
                    f"事件:{_join_tags(event_tags)}",
                    f"冲突:{_join_tags(conflict_types)}",
                    f"情绪:{_join_tags(emotion_tags)}",
                    f"读者体验:{_join_tags(reader_effect_tags)}",
                    f"动作密度:{action_density}",
                    f"身体反应:{_join_tags(body_reaction_tags)}",
                    f"动作模式:{action_pattern_tag}",
                    f"动作视图:{action_view_text}",
                    f"场景:{_join_tags(scene_tags)}",
                    f"证据:{_join_tags(evidence_tags)}",
                    f"章节卡:{build_chapter_card_retrieval_text(chapter_card)[:260] if chapter_card else ''}",
                ]).strip()[:900]

                section_records.append({
                    "doc": chunk_text,
                    "id": f"c_{scene_chunk_id}",
                    "metadata": {
                    "record_type": "body_chunk",
                    "source": filename,
                    "title": title,
                    "book_id": book_id,
                    "chunk_id": scene_chunk_id,
                    "legacy_chunk_id": str(entry["legacy_chunk_id"]),
                    "chapter_no": chapter_no_int,
                    "chapter_title": sec["chapter_title"],
                    "chapter_card_id": chapter_card_id,
                    "mapped_chapter_card_id": chapter_card_id,
                    "section_type": sec["section_type"],
                    "section_index": sec_idx,
                    "chunk_level": "L1",
                    "chunk_level_legacy": "scene",
                    "parent_chunk_id": "",
                    "content_role": entry["content_role"],
                    "chunk_summary": scene_summary[:80],
                    "chunk_summary_short": scene_summary[:48],
                    "scene_summary": scene_summary[:80],
                    "event_tag_text": _join_tags(event_tags),
                    "narrative_function": narrative_function,
                    "conflict_type_text": _join_tags(conflict_types),
                    "emotion_tag_text": _join_tags(emotion_tags),
                    "reader_effect_tag_text": _join_tags(reader_effect_tags),
                    "pacing_tag": pacing_tag,
                    "style_tag_text": _join_tags(style_tags),
                    "action_density": action_density,
                    "body_reaction_tags_text": _join_tags(body_reaction_tags),
                    "action_pattern_tag": action_pattern_tag,
                    "action_view_text": action_view_text,
                    "action_strength_bucket": action_strength_bucket,
                    "action_candidate": bool(action_candidate),
                    "character_tag_text": _join_tags(character_tags),
                    "dominant_character": dominant_character[:24],
                    "relation_state_text": _join_tags(relation_state),
                    "scene_tag_text": _join_tags(scene_tags),
                    "time_state": _derive_time_state(chunk_text),
                    "dialogue_density": dialogue_density,
                    "evidence_tag_text": _join_tags(evidence_tags),
                    "hook_tag_text": _join_tags(hook_tags),
                    "mapped_outline_event_text": _join_tags(mapped_outline_events),
                    "vector_ready": True,
                    "quality_score": _derive_quality_score(chunk_text, label_confidence, "L1"),
                    "semantic_tag": semantic_tag,
                    "primary_outline_tag": primary_outline_tag,
                    "secondary_outline_tags_text": _join_tags(inherited.get("secondary_outline_tags")),
                    "story_phase_tag": story_phase_tag,
                    "scene_function_tag": scene_function_tag,
                    "semantic_focus_tags_text": _join_tags(semantic_focus_tags),
                    "matched_chapter_beat_index": 0 if is_intro else int(inherited.get("matched_chapter_beat_index", 0) or 0),
                    "matched_chapter_beat": matched_chapter_beat,
                    "label_confidence": label_confidence,
                    "label_source": label_source,
                    "label_evidence": str(inherited.get("evidence", ""))[:80],
                    "retrieval_text": retrieval_text[:650],
                    "retrieval_route": "scene",
                    "sentence_index": entry["sentence_start"],
                    "sentence_start": entry["sentence_start"],
                    "sentence_end": entry["sentence_end"],
                    "sentence_count": entry["sentence_count"],
                    "char_len": len(chunk_text),
                    "chapter_function": str(chapter_card.get("chapter_function", "") or "") if not is_intro else "",
                    "stage": str(chapter_card.get("stage", "") or "") if not is_intro else "",
                    "stage_index": int(chapter_card.get("stage_index", 0) or 0) if not is_intro else 0,
                    "article_emotion_text": _join_tags((chapter_card or {}).get("article_emotion", []) or []) if not is_intro else "",
                    "reader_emotion_text": _join_tags((chapter_card or {}).get("reader_emotion", []) or []) if not is_intro else "",
                    "hook_type": str(chapter_card.get("hook_type", "") or "") if not is_intro else "",
                    "hook_strength": str(chapter_card.get("hook_strength", "") or "") if not is_intro else "",
                    "prev_chunk_id": "",
                    "next_chunk_id": "",
                    },
                })

                style_snippets = _build_style_snippets(
                    source=filename,
                    title=title,
                    book_id=book_id,
                    parent_chunk_id=scene_chunk_id,
                    chapter_no=chapter_no_int,
                    chapter_title=sec["chapter_title"],
                    section_type=sec["section_type"],
                    content_role=entry["content_role"],
                    chunk_text=chunk_text,
                    semantic_tag=semantic_tag,
                    primary_outline_tag=primary_outline_tag,
                    scene_summary=scene_summary,
                    chapter_function=str(chapter_card.get("chapter_function", "") or "") if not is_intro else "",
                    narrative_function=narrative_function,
                    conflict_type_text=_join_tags(conflict_types),
                    emotion_tags=emotion_tags,
                    reader_effect_tags=reader_effect_tags,
                    pacing_tag=pacing_tag,
                    story_phase_tag=story_phase_tag,
                    scene_function_tag=scene_function_tag,
                    semantic_focus_tags=semantic_focus_tags,
                    matched_chapter_beat=matched_chapter_beat,
                    action_density=action_density,
                    body_reaction_tags=body_reaction_tags,
                    action_pattern_tag=action_pattern_tag,
                    action_view_text=action_view_text,
                    scene_tag_text=_join_tags(scene_tags),
                    evidence_tag_text=_join_tags(evidence_tags),
                    label_source=label_source,
                    label_confidence=label_confidence,
                    is_paywall_candidate=is_paywall,
                )
                section_records.extend(style_snippets)

            body_record_indices = [
                idx for idx, item in enumerate(section_records)
                if str((item.get("metadata") or {}).get("record_type", "") or "") == "body_chunk"
            ]
            for pos, idx in enumerate(body_record_indices):
                item = section_records[idx]
                prev_id = section_records[body_record_indices[pos - 1]]["metadata"]["chunk_id"] if pos > 0 else ""
                next_id = section_records[body_record_indices[pos + 1]]["metadata"]["chunk_id"] if pos + 1 < len(body_record_indices) else ""
                item["metadata"]["prev_chunk_id"] = prev_id
                item["metadata"]["next_chunk_id"] = next_id

            for item in section_records:
                meta = item.get("metadata") or {}
                if str(meta.get("record_type", "") or "") != "style_snippet":
                    continue
                meta["prev_chunk_id"] = ""
                meta["next_chunk_id"] = ""

            for item in section_records:
                meta = item["metadata"]
                documents.append(item["doc"])
                metadatas.append(meta)
                ids.append(item["id"])
                chunk_id += 1
                outline_tag_counts[str(meta.get("primary_outline_tag", "") or "")] = outline_tag_counts.get(str(meta.get("primary_outline_tag", "") or ""), 0) + 1
                legacy_tag_counts[str(meta.get("semantic_tag", "") or "Setting")] = legacy_tag_counts.get(str(meta.get("semantic_tag", "") or "Setting"), 0) + 1
                story_phase_counts[str(meta.get("story_phase_tag", "") or "")] = story_phase_counts.get(str(meta.get("story_phase_tag", "") or ""), 0) + 1
                scene_function_counts[str(meta.get("scene_function_tag", "") or "")] = scene_function_counts.get(str(meta.get("scene_function_tag", "") or ""), 0) + 1
                chunk_level_counts[str(meta.get("chunk_level", "") or "")] = chunk_level_counts.get(str(meta.get("chunk_level", "") or ""), 0) + 1
                narrative_function_counts[str(meta.get("narrative_function", "") or "")] = narrative_function_counts.get(str(meta.get("narrative_function", "") or ""), 0) + 1
                for focus_tag in str(meta.get("semantic_focus_tags_text", "") or "").split("|"):
                    if focus_tag.strip():
                        semantic_focus_counts[focus_tag.strip()] = semantic_focus_counts.get(focus_tag.strip(), 0) + 1
                label_source_counts[str(meta.get("label_source", "") or "")] = label_source_counts.get(str(meta.get("label_source", "") or ""), 0) + 1

        progress.set_postfix({"当前": filename[:12], "累计": chunk_id})
        if file_idx % 5 == 0:
            tqdm.write(f"  进度 {file_idx}/{len(all_files)}，累计 chunk={chunk_id}")
        flush_batch(force=True)

    flush_batch(force=True)

    print("\n" + "=" * 50)
    print(f"构建完成！文件={files_seen}  总条目={chunk_id}")
    print(f"数据库路径：{DB_DIR}")
    print(f"付费卡点：第{PAYWALL_CHAPTER}章末尾{PAYWALL_TAIL_CHUNKS}个scene")
    print("─" * 50)
    print("梗概对齐标签分布：")
    for tag in sorted(outline_tag_counts, key=lambda t: -outline_tag_counts[t]):
        print(f"  {tag:16s} {outline_tag_counts[tag]:>6d}")
    print("─" * 50)
    print("legacy semantic_tag 分布：")
    for tag in sorted(legacy_tag_counts, key=lambda t: -legacy_tag_counts[t]):
        print(f"  {tag:12s} {legacy_tag_counts[tag]:>6d}")
    print("─" * 50)
    print("story_phase_tag 分布：")
    for tag in sorted(story_phase_counts, key=lambda t: -story_phase_counts[t]):
        print(f"  {tag:18s} {story_phase_counts[tag]:>6d}")
    print("─" * 50)
    print("scene_function_tag 分布：")
    for tag in sorted(scene_function_counts, key=lambda t: -scene_function_counts[t]):
        print(f"  {tag:20s} {scene_function_counts[tag]:>6d}")
    print("─" * 50)
    print("semantic_focus_tag 分布：")
    for tag in sorted(semantic_focus_counts, key=lambda t: -semantic_focus_counts[t]):
        print(f"  {tag:18s} {semantic_focus_counts[tag]:>6d}")
    print("─" * 50)
    print("chunk_level 分布：")
    for tag in sorted(chunk_level_counts, key=lambda t: -chunk_level_counts[t]):
        print(f"  {tag:18s} {chunk_level_counts[tag]:>6d}")
    print("─" * 50)
    print("narrative_function 分布：")
    for tag in sorted(narrative_function_counts, key=lambda t: -narrative_function_counts[t]):
        print(f"  {tag:18s} {narrative_function_counts[tag]:>6d}")
    print("─" * 50)
    print("标签来源分布：")
    for tag in sorted(label_source_counts, key=lambda t: -label_source_counts[t]):
        print(f"  {tag:18s} {label_source_counts[tag]:>6d}")
    print("=" * 50)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="片段库构建脚本 v25（L1 scene + retrieval labels + beat align）")
    parser.add_argument("--model", default=DEFAULT_LABEL_MODEL, help="用于 chunk 标注的模型名；当前仅支持 volc")
    parser.add_argument("--limit", type=int, default=0, help="仅处理前 N 篇小说，0 为全部")
    parser.add_argument("--split-mode", default=CHUNK_SPLIT_MODE, choices=["semantic", "rule"], help="章节内切块模式")
    args = parser.parse_args()
    CHUNK_SPLIT_MODE = str(args.split_mode or CHUNK_SPLIT_MODE).strip().lower() or CHUNK_SPLIT_MODE
    build_vector_db(model_name=args.model, limit=args.limit)
