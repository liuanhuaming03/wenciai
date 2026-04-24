#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import seaborn as sns
from matplotlib import pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from sklearn.decomposition import PCA
from sklearn.neighbors import KernelDensity
from sklearn.preprocessing import StandardScaler

try:
    import jieba
except ImportError:  # pragma: no cover - fallback for environments without jieba
    jieba = None


FEATURES = [
    "P01_sentence_avg_len",
    "P02_paragraph_len_std",
    "P03_para_sentence_std",
    "P04_monologue_ratio",
    "P05_redup_density",
    "P06_pos_emotion_density",
    "P07_neg_emotion_density",
    "P08_top10_repeat_ratio",
    "P09_first_person_density",
    "P10_strong_verb_density",
    "P11_exclaim_ratio",
    "P12_question_ratio",
    "P13_chapter_rhythm_std",
    "I1_fact_anchor_density",
    "I2_action_inertia_ratio",
    "I3_narrative_turn_density",
    "I4_plot_progress_density",
    "S01_opening_hook_strength",
    "S02_ending_hook_strength",
    "S03_suppress_counter_density",
    "A01_dialogue_tag_density",
    "A04_uplift_density",
]


POS_WORDS = [
    "开心", "高兴", "幸福", "满足", "轻松", "激动", "欣慰", "振奋", "痛快", "兴奋",
    "温暖", "希望", "喜欢", "爱", "安心", "圆满", "明亮", "甜", "笑", "爽",
    "飒", "赢", "值了", "解气", "扬眉吐气", "出了口气", "报仇", "翻身", "大仇得报", "爽透了",
]
NEG_WORDS = [
    "愤怒", "崩溃", "绝望", "痛苦", "难过", "悲伤", "紧张", "恐惧", "害怕", "憋屈",
    "委屈", "慌", "恨", "哭", "冷", "压抑", "窒息", "绝望", "孤独", "烦",
    "心寒", "寒了心", "被背刺", "被耍了", "虐", "难熬", "熬不住", "刀子",
]
STRONG_VERBS = [
    "反将", "反手", "怼", "怼回", "当众", "揭穿", "戳穿", "拆穿",
    "推开", "甩开", "夺过", "拦住", "扯住", "滚", "给我滚", "不配", "凭什么",
]
MONOLOGUE_HINTS = [
    "我想", "我觉得", "我知道", "我明白", "我以为", "我清楚", "我懂",
    "我看穿", "我猜到", "我预感", "我感觉",
    "心里", "心想", "一阵", "一股", "涌上", "堵得慌", "说不出", "说不清",
    "忍住", "忍着", "忍下", "咬牙", "憋着", "压着", "忍耐",
    "果然", "原来他", "原来她", "原来是",
    "我害怕", "我不敢", "危险",
]

NEGATION_WORDS = ["不是", "并非", "从没", "根本没", "从来没", "一分没", "绝不", "从未", "根本不"]
REVEAL_HINTS = ["发现", "知道", "原来", "显示", "记录", "曝光", "揭开", "才知道", "查出", "得知", "竟然", "没想到", "才发现", "这才", "看见", "竟是"]
CN_UNITS = ["个", "次", "年", "月", "天", "小时", "分钟", "万", "亿", "元", "块", "斤", "米", "页", "条", "份", "张", "章", "套", "%", "％", "回", "层"]
TITLE_ORG_HINTS = ["总裁", "法院", "警察", "合同", "账户", "律师", "股权", "银行", "公司", "财务", "遗嘱", "医院", "亲子鉴定"]
ACTION_HINTS = [
    "走", "站", "坐", "拿", "放", "转", "躺", "起", "进", "出",
    "打开", "关上", "拉开", "推开", "回到", "看了看", "走进", "走出",
    "停下", "转身", "低头", "抬头", "闭上", "睁开", "伸手", "缩回",
    "换上", "脱下", "拉上", "推进", "走向", "靠近",
]
CAUSAL_HINTS = ["因为", "所以", "于是"]
TURN_PATTERNS = [
    "但是", "但", "然而", "却", "哪知", "不料", "岂料", "反而", "偏偏", "竟然", "竟",
    "忽然", "突然", "猛地", "蓦地", "骤然", "倏地", "猛然",
    "其实", "原来", "没想到", "竟是", "不曾想", "哪料", "却是",
]
TURN_EXCLUDES = ["然后", "接着", "于是", "然后就", "只是", "不过", "况且"]
FIRST_PERSON = ["我", "我的", "我们", "我自己"]
PLOT_VERBS = [
    "揭穿", "揭露", "质问", "对峙", "怒斥", "反击", "还击", "反手",
    "答应", "拒绝", "离开", "回来", "放弃", "决定", "承认", "否认",
    "表白", "分手", "和好", "原谅", "背叛", "报复", "出轨被发现",
    "发现", "知道了", "看穿", "识破", "揭开", "曝光", "说出了", "承认了",
]
SCENE_JUMP = [
    "第二天", "下午", "当晚", "同一时间", "与此同时", "三天后", "一周后",
    "那天", "回到", "一个月后", "半年后", "另一边",
]
STRONG_EMOTION = ["震惊", "愤怒", "崩溃", "心跳", "愣住", "颤抖", "说不出话", "哭了", "笑了", "沉默", "呆住"]
CORE_HOOK_WORDS = [
    "奖金", "工资", "股权", "账户", "合同", "到账", "被扣", "只剩",
    "出轨", "背叛", "白月光", "前任", "离婚", "分手",
    "照片", "视频", "录音", "截图", "转账",
    "竟然是", "原来是", "才知道",
]
HOOK_END = [
    "其实", "原来", "没想到", "竟然是", "才知道",
    "才是开始", "这只是开始", "还有", "不止这些",
    "回来了", "出现了", "看见了他", "看见了她",
    "等着瞧", "我记住了", "这笔账", "总有一天",
    "但他不知道", "但她不知道", "我没有告诉他",
]
SUMMARY_END = [
    "就这样", "从此以后", "这件事就这样过去了",
    "未来虽然", "但她知道", "总会", "一切都会",
]
SUPPRESS = ["羞辱", "嘲讽", "嘲笑", "讽刺", "当众", "出丑", "被逼", "克扣", "陷害", "算计", "滚", "废物", "不配", "没用", "背刺", "背叛", "被骂"]
COUNTER = ["反将", "反手", "怼", "怼回", "当众", "揭穿", "戳穿", "拆穿", "反击", "反驳", "当场", "当众打脸"]
DIALOGUE_TAGS = [
    "轻声道", "轻声说", "低声道", "低声说", "淡淡道", "淡淡说",
    "小声道", "淡道", "淡声道", "微笑着说", "冷冷地说", "平静地说", "缓缓说道",
    "皱眉道", "叹气道", "苦笑道", "冷笑道", "挑眉道", "不动声色道", "漫不经心道", "轻描淡写道",
]
UPLIFT_PATTERNS = [
    r"未来虽然.{0,10}但[她他我]",
    r"这一刻.{0,15}(?:终于|才|真正)(?:明白|懂得|知道|感受到)",
    r"从(?:此|这一刻|今往后|现在开始).{0,15}(?:决定|选择|明白|知道)",
    r"(?:尽管|虽然).{0,20}但[她他我]相信",
    r"就这样.{0,20}(?:过去了|结束了|开始了)",
    r"她知道.{0,15}(?:一切|未来|前路|生活)",
    r"总(?:会|算|归).{0,15}(?:好的|过去|结束|来临)",
    r"一切(?:都|总)会.{0,10}(?:好|过去|结束)",
    r"(?:从今以后|往后余生).{0,15}",
    r"这件事.{0,10}就这样(?:过去|结束|翻篇)",
    r"不管(?:怎样|如何|未来).{0,20}(?:她|他|我)(?:都|总)",
    r"(?:充满|满怀)(?:希望|期待|勇气)",
    r"人生.{0,10}(?:总是|就是|本来就)",
    r"(?:重新出发|重新开始|重新站起)",
]
CN_NUM_PATTERN = r"[零一二三四五六七八九十百千万亿两\d]+"
CHAPTER_PATTERNS = [
    re.compile(r"^第\s*[零一二三四五六七八九十百千万两\d]+\s*章(?:\s*[：:·、.\-].*)?$"),
    re.compile(r"^chapter\s*[0-9ivxlc]+\b.*$", re.IGNORECASE),
    re.compile(r"^\s*[0-9]{1,3}\s*$"),
    re.compile(r"^[零一二三四五六七八九十百千万两\d]+\s*[、.．]\s*.+$"),
]


def clean_text(text: str) -> str:
    text = text.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
    return text


def split_sentence_units(text: str) -> List[str]:
    pieces = re.findall(r"[^。！？!?；;\n]+[。！？!?；;]?", text)
    return [p.strip() for p in pieces if p and p.strip()]


def split_sentences(text: str) -> List[str]:
    return [re.sub(r"[。！？!?；;]+$", "", s).strip() for s in split_sentence_units(text) if s.strip()]


def split_paragraphs(text: str) -> List[str]:
    return [p.strip() for p in text.split("\n") if p.strip()]


def char_count(text: str) -> int:
    return len(re.sub(r"\s+", "", text))


def count_redup(text: str) -> int:
    aa = len(re.findall(r"([\u4e00-\u9fff])\1", text))
    abb = len(re.findall(r"[\u4e00-\u9fff]([\u4e00-\u9fff])\1", text))
    return aa + abb


def count_word_hits(text: str, lexicon: List[str]) -> int:
    return sum(text.count(w) for w in lexicon)


def tokenize(text: str) -> List[str]:
    if jieba is not None:
        return [w.strip() for w in jieba.cut(text) if w.strip()]
    return re.findall(r"[\u4e00-\u9fff]+|[A-Za-z0-9]+", text)


def strip_dialogue_blocks(text: str) -> str:
    return re.sub(r"[“\"「『][^”\"」』]*[”\"」』]", "", text, flags=re.DOTALL)


def is_chapter_heading(line: str) -> bool:
    stripped = line.strip()
    if not stripped or len(stripped) > 40:
        return False
    return any(p.match(stripped) for p in CHAPTER_PATTERNS)


def extract_chapter_bodies(text: str) -> List[str]:
    lines = text.splitlines()
    heading_idx = [i for i, line in enumerate(lines) if is_chapter_heading(line)]
    bodies: List[str] = []
    if len(heading_idx) >= 2:
        for pos, start in enumerate(heading_idx):
            end = heading_idx[pos + 1] if pos + 1 < len(heading_idx) else len(lines)
            body = "\n".join(lines[start + 1 : end]).strip()
            if char_count(body) >= 80:
                bodies.append(body)
    return bodies


def get_chapter_like_units(text: str) -> List[str]:
    chapters = extract_chapter_bodies(text)
    if chapters:
        return chapters
    paras = [p for p in split_paragraphs(text) if char_count(p) >= 5]
    groups = [paras[i : i + 10] for i in range(0, len(paras), 10)]
    return ["\n".join(g) for g in groups if g]


def sentence_fact_score(sent: str) -> int:
    s = sent.strip()
    if not s:
        return 0
    number_unit_re = re.compile(rf"{CN_NUM_PATTERN}(?:{'|'.join(re.escape(u) for u in CN_UNITS)})")
    concrete_fact_re = re.compile(rf"{CN_NUM_PATTERN}(?:万|元|年|月|日|套|次|回|个|层)")
    has_fact = bool(number_unit_re.search(s)) or any(w in s for w in TITLE_ORG_HINTS)
    has_reveal = any(w in s for w in REVEAL_HINTS)
    has_negation = any(w in s for w in NEGATION_WORDS)
    has_concrete = bool(concrete_fact_re.search(s)) or any(w in s for w in ["合同", "股权", "账户", "遗嘱", "协议", "债务"])
    return int((has_fact and has_reveal) or (has_negation and has_concrete))


def compute_i1_fact_anchor_density(text: str) -> float:
    pure_len = max(1, char_count(text))
    total = sum(sentence_fact_score(s) for s in split_sentences(text))
    return float(total / pure_len * 100.0)


def is_inert_sentence(sent: str) -> bool:
    s = sent.strip()
    if not s:
        return False
    if not any(w in s for w in ACTION_HINTS):
        return False
    if any(w in s for w in POS_WORDS + NEG_WORDS):
        return False
    if re.search(CN_NUM_PATTERN, s):
        return False
    if any(ch in s for ch in ['"', "“", "”", "「", "」", "『", "』"]):
        return False
    if any(w in s for w in REVEAL_HINTS):
        return False
    if any(w in s for w in CAUSAL_HINTS):
        return False
    return True


def compute_i2_action_inertia_ratio(text: str) -> float:
    paras = split_paragraphs(text)
    inert_count = 0
    for para in paras:
        total_chars = char_count(para)
        if total_chars < 10 or total_chars > 250:
            continue
        action_hits = sum(1 for w in ACTION_HINTS if w in para)
        has_push = any(w in para for w in (
            ["心", "泪", "哭", "笑", "气", "怒", "怕", "爱", "恨", "喜"]
            + ["但", "却", "然而", "没想到", "原来", "突然", "忽然"]
            + ["发现", "知道", "竟然", "才", "看见"]
        ))
        has_dialogue = bool(re.search(r'[「」『"“”：:]', para))
        if action_hits >= 2 and not has_push and not has_dialogue:
            inert_count += 1
    return float(inert_count / max(1, len(paras)))


def compute_i3_narrative_turn_density(text: str) -> float:
    chapters = get_chapter_like_units(text)
    if not chapters:
        return 0.0
    chapters_with_turn = 0
    for ch in chapters:
        words = tokenize(ch)
        hits = sum(1 for w in words if w in TURN_PATTERNS)
        exclude_hits = sum(1 for w in words if w in TURN_EXCLUDES)
        if hits - exclude_hits > 0:
            chapters_with_turn += 1
    return float(chapters_with_turn / max(1, len(chapters)))


def has_reveal_emotion_combo(para: str) -> bool:
    sents = split_sentences(para)
    for idx, sent in enumerate(sents):
        if any(w in sent for w in REVEAL_HINTS):
            window = sents[idx + 1 : idx + 4]
            if any(any(e in follow for e in STRONG_EMOTION) for follow in window):
                return True
    return False


def compute_i4_plot_progress_density(text: str) -> float:
    pure_len = max(1, char_count(text))
    sentences = split_sentences(text)
    paras = split_paragraphs(text)
    p_hits = sum(1 for s in sentences if any(v in s for v in PLOT_VERBS))
    q_hits = sum(text.count(w) for w in SCENE_JUMP)
    s_hits = sum(1 for p in paras if has_reveal_emotion_combo(p))
    return float((p_hits + q_hits + s_hits) / pure_len * 100.0)


def compute_s01_opening_hook_strength(text: str) -> float:
    opening_100 = text[:100]
    hits_100 = sum(1 for w in CORE_HOOK_WORDS if w in opening_100)
    if hits_100 == 0:
        return 0.2
    if hits_100 == 1:
        return 0.8
    return 0.3


def score_ending(ending_text: str) -> int:
    hook_hits = sum(1 for s in HOOK_END if s in ending_text)
    summary_penalty = sum(1 for s in SUMMARY_END if s in ending_text)
    return max(0, hook_hits - summary_penalty * 2)


def compute_s02_ending_hook_strength(text: str) -> float:
    chapters = get_chapter_like_units(text)
    if not chapters:
        return 0.0
    scores = []
    for ch in chapters:
        paras = split_paragraphs(ch)
        ending_text = "".join(paras[-3:]) if paras else ch[-180:]
        scores.append(score_ending(ending_text))
    return float(np.mean(scores)) if scores else 0.0


def compute_s03_suppress_counter_density(text: str) -> float:
    paras = split_paragraphs(text)
    cycles = 0
    for idx, para in enumerate(paras):
        if any(w in para for w in SUPPRESS):
            window = paras[idx + 1 : idx + 6]
            for later in window:
                if re.search(r'[「」『"“”]', later) and char_count(later) <= 20:
                    cycles += 1
                    break
    return float(cycles / max(len(paras), 1))


def compute_a01_dialogue_tag_density(text: str) -> float:
    paras = split_paragraphs(text)
    dialogue_paras = [p for p in paras if re.search(r'[「」『"“”]', p)]
    if not dialogue_paras:
        return 0.0
    tag_paras = [p for p in dialogue_paras if any(t in p for t in DIALOGUE_TAGS)]
    return float(len(tag_paras) / len(dialogue_paras))


def compute_a04_uplift_density(text: str) -> float:
    return float(sum(len(re.findall(p, text)) for p in UPLIFT_PATTERNS) / max(char_count(text) / 1000.0, 1.0))


def parse_outline_characters(outline_text: str) -> List[str]:
    names = []
    section_match = re.search(r"【六、人物小传】(.*?)【七、小说大纲】", outline_text, re.DOTALL)
    if not section_match:
        return names
    section = section_match.group(1)
    # lines like （宋知予） or (宋知予)
    for m in re.finditer(r"[（(]([^\n（）()]{1,12})[)）]", section):
        name = m.group(1).strip()
        if name and name != "无":
            # keep main chinese prefix before slash or punctuation
            name = re.split(r"[/、，,：: ]", name)[0]
            if 1 < len(name) <= 6 and re.fullmatch(r"[\u4e00-\u9fffA-Za-z]+", name):
                names.append(name)
    # deduplicate preserve order
    out = []
    seen = set()
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def build_character_map(outline_dirs: List[Path]) -> Dict[str, List[str]]:
    mapping: Dict[str, List[str]] = {}
    for outline_dir in outline_dirs:
        for p in sorted(outline_dir.glob("*.txt")):
            txt = p.read_text(encoding="utf-8", errors="ignore")
            chars = parse_outline_characters(txt)
            mapping[p.name] = chars
            idx = extract_id_prefix(p.name)
            if idx and idx not in mapping:
                mapping[idx] = chars
    return mapping


def extract_id_prefix(filename: str) -> str:
    m = re.match(r"^(\d{3})_", filename)
    return m.group(1) if m else ""


@dataclass
class FeatureRow:
    group: str
    file_name: str
    file_path: str
    values: Dict[str, float]


def extract_features(text: str, characters: List[str]) -> Dict[str, float]:
    text = clean_text(text)
    pure_len = max(1, char_count(text))
    sentence_units = split_sentence_units(text)
    sents = split_sentences(text)
    paras = split_paragraphs(text)
    sent_count = max(1, len(sents))
    valid_paras = [p for p in paras if char_count(p) >= 5]

    p01 = pure_len / sent_count
    para_lens = [char_count(p) for p in valid_paras] if valid_paras else [0]
    p02 = float(np.std(para_lens))
    para_sent_counts = [len(split_sentences(p)) for p in valid_paras] if valid_paras else [0]
    p03 = float(np.std(para_sent_counts))
    monologue_hits = sum(1 for s in sents if any(h in s for h in MONOLOGUE_HINTS))
    p04 = monologue_hits / sent_count
    p05 = count_redup(text) / pure_len
    p06 = count_word_hits(text, POS_WORDS) / pure_len
    p07 = count_word_hits(text, NEG_WORDS) / pure_len
    chars = re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", text)
    if chars:
        vc = pd.Series(chars).value_counts()
        p08_char = float(vc.head(10).sum()) / len(chars)
    else:
        p08_char = 0.0
    words = [w for w in tokenize(text) if len(w) >= 2]
    if words:
        wc = pd.Series(words).value_counts()
        p08_word = float(wc.head(10).sum()) / len(words)
    else:
        p08_word = 0.0
    p08 = max(p08_char, p08_word)
    non_dialogue_text = strip_dialogue_blocks(text)
    fp_count = sum(non_dialogue_text.count(w) for w in FIRST_PERSON)
    p09 = fp_count / pure_len
    chapters = get_chapter_like_units(text)
    if len(chapters) >= 2:
        lens = [char_count(c) for c in chapters]
        p13 = float(np.std(lens))
    else:
        p13 = 0.0
    if len(chapters) >= 2:
        densities = []
        for ch in chapters:
            hits = sum(ch.count(w) for w in COUNTER)
            densities.append(hits / max(char_count(ch), 1) * 1000.0)
        p10 = float(statistics.stdev(densities)) if len(densities) >= 2 else 0.0
    else:
        p10 = 0.0
    exclaim = sum(1 for s in sentence_units if s.rstrip()[-1:] in ["！", "!"])
    question = sum(1 for s in sentence_units if s.rstrip()[-1:] in ["？", "?"])
    p11 = exclaim / max(1, len(sentence_units))
    p12 = question / max(1, len(sentence_units))
    i1 = compute_i1_fact_anchor_density(text)
    i2 = compute_i2_action_inertia_ratio(text)
    i3 = compute_i3_narrative_turn_density(text)
    i4 = compute_i4_plot_progress_density(text)
    s01 = compute_s01_opening_hook_strength(text)
    s02 = compute_s02_ending_hook_strength(text)
    s03 = compute_s03_suppress_counter_density(text)
    a01 = compute_a01_dialogue_tag_density(text)
    a04 = compute_a04_uplift_density(text)

    return {
        "P01_sentence_avg_len": float(p01),
        "P02_paragraph_len_std": float(p02),
        "P03_para_sentence_std": float(p03),
        "P04_monologue_ratio": float(p04),
        "P05_redup_density": float(p05),
        "P06_pos_emotion_density": float(p06),
        "P07_neg_emotion_density": float(p07),
        "P08_top10_repeat_ratio": float(p08),
        "P09_first_person_density": float(p09),
        "P10_strong_verb_density": float(p10),
        "P11_exclaim_ratio": float(p11),
        "P12_question_ratio": float(p12),
        "P13_chapter_rhythm_std": float(p13),
        "I1_fact_anchor_density": float(i1),
        "I2_action_inertia_ratio": float(i2),
        "I3_narrative_turn_density": float(i3),
        "I4_plot_progress_density": float(i4),
        "S01_opening_hook_strength": float(s01),
        "S02_ending_hook_strength": float(s02),
        "S03_suppress_counter_density": float(s03),
        "A01_dialogue_tag_density": float(a01),
        "A04_uplift_density": float(a04),
    }


def load_generation_lookup(generation_index_path: Optional[Path]) -> Dict[str, str]:
    if generation_index_path is None or not generation_index_path.exists():
        return {}
    if generation_index_path.suffix.lower() == ".csv":
        df = pd.read_csv(generation_index_path)
    else:
        df = pd.read_excel(generation_index_path)
    lookup = {}
    for _, row in df.iterrows():
        gf = str(row.get("generated_filename", "")).strip()
        of = str(row.get("outline_filename", "")).strip()
        if gf and of:
            lookup[gf] = of
    return lookup


def extract_group_features(
    txt_files: List[Path],
    group: str,
    character_map: Dict[str, List[str]],
    generation_lookup: Optional[Dict[str, str]] = None,
) -> pd.DataFrame:
    rows = []
    for p in txt_files:
        text = p.read_text(encoding="utf-8", errors="ignore")
        chars: List[str] = []
        if group == "ai_generated":
            outline_name = (generation_lookup or {}).get(p.name, "")
            if outline_name:
                chars = character_map.get(outline_name, [])
                if not chars:
                    idx = extract_id_prefix(outline_name)
                    chars = character_map.get(idx, [])
        else:
            idx = extract_id_prefix(p.name)
            chars = character_map.get(p.name, []) or character_map.get(idx, [])
        vals = extract_features(text, chars)
        row = {"group": group, "file_name": p.name, "file_path": str(p.resolve())}
        row.update(vals)
        rows.append(row)
    return pd.DataFrame(rows)


def calc_reference_stats(df_best: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    stat_rows = []
    kde_rows = []
    for f in FEATURES:
        arr = df_best[f].astype(float).values
        mu = float(np.mean(arr))
        sigma = float(np.std(arr))
        p10, p25, p50, p75, p90 = np.percentile(arr, [10, 25, 50, 75, 90]).tolist()
        stat_rows.append(
            {
                "feature": f,
                "mean": mu,
                "std": sigma,
                "p10": p10,
                "p25": p25,
                "p50": p50,
                "p75": p75,
                "p90": p90,
            }
        )

        # KDE samples
        arr2 = arr.reshape(-1, 1)
        sd = np.std(arr) if np.std(arr) > 0 else 1e-6
        bw = max(1e-6, 1.06 * sd * (len(arr) ** (-1 / 5)))
        kde = KernelDensity(kernel="gaussian", bandwidth=bw).fit(arr2)
        grid = np.linspace(float(np.min(arr)), float(np.max(arr)), 128).reshape(-1, 1)
        log_density = kde.score_samples(grid)
        dens = np.exp(log_density)
        for x, y in zip(grid.flatten().tolist(), dens.tolist()):
            kde_rows.append({"feature": f, "x": x, "density": float(y), "bandwidth": bw})
    return pd.DataFrame(stat_rows), pd.DataFrame(kde_rows)


def save_eda_boxplots(df_all: pd.DataFrame, out_pdf: Path) -> None:
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    with PdfPages(out_pdf) as pdf:
        for f in FEATURES:
            fig, ax = plt.subplots(figsize=(8, 4))
            sns.boxplot(data=df_all, x="group", y=f, ax=ax)
            ax.set_title(f"{f}: bestseller vs ai_generated")
            ax.grid(alpha=0.2)
            fig.tight_layout()
            pdf.savefig(fig)
            plt.close(fig)


def save_corr_heatmaps(df_best: pd.DataFrame, df_ai: pd.DataFrame, out_png: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(18, 7))
    sns.heatmap(df_best[FEATURES].corr(), cmap="coolwarm", center=0, ax=axes[0])
    axes[0].set_title("Bestseller Correlation Matrix")
    sns.heatmap(df_ai[FEATURES].corr(), cmap="coolwarm", center=0, ax=axes[1])
    axes[1].set_title("AI Generated Correlation Matrix")
    fig.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=180)
    plt.close(fig)


def save_pca_plot(df_all: pd.DataFrame, out_png: Path) -> None:
    x = df_all[FEATURES].astype(float).values
    scaler = StandardScaler()
    xz = scaler.fit_transform(x)
    pca = PCA(n_components=2, random_state=42)
    pcs = pca.fit_transform(xz)
    plot_df = pd.DataFrame(
        {
            "PC1": pcs[:, 0],
            "PC2": pcs[:, 1],
            "group": df_all["group"].values,
        }
    )
    fig, ax = plt.subplots(figsize=(8, 6))
    sns.scatterplot(data=plot_df, x="PC1", y="PC2", hue="group", alpha=0.7, ax=ax)
    ax.set_title(
        f"PCA Scatter (PC1 {pca.explained_variance_ratio_[0]*100:.1f}% / PC2 {pca.explained_variance_ratio_[1]*100:.1f}%)"
    )
    ax.grid(alpha=0.2)
    fig.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=180)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase1 bestseller reference builder (rule features v4)")
    parser.add_argument("--bestseller-dir", default="data/novels/model_romantic_novels_best_sellers")
    parser.add_argument("--ai-part1-dir", default="outputs/phase0_5/generated_novels/part1")
    parser.add_argument("--ai-part2-dir", default="outputs/phase0_5/generated_novels/part2")
    parser.add_argument("--outline-dir", default="data/outline/part1_qc_passed")
    parser.add_argument("--outline-dir-part2", default="data/outline/part2_qc_passed")
    parser.add_argument("--generation-index", default="data/generation_index.xlsx")
    parser.add_argument("--output-dir", default="outputs/phase1")
    args = parser.parse_args()

    bestseller_dir = Path(args.bestseller_dir).resolve()
    ai_part1_dir = Path(args.ai_part1_dir).resolve()
    ai_part2_dir = Path(args.ai_part2_dir).resolve()
    outline_dir = Path(args.outline_dir).resolve()
    outline_dir_part2 = Path(args.outline_dir_part2).resolve()
    generation_index = Path(args.generation_index).resolve()
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    best_files = sorted(bestseller_dir.glob("*.txt"))
    ai_files = sorted(ai_part1_dir.glob("*.txt")) + sorted(ai_part2_dir.glob("*.txt"))
    if not best_files:
        raise RuntimeError(f"未找到爆款小说: {bestseller_dir}")
    if not ai_files:
        raise RuntimeError(f"未找到AI生成小说: {ai_part1_dir} / {ai_part2_dir}")

    character_map = build_character_map([outline_dir, outline_dir_part2])
    generation_lookup = load_generation_lookup(generation_index)
    df_best = extract_group_features(best_files, "bestseller", character_map)
    df_ai = extract_group_features(ai_files, "ai_generated", character_map, generation_lookup)
    df_all = pd.concat([df_best, df_ai], ignore_index=True)

    # Reference stats from bestseller only
    ref_stats, kde_stats = calc_reference_stats(df_best)
    corr_best = df_best[FEATURES].corr()
    corr_ai = df_ai[FEATURES].corr()

    # Save data tables
    df_best.to_csv(out_dir / "features_bestseller.csv", index=False, encoding="utf-8-sig")
    df_ai.to_csv(out_dir / "features_ai_generated.csv", index=False, encoding="utf-8-sig")
    df_all.to_csv(out_dir / "features_all.csv", index=False, encoding="utf-8-sig")
    ref_stats.to_csv(out_dir / "reference_stats.csv", index=False, encoding="utf-8-sig")
    kde_stats.to_csv(out_dir / "reference_kde_samples.csv", index=False, encoding="utf-8-sig")
    corr_best.to_csv(out_dir / "corr_bestseller.csv", encoding="utf-8-sig")
    corr_ai.to_csv(out_dir / "corr_ai_generated.csv", encoding="utf-8-sig")

    # Save JSON (for downstream scorer use)
    ref_json = {
        "features": FEATURES,
        "bestseller_count": int(len(df_best)),
        "ai_generated_count": int(len(df_ai)),
        "stats": ref_stats.to_dict(orient="records"),
    }
    (out_dir / "reference_stats.json").write_text(
        json.dumps(ref_json, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # EDA outputs
    sns.set_theme(style="whitegrid")
    save_eda_boxplots(df_all, out_dir / "eda_boxplots.pdf")
    save_corr_heatmaps(df_best, df_ai, out_dir / "eda_corr_heatmaps.png")
    save_pca_plot(df_all, out_dir / "eda_pca_scatter.png")

    # Summary report
    summary = [
        "Phase 1 参照系构建报告（规则特征 v2）",
        "====================================",
        "",
        f"- 爆款样本数: {len(df_best)}",
        f"- AI样本数: {len(df_ai)}",
        f"- 特征维度数: {len(FEATURES)}",
        "",
        "主要输出：",
        f"- {out_dir / 'reference_stats.csv'}",
        f"- {out_dir / 'reference_stats.json'}",
        f"- {out_dir / 'reference_kde_samples.csv'}",
        f"- {out_dir / 'corr_bestseller.csv'}",
        f"- {out_dir / 'corr_ai_generated.csv'}",
        f"- {out_dir / 'eda_boxplots.pdf'}",
        f"- {out_dir / 'eda_corr_heatmaps.png'}",
        f"- {out_dir / 'eda_pca_scatter.png'}",
        "",
        "说明：",
        "- 本次完成规则特征层（含 I1/I2/I3 新信息密度指标）。",
        "- L01-L05（LLM辅助特征）未纳入本轮批量，建议在接口配额稳定后补跑。",
    ]
    (out_dir / "phase1_summary.txt").write_text("\n".join(summary) + "\n", encoding="utf-8")

    print("Phase1 done.")
    print(f"bestseller={len(df_best)} ai_generated={len(df_ai)} features={len(FEATURES)}")
    print(f"output={out_dir}")


if __name__ == "__main__":
    main()
