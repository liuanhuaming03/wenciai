#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
novel_splitter1.0.py

爆款短篇小说拆解工具（纯命令行版）

使用方式：
1. 传入文件路径
   python3 novel_splitter1.0.py input.txt --output result.txt

2. 管道输入
   cat input.txt | python3 novel_splitter1.0.py --output result.txt
"""

from __future__ import annotations

import argparse
import datetime as dt
import collections
import json
import math
import os
import pickle
import re
import socket
import ssl
import sys
import textwrap
import time
import urllib.parse
import urllib.error
import urllib.request
import zipfile
from contextvars import ContextVar
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional
import xml.etree.ElementTree as ET

try:
    from tqdm import tqdm

    HAS_TQDM = True
except ImportError:
    HAS_TQDM = False

try:
    from openai import OpenAI

    HAS_OPENAI = True
except ImportError:
    HAS_OPENAI = False


VOLCENGINE_API_KEY = os.getenv("VOLCENGINE_API_KEY", "")
VOLCENGINE_BASE_URL = os.getenv("VOLCENGINE_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3/responses")
VOLCENGINE_MODEL = os.getenv("VOLCENGINE_MODEL", "deepseek-v3-2-251201")

DEFAULT_MODEL = os.getenv("NOVEL_SPLIT_MODEL", VOLCENGINE_MODEL)
DEFAULT_BASE_URL = os.getenv("NOVEL_SPLIT_BASE_URL", VOLCENGINE_BASE_URL)
DEFAULT_API_KEY = os.getenv("NOVEL_SPLIT_API_KEY", VOLCENGINE_API_KEY)
DEFAULT_SKIP_SSL_VERIFY = os.getenv("NOVEL_SPLIT_SKIP_SSL_VERIFY", "1") == "1"
PROJECT_ROOT = Path(__file__).resolve().parent
INPUT_DIR = PROJECT_ROOT / "input"
OUTPUT_DIR = PROJECT_ROOT / "output"
HOOK_TAGS_PATH = PROJECT_ROOT / "hook_tags_library" / "hook_tags.json"
HOOK_TAG_EMBEDDINGS_PATH = PROJECT_ROOT / "tools" / "embeddings" / "bge_m3_embedding" / "output" / "hook_tag_embeddings_strategy_a.pkl"
PLACEHOLDER_INPUT_NAMES = {"novel.txt"}
DEFAULT_TEMPERATURE = 0.2
VOLCENGINE_TEMPERATURE = float(os.getenv("VOLCENGINE_TEMPERATURE", "0.2"))
HOOK_TAG_RETRIEVAL_TOP_K = int(os.getenv("HOOK_TAG_RETRIEVAL_TOP_K", "12"))
HOOK_TAG_SEMANTIC_RETRIEVAL_ENABLED = os.getenv("HOOK_TAG_SEMANTIC_RETRIEVAL_ENABLED", "1") == "1"
CHAPTER_HEADER_RE = re.compile(
    r"^\s*第\s*([0-9]{1,3}|[零〇一二两三四五六七八九十百千]+)\s*章(?:\s*[-—:：]?\s*(.*))?\s*$"
)
PLAIN_NUMERIC_CHAPTER_RE = re.compile(r"^\s*0*([1-9][0-9]{0,2})\s*$")
AI_TAG_PHRASE_MAP = {
    "假扮女友": "假戏真做",
    "假扮情侣": "假戏真做",
    "协议恋人": "假戏真做",
    "契约恋人": "假戏真做",
    "临时恋人": "假戏真做",
    "先假后真": "假戏真做",
    "蓄谋已久": "久别重逢",
    "找了你很多年": "久别重逢",
    "失而复得": "久别重逢",
    "彼此救赎": "互相救赎",
    "相互救赎": "互相救赎",
    "双向救赎": "互相救赎",
    "守护救赎": "互相救赎",
    "霸道总裁": "霸总",
    "总裁男主": "霸总",
    "豪门总裁": "霸总",
}
BACKGROUND_ONLY_TAGS = {"总裁", "豪门", "公司", "职场", "都市", "现代", "现实", "家庭", "婚姻"}
CHASE_WIFE_HURT_MARKERS = {"离婚", "出轨", "背叛", "伤害", "抛弃", "虐妻", "误会", "冷落"}
CHASE_WIFE_ACTION_MARKERS = {"追妻", "追回", "求复合", "求她回头", "挽回她", "跪求复合", "后悔莫及", "追到"}
CHASE_WIFE_SUBJECT_MARKERS = {"前夫", "丈夫", "老公", "男主", "他"}
CHASE_WIFE_TARGET_MARKERS = {"前妻", "妻子", "老婆", "女主", "她"}
CHASE_HUSBAND_HURT_MARKERS = {"离婚", "背叛", "伤害", "抛弃", "虐夫", "误会", "冷落"}
CHASE_HUSBAND_ACTION_MARKERS = {"追夫", "追回", "求复合", "求他回头", "挽回他", "跪求原谅", "后悔莫及", "追到"}
CHASE_HUSBAND_SUBJECT_MARKERS = {"前妻", "妻子", "老婆", "女主", "她"}
CHASE_HUSBAND_TARGET_MARKERS = {"前夫", "丈夫", "老公", "男主", "他"}
PREGNANCY_MARKERS = {"怀孕", "孕检", "孕吐", "肚子里", "宝宝", "孩子", "带球", "生下", "产检"}
RUNAWAY_MARKERS = {"离开", "逃跑", "跑路", "出走", "消失", "远走", "带娃跑", "一走了之"}
CONTRACT_RELATION_MARKERS = {"协议", "契约", "合约", "临时恋人", "假扮", "假戏真做", "协议夫妻", "被迫营业"}
LOVER_RELATION_MARKERS = {"情人", "金主", "包养", "地下情人", "金丝雀", "白月光替身"}
MARRIAGE_MARKERS = {"结婚", "领证", "婚姻", "婚礼", "夫妻", "老公", "老婆", "未婚妻", "未婚夫"}
DOMINANT_ROMANCE_MARKERS = {"强取豪夺", "掠夺", "囚禁", "占有欲", "控制欲", "强制爱", "偏执", "禁锢", "逼她留在身边"}
CEO_IDENTITY_MARKERS = {"总裁", "霸总", "顾总", "傅总", "霍总", "集团继承人", "掌权人", "豪门"}
HOOK_TAG_SEMANTIC_EMBEDDER = None
HOOK_TAG_SEMANTIC_EMBEDDER_FAILED = False
API_TIMEOUT_RETRY_COUNT = int(os.getenv("NOVEL_SPLIT_API_TIMEOUT_RETRY_COUNT", "2"))
API_TIMEOUT_RETRY_DELAYS = (2, 5, 10)

# API 预设配置
API_PRESETS = {
    "volcengine": {
        "url": VOLCENGINE_BASE_URL,
        "model": VOLCENGINE_MODEL,
        "api_key_env": "VOLCENGINE_API_KEY",
        "default_api_key": VOLCENGINE_API_KEY,
        "temperature": VOLCENGINE_TEMPERATURE,
    },
}

GENRE_OPTIONS = [
    "恋爱婚姻",
    "职场奋斗",
    "悬疑推理",
    "豪门恩怨",
    "女性成长",
    "都市爽文",
    "校园生活",
    "复仇翻案",
    "仙侠玄幻",
    "穿越重生",
    "市井生活",
    "赘婿逆袭",
    "娱乐圈",
    "军旅热血",
    "竞技体育",
    "养生励志",
]


PROMPT_RULES = """# 爆款短篇小说逻辑框架拆解 AI直用脚本提示词

你需要完成**爆款短篇小说逻辑框架标准化拆解**。  
输入为一篇完整短篇小说文本，输出必须严格遵循**固定八大模块 + 10章大纲结构**，适配所有题材。

## 一、总体要求
1. 全程使用**具象化表述**，拒绝抽象、空泛、概念化表达。
2. 必须紧扣爆款短篇小说逻辑，突出：
   - 核心冲突
   - 情绪卡点
   - 人物记忆点
3. **禁止在任何字段输出「无」「无信息」「未提及」「不明」等空洞占位词。**
4. **若原文对某字段没有直接描述，必须做贴近原文的最小推断。**
   - 优先从该人物相关的对话、动作、他人评价中提取隐含信息
   - 允许根据角色定位做保守归纳，但不能脱离原文语境
   - 结局类字段优先根据人物最后一次出场状态或结尾段落推断
   - 实在无法判断时，也要写成最小描述，例如“性格未有突出描写，但整体行事克制”、
     “全文未交代明确归宿，于故事尾声淡出”
5. 输出内容仅保留：
   - 模块名称
   - 子项名称
   - 拆解内容
6. 总原则：宁可保守归纳，不可空白占位。
7. 不要添加解释、分析过程、总结话术、额外修饰语。

## 二、输出模块及填写规则

### 【一、世界观】
填写单一名词或短语，例如：
- 现实世界
- 80年代
- 古代世界
- 仙侠世界
- 民国时期
【男/女频】：必须由大模型结合全文整体判断，只能二选一输出「男频」或「女频」，不得写解释
· 判断时综合主视角、情绪重心、核心爽点、主要关系冲突、目标读者偏好
· 偏恋爱婚姻、情感博弈、女性成长、婚恋打脸，优先判为「女频」
· 偏逆袭升级、事业争霸、热血成长、赘婿翻身、竞技强冲突，优先判为「男频」
· 如存在混合倾向，也必须按全文最主要的情绪驱动力做单一判断，不可输出中间态
【题材】：必须从以下 16 个题材中强制单选 1 个，不得自造题材，不得多选
· 恋爱婚姻、职场奋斗、悬疑推理、豪门恩怨、女性成长、都市爽文、校园生活、复仇翻案、仙侠玄幻、穿越重生、市井生活、赘婿逆袭、娱乐圈、军旅热血、竞技体育、养生励志
· 选择标准：以故事主线冲突、主要阅读期待、最核心的情绪兑现方向为准


### 【二、核心梗】
【核心梗】：提炼 3-4 个情节模式/情绪体验的爆款赛道关键词
· 必须是网文赛道具象叙事套路，而非背景设定或抽象主题
· 每个梗必须是读者能立即联想到具体情节和情绪的经典套路
【核心冲突】：按「核心人物 + 核心矛盾行为 + 核心结果/核心诉求」一句话具象表述
【核心冲突场景】：只概括核心冲突发生的主要场景，优先输出地点/场域类名词短语，不展开事件过程，不写人物动作和结果，控制在10-20字内
· 禁止写成事件句，尽量避免“被、当众、发现、目睹、爬行、啃食、拉来”等动作或结果描述
· 参考：可写「许曼经营的旋转寿司店」，不要写「许曼的旋转寿司店内，老鼠在传送带上爬行啃食寿司，被同事亲眼目睹」

### 【三、故事背景】
按「具体时空/场景 + 场景核心特质」具象描述。

### 【四、故事梗概】
【开场冲突】：核心人物 + 具体行为 + 矛盾爆发过程
【主角画像】：身份 + 核心特质 + 命运走向
【主线事件】：用「->」串联 4-6 个核心关键事件
【结局】：核心人物归宿 + 故事整体走向

### 【五、一句话卖点】
本质上是对【故事梗概】的高浓度总结，必须能一眼看出这篇文讲了什么
必须包含：核心人物/处境 + 核心冲突 + 结局结果 + 读者情绪递进爽点
情绪递进爽点要体现阅读过程中的情绪推进，例如：憋屈 -> 反击 -> 打脸 -> 逆袭，或误会 -> 追悔 -> 求复合 -> 圆满
按「具象场景 + 核心冲突 + 结局结果 + 情绪递进爽点」表述，50字内，要求有画面感、戳情绪，不能只写设定或单一冲突


### 【六、人物关系】
【关系总述】：用 1-2 句话概括整个人物关系链的核心对立与协作结构
【核心人物】
- 每行一个人物，格式固定为：人物名｜人物定位｜所属阵营｜3-4个性格/功能标签
- 最多保留 3-6 个关键人物，优先保留主角、核心对手、关键盟友、主要情感对象
【核心关系】
- 每行一组关系，格式固定为：人物A × 人物B：关系类型；一句话关系描述
- 关系类型示例：前任 / 对立、夫妻 / 猜忌、上司 / 盟友、母女 / 控制
- source/target 中的人物名必须与【核心人物】中的人物名完全一致

### 【七、人物小传】
按以下顺序依次输出，但不要写 1、2、3、4 等编号：
核心主角
核心反派/对立角色
关键女配/男配
正面配角/守护者

每个角色均需包含：
- （角色名）
- （定位）
- 标签：3-4个关键词
- 形象：身份 + 外在特征
- 性格：性格 + 背景/动因
- 关键经历：核心轨迹

额外要求：
- **主角**：额外填写【优点】【缺点】
- **反派**：额外填写【情感变化】，并用「->」串联
- **所有核心人物都要填写【最终结局】**：包括主角、反派、关键配角、守护者；可写明确归宿，也可写保守的最终状态/人物收束，但不得缺失
- **最终结局写法**：优先写人物在结尾时的归宿、关系结果、处境变化；若原文未明确交代，也要根据最后一次出场状态写成最小收束描述，例如“在真相揭开后失去家人信任，独自离场”或“于风波平息后继续留在主角身边”
- **核心主角最多 2 个**：按全文叙事重心、情绪视角、成长弧线决定是否写 1 个或 2 个核心主角；若有双主角结构，按顺序输出
- **核心主角排序**：偏女频优先女主在前，偏男频优先男主在前
- **主情感线人物不得缺席**：如果全文存在明确恋爱/婚恋/暧昧主线，另一位主情感线人物不能写“无”；若未列入核心主角，必须写入“关键女配/男配”或“正面配角/守护者”

### 【八、小说大纲】
按四阶段输出，且**总章数必须固定为 10 章**，结构不可更改：
- 即使原文没有明确章节、章节数不足10章，或原文章节结构混乱，也必须强制整理成标准10章大纲
- 没有10章的小说，不允许照搬原文字数或自然段数量，必须按故事推进重新拆分成10章
- 无10章兜底时，按故事进度切分四阶段：0%-30% 为【起】，30%-60% 为【承】，60%-80% 为【转】，80%-100% 为【合】
- 特别说明：故事推进到约 40% 的位置时，必须仍处于【承】阶段，不能提前进入【转】

#### 第一阶段（起）1-3章
- 阶段标题单独成行，格式必须为：第一阶段（起）：阶段主题名

#### 第二阶段（承）4-6章
- 阶段标题单独成行，格式必须为：第二阶段（承）：阶段主题名

#### 第三阶段（转）7-8章
- 阶段标题单独成行，格式必须为：第三阶段（转）：阶段主题名

#### 第四阶段（合）9-10章
- 阶段标题单独成行，格式必须为：第四阶段（合）：阶段主题名

每一章都必须包含：
- 剧情：必须写成一段完整、连贯、细致的剧情摘要，按时间顺序讲清楚这一章发生了什么，写清楚「谁在什么场景做了什么、引发了什么变化、最后停在什么结果或钩子上」。整行建议写到约100-200字，确保只看这一行也能基本看懂本章主要推进；禁止只写一句笼统概括或几个短词拼接
- 文章情绪：如压抑、爽感、悬疑、温馨等
- 读者情绪：如心疼、解气、期待、愤怒等
- 本章节奏：如极快、紧凑、跌宕、平缓等

大纲格式示例：
第一阶段（起）：绝望跑道

第1章：
- 剧情：体测现场，张桂芬逼迫沈星若继续跑步，沈星若身体不适后当众求药救急，却被张颖洁故意扔掉药物，张桂芬也顺势冷嘲热讽。沈星若体力透支当场倒地后，张桂芬仍认定她装病，继续当众殴打辱骂，围观者无人阻拦，主角处境彻底跌入谷底。
- 文章情绪：压抑、屈辱
- 读者情绪：愤怒、心疼主角
- 本章节奏：极快（开篇暴击）

## 三、固定结构要求
1. 小说大纲必须严格为 **10章**。
2. 阶段划分必须固定：
   - 第一阶段（起）：1-3章
   - 第二阶段（承）：4-6章
   - 第三阶段（转）：7-8章
   - 第四阶段（合）：9-10章
3. 每个阶段开头都要写成“第X阶段（起/承/转/合）：阶段主题名”。
4. 不得增删阶段，不得改章节数量。
5. 若原文不是标准10章结构，也必须按剧情推进补足为10章，不得因为原文缺章就少写。
6. 无明确10章时，按进度理解：前30%铺起势，中间30%做承接与冲突升级，之后20%做反转，最后20%做收束与结局；其中40%位置必须归在【承】。

## 四、输出格式要求
1. 严格按上述模块顺序依次输出。
2. 保留所有【】标注的模块名；但【八、小说大纲】内部的阶段标题和章节字段，必须使用示例中的无【】写法。
3. 层级清晰，纯文本呈现。
4. 不要输出多余排版说明、解释性文字、前言后语。

请按以上规则，对我即将输入的短篇小说文本进行完整拆解，并按格式输出结果。
"""


def chinese_numeral_to_int(text: str) -> Optional[int]:
    """Convert a simple Chinese numeral chapter index to int."""
    numerals = {
        "零": 0,
        "〇": 0,
        "一": 1,
        "二": 2,
        "两": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
    }
    units = {"十": 10, "百": 100, "千": 1000}
    text = (text or "").strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    total = 0
    current = 0
    for char in text:
        if char in numerals:
            current = numerals[char]
            continue
        if char in units:
            if current == 0:
                current = 1
            total += current * units[char]
            current = 0
            continue
        return None
    return total + current if total + current > 0 else None


def parse_chapter_heading(line: str) -> Optional[tuple[int, str]]:
    """Parse a chapter heading from one line."""
    stripped = (line or "").strip()
    match = CHAPTER_HEADER_RE.match(stripped)
    if not match:
        plain_match = PLAIN_NUMERIC_CHAPTER_RE.match(stripped)
        if not plain_match:
            return None
        chapter_num = int(plain_match.group(1))
        return chapter_num, ""

    chapter_num = chinese_numeral_to_int(match.group(1))
    if chapter_num is None:
        return None
    chapter_title = (match.group(2) or "").strip()
    return chapter_num, chapter_title


def extract_original_chapters(novel_text: str) -> list[dict[str, str | int]]:
    """Extract original chapters so the model can align outline chapters exactly."""
    chapters: list[dict[str, str | int]] = []
    current: Optional[dict[str, str | int]] = None

    for raw_line in novel_text.splitlines():
        line = raw_line.rstrip()
        parsed = parse_chapter_heading(line)
        if parsed:
            chapter_num, chapter_title = parsed
            current_content = str(current["content"]).strip() if current else ""
            is_placeholder_content = bool(current_content) and all(
                char in "=_-~·. " for char in current_content
            )
            if current and current["number"] == chapter_num and (
                not current_content or is_placeholder_content
            ):
                if chapter_title:
                    current["title"] = chapter_title
                current["content"] = ""
                continue
            current = {"number": chapter_num, "title": chapter_title, "content": ""}
            chapters.append(current)
            continue

        if current is not None:
            if not line.strip():
                continue
            current["content"] = f"{current['content']}\n{line}".strip()

    return [chapter for chapter in chapters if str(chapter["content"]).strip()]


def build_chapter_anchor_snippets(chapter_text: str, max_snippets: int = 3, max_len: int = 18) -> list[str]:
    """Build short low-token anchor snippets for an original chapter."""
    sentences = split_chapter_sentences(chapter_text)
    if not sentences:
        return []

    candidate_indexes = [0]
    if len(sentences) >= 3:
        candidate_indexes.append(len(sentences) // 2)
    if len(sentences) >= 2:
        candidate_indexes.append(len(sentences) - 1)

    snippets: list[str] = []
    seen: set[str] = set()
    for idx in candidate_indexes:
        if idx < 0 or idx >= len(sentences):
            continue
        sentence = re.sub(r"\s+", "", sentences[idx])
        sentence = sentence.strip("“”\"'[]【】（）()，。！？!?；;：: ")
        if not sentence:
            continue
        snippet = sentence[:max_len]
        if snippet and snippet not in seen:
            snippets.append(snippet)
            seen.add(snippet)
        if len(snippets) >= max_snippets:
            break
    return snippets


def build_chapter_alignment_rules(novel_text: str) -> str:
    """Build low-token strict chapter alignment instructions for the prompt."""
    chapters = extract_original_chapters(novel_text)
    if not chapters:
        return ""

    chapter_lines = []
    for chapter in chapters:
        anchors = build_chapter_anchor_snippets(str(chapter["content"]))
        line = f"原文第{chapter['number']}章标题：{str(chapter['title']).strip() or '无标题'}"
        if anchors:
            line += f"；锚点：{' / '.join(anchors)}"
        chapter_lines.append(line)

    chapter_count = len(chapters)
    if chapter_count == 10:
        strict_note = (
            f"已识别到原文共 {chapter_count} 个章节。"
            "输出【八、小说大纲】时，若填写第X章，则只能概括原文同编号第X章的内容，"
            "不得把原文第X+1章或第X-1章的事件提前、延后、拆借或合并进去。"
        )
    else:
        strict_note = (
            f"已识别到原文共 {chapter_count} 个章节，原文不是标准10章结构。"
            "输出【八、小说大纲】时，仍必须强制整理成固定10章结构，"
            "不得简单按原文章节数照搬。"
            "请按故事推进重新拆分：0%-30%归【起】，30%-60%归【承】，60%-80%归【转】，80%-100%归【合】；"
            "其中故事推进到约40%的位置时，必须仍在【承】阶段，不能提前进入【转】。"
        )
    if chapter_count == 10:
        strict_note += "本次原文正好是10章，必须做到第1章对原文第1章……第10章对原文第10章，严格一一对应。"

    return (
        "\n\n## 【原文章节对应强约束】\n"
        f"{strict_note}\n"
        "若某章信息不足，可以概括得简一些，但不能跨章借用剧情。\n"
        "以下仅提供原文章节索引，正文仍以上方完整原文为准：\n\n"
        + "\n\n".join(chapter_lines)
    )


def build_corpus_chapter_alignment_rules(novel_text: str) -> str:
    """Build chapter rules for RAG corpus outlines: preserve source chapter count."""
    chapters = extract_original_chapters(novel_text)
    if not chapters:
        return (
            "\n\n## 【RAG语料建库章节约束】\n"
            "本次是 RAG 语料建库拆解，不是生成输入拆解。若原文没有明确章节，请按原文自然段落推进保守拆分，"
            "但不得强制补齐为10章。\n"
        )

    chapter_lines = []
    for chapter in chapters:
        anchors = build_chapter_anchor_snippets(str(chapter["content"]))
        line = f"原文第{chapter['number']}章标题：{str(chapter['title']).strip() or '无标题'}"
        if anchors:
            line += f"；锚点：{' / '.join(anchors)}"
        chapter_lines.append(line)

    chapter_count = len(chapters)
    return (
        "\n\n## 【RAG语料建库章节约束】\n"
        f"本次是 RAG 语料建库拆解，不是生成输入拆解。已识别原文共 {chapter_count} 个章节。\n"
        f"输出【八、小说大纲】时必须输出 {chapter_count} 章，章节数必须等于原文实际章节数；"
        "不得补齐为10章，不得把原文章节强行合并、拆分或重排。\n"
        "第X章只能概括原文第X章的内容；若某章信息少，可以写得简洁，但不能跨章借用剧情。\n"
        "阶段按原文章节进度百分比分配：0%-30%为【起】，30%-60%为【承】，60%-80%为【转】，80%-100%为【合】。\n"
        "每章仍需保留“剧情、文章情绪、读者情绪、本章节奏”四个字段。\n"
        "以下仅提供原文章节索引，正文仍以上方完整原文为准：\n\n"
        + "\n\n".join(chapter_lines)
    )


@dataclass
class SplitConfig:
    api_key: str = DEFAULT_API_KEY
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    temperature: float = DEFAULT_TEMPERATURE
    max_tokens: int = 4000


@dataclass
class SplitRunStats:
    start_time: float = field(default_factory=time.time)
    total_api_calls: int = 0
    chapter_rewrite_calls: int = 0
    rewritten_chapters: set[int] = field(default_factory=set)
    alignment_retries: int = 0
    fill_triggered: bool = False

    def mark_chapter_rewrite(self, chapter_num: int) -> None:
        self.chapter_rewrite_calls += 1
        self.rewritten_chapters.add(chapter_num)

    def report_lines(self) -> list[str]:
        elapsed = time.time() - self.start_time
        return [
            "[拆解统计]",
            f"  总耗时: {elapsed:.1f}s",
            f"  总API调用: {self.total_api_calls}次",
            f"  逐章重写章节: {len(self.rewritten_chapters)}章",
            f"  逐章重写调用: {self.chapter_rewrite_calls}次",
            f"  外层重试: {self.alignment_retries}次",
            f"  去无补全: {'触发' if self.fill_triggered else '未触发'}",
        ]


ACTIVE_SPLIT_STATS: ContextVar[SplitRunStats | None] = ContextVar("offline_active_split_stats", default=None)
LAST_SPLIT_STATS_SNAPSHOT: dict[str, object] | None = None


def get_active_split_stats() -> SplitRunStats | None:
    """Get the current split-run stats collector when present."""
    return ACTIVE_SPLIT_STATS.get()


def print_split_stats(stats: SplitRunStats) -> None:
    """Print a compact stats summary for one split run."""
    print("\n" + "\n".join(stats.report_lines()))


def snapshot_split_stats(stats: SplitRunStats) -> dict[str, object]:
    """Convert the current split stats into a JSON-serializable snapshot."""
    return {
        "total_api_calls": stats.total_api_calls,
        "chapter_rewrite_calls": stats.chapter_rewrite_calls,
        "rewritten_chapters": sorted(stats.rewritten_chapters),
        "alignment_retries": stats.alignment_retries,
        "fill_triggered": stats.fill_triggered,
        "elapsed_seconds": round(time.time() - stats.start_time, 3),
    }


def get_last_split_stats_snapshot() -> dict[str, object] | None:
    """Return the most recent split-run stats snapshot."""
    if LAST_SPLIT_STATS_SNAPSHOT is None:
        return None
    return dict(LAST_SPLIT_STATS_SNAPSHOT)


def is_retryable_timeout_error(error: BaseException) -> bool:
    """Whether the exception looks like a transient timeout worth retrying."""
    if isinstance(error, (TimeoutError, socket.timeout)):
        return True
    reason = getattr(error, "reason", None)
    if isinstance(reason, (TimeoutError, socket.timeout)):
        return True
    message = str(reason or error).lower()
    return "timed out" in message or "timeout" in message


def get_api_timeout_retry_delay(attempt_index: int) -> int:
    """Return the backoff delay in seconds for the next timeout retry."""
    if attempt_index < len(API_TIMEOUT_RETRY_DELAYS):
        return API_TIMEOUT_RETRY_DELAYS[attempt_index]
    return API_TIMEOUT_RETRY_DELAYS[-1]


def is_responses_api(base_url: str) -> bool:
    """Whether the target endpoint uses the Responses API schema."""
    path = urllib.parse.urlparse(base_url).path.rstrip("/").lower()
    return path.endswith("/responses")


def resolve_request_url(base_url: str) -> str:
    """Normalize API URLs so chat-completions providers can use a base `/v1` URL."""
    cleaned = base_url.rstrip("/")
    if is_responses_api(cleaned) or cleaned.lower().endswith("/chat/completions"):
        return cleaned
    return f"{cleaned}/chat/completions"


def build_ssl_context() -> ssl.SSLContext:
    """Create SSL context for API requests."""
    if DEFAULT_SKIP_SSL_VERIFY:
        return ssl._create_unverified_context()
    return ssl.create_default_context()


def read_docx_text(path: str) -> str:
    """Read plain text from a .docx file using only the standard library."""
    paragraphs: list[str] = []

    with zipfile.ZipFile(path) as zf:
        xml_bytes = zf.read("word/document.xml")

    root = ET.fromstring(xml_bytes)
    namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}

    for para in root.findall(".//w:p", namespace):
        texts = []
        for node in para.findall(".//w:t", namespace):
            if node.text:
                texts.append(node.text)
        line = "".join(texts).strip()
        if line:
            paragraphs.append(line)

    return "\n".join(paragraphs).strip()


def read_input_text(path: Optional[str]) -> str:
    """Read novel text from txt/docx file or stdin."""
    if path:
        suffix = Path(path).suffix.lower()
        if suffix == ".docx":
            if HAS_TQDM:
                print(f"\n读取 DOCX 文件：{path}")
            return read_docx_text(path)

        if HAS_TQDM:
            print(f"\n读取文本文件：{path}")

        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
            if HAS_TQDM:
                with tqdm(total=100, desc="读取文件", unit="%", colour="cyan") as pbar:
                    step = max(1, 100 // (len(content) // 1000 + 1))
                    for _ in range(0, len(content), 1000):
                        pbar.update(step)
                    if pbar.n < 100:
                        pbar.update(100 - pbar.n)
            return content.strip()

    return sys.stdin.read().strip()


def build_user_prompt(novel_text: str, force_complete: bool = False, corpus_mode: bool = False) -> str:
    """Build the final user prompt sent to the model."""
    chapter_alignment_rules = (
        build_corpus_chapter_alignment_rules(novel_text)
        if corpus_mode
        else build_chapter_alignment_rules(novel_text)
    )

    completion_guard = ""
    if force_complete and not corpus_mode:
        completion_guard = """

## 【完整输出强约束】
1. 必须完整输出八大模块，不得缺少任何一级模块。
2. 必须完整输出第1章到第10章，不得省略、跳章、合并章节。
3. 如果篇幅较长，也必须优先保证结构完整，再补充细节，不要提前收束。
4. 不要因为内容较长而简化为概括版，必须按要求逐项写完。
5. 只有在【八、小说大纲】第10章写完后，才允许停止输出。
6. 若已识别到原文章节，则输出第X章时只能对应原文第X章，不得跨章挪用剧情。
7. 【八、小说大纲】中的“剧情”必须写成一段完整、细致的剧情摘要，按时间顺序讲清楚本章主要推进，方便后续逐章分析剧情，不得写成一句含混总结；整行建议约100-200字。
"""
    elif corpus_mode:
        completion_guard = """

## 【RAG语料模式覆盖规则】
若上方通用提示词中出现“固定10章”“第1章到第10章”等要求，本次以这里为准：章节数必须尊重原文实际章节数，不得补齐为10章。
"""

    return f"""{PROMPT_RULES}{chapter_alignment_rules}{completion_guard}

---

【待拆解小说正文】
{novel_text}
"""


def build_messages(
    novel_text: str,
    force_complete: bool = False,
    retry_feedback: str = "",
    corpus_mode: bool = False,
) -> list[dict[str, str]]:
    """Construct chat messages for an OpenAI-compatible API."""
    if corpus_mode:
        system_message = (
            "你是一个严格遵守格式的短篇小说拆解助手。"
            "必须只输出最终拆解结果，不要解释，不要分析过程，不要添加任何多余内容。"
            "任何字段都禁止输出“无”“无信息”“未提及”“不明”等空洞占位词。"
            "遇到信息不足时，必须基于原文做保守推断，给出最小但有意义的描述。"
            "必须严格保持八大模块；【八、小说大纲】章节数必须等于原文实际章节数，不得补齐为10章。"
            "如果原文存在明确章节，输出第X章时必须只概括原文第X章，不得跨章借用事件。"
            "每章“剧情”尽量写到100-200字，写到只看这一行就能基本看懂本章发生了什么。"
        )
    else:
        system_message = (
            "你是一个严格遵守格式的短篇小说拆解助手。"
            "必须只输出最终拆解结果，不要解释，不要分析过程，不要添加任何多余内容。"
            "任何字段都禁止输出“无”“无信息”“未提及”“不明”等空洞占位词。"
            "遇到信息不足时，必须基于原文做保守推断，给出最小但有意义的描述。"
            "必须严格保持八大模块和10章结构。"
            "如果原文存在明确章节，输出第X章时必须只概括原文第X章，不得跨章借用事件。"
            "【八、小说大纲】里每章的“剧情”必须写成一段完整、细致的剧情摘要，按时间顺序讲清楚本章主要推进。"
            "每章“剧情”尽量写到100-200字，写到只看这一行就能基本看懂本章发生了什么。"
        )

    if force_complete and not corpus_mode:
        system_message += "必须完整写完全部八大模块和10章大纲，禁止提前结束或省略后半部分。"

    user_message = build_user_prompt(novel_text, force_complete, corpus_mode=corpus_mode)
    if retry_feedback.strip():
        user_message += f"\n\n## 【上次输出纠正要求】\n{retry_feedback.strip()}"

    return [
        {"role": "system", "content": system_message},
        {"role": "user", "content": user_message},
    ]


def call_model_with_messages(
    config: SplitConfig,
    messages: list[dict[str, str]],
    use_openai_lib: bool = False,
    progress_desc: str = "AI 分析中",
) -> str:
    """Call the configured model with explicit chat messages."""
    if use_openai_lib:
        if not HAS_OPENAI:
            return call_model_with_messages(config, messages, use_openai_lib=False, progress_desc=progress_desc)
        if not config.api_key:
            raise ValueError("未检测到 API Key，请通过 --api-key 传入，或设置环境变量 KIMI_API_KEY。")

        client = OpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
        )
        for attempt in range(API_TIMEOUT_RETRY_COUNT + 1):
            stats = get_active_split_stats()
            if stats is not None:
                stats.total_api_calls += 1
            try:
                if HAS_TQDM:
                    with tqdm(total=100, desc=progress_desc, unit="%", colour="green") as pbar:
                        pbar.set_description(f"调用 {config.model}")
                        completion = client.chat.completions.create(
                            model=config.model,
                            messages=messages,
                            temperature=config.temperature,
                            max_tokens=config.max_tokens,
                        )
                        pbar.update(100)
                else:
                    completion = client.chat.completions.create(
                        model=config.model,
                        messages=messages,
                        temperature=config.temperature,
                        max_tokens=config.max_tokens,
                    )
                return sanitize_outline_bullets(completion.choices[0].message.content.strip())
            except Exception as exc:
                if attempt < API_TIMEOUT_RETRY_COUNT and is_retryable_timeout_error(exc):
                    delay = get_api_timeout_retry_delay(attempt)
                    print(f"[Splitter] 模型请求超时，{delay}s 后重试第 {attempt + 1} 次...", flush=True)
                    time.sleep(delay)
                    continue
                raise RuntimeError(f"Kimi API 请求失败：{exc}") from exc

    if not config.api_key:
        raise ValueError("未检测到 API Key，请通过 --api-key 传入，或设置环境变量 NOVEL_SPLIT_API_KEY。")

    if is_responses_api(config.base_url):
        payload = {
            "model": config.model,
            "stream": False,
            "input": [
                {
                    "role": message["role"],
                    "content": [{"type": "input_text", "text": message["content"]}],
                }
                for message in messages
            ],
        }
    else:
        payload = {
            "model": config.model,
            "messages": messages,
            "temperature": config.temperature,
            "max_tokens": config.max_tokens,
        }

    request = urllib.request.Request(
        resolve_request_url(config.base_url),
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {config.api_key}",
        },
        method="POST",
    )
    ssl_context = build_ssl_context()

    for attempt in range(API_TIMEOUT_RETRY_COUNT + 1):
        stats = get_active_split_stats()
        if stats is not None:
            stats.total_api_calls += 1
        try:
            if HAS_TQDM:
                with tqdm(total=100, desc=progress_desc, unit="%", colour="green") as pbar:
                    pbar.set_description(f"调用 {config.model}")
                    with urllib.request.urlopen(request, timeout=300, context=ssl_context) as response:
                        raw = response.read().decode("utf-8")
                        pbar.update(50)
                    data = json.loads(raw)
                    pbar.update(50)
            else:
                with urllib.request.urlopen(request, timeout=300, context=ssl_context) as response:
                    raw = response.read().decode("utf-8")
                data = json.loads(raw)
            break
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"API 请求失败：HTTP {exc.code}\n{detail}") from exc
        except urllib.error.URLError as exc:
            if attempt < API_TIMEOUT_RETRY_COUNT and is_retryable_timeout_error(exc):
                delay = get_api_timeout_retry_delay(attempt)
                print(f"[Splitter] 模型请求超时，{delay}s 后重试第 {attempt + 1} 次...", flush=True)
                time.sleep(delay)
                continue
            raise RuntimeError(f"API 请求失败：{exc.reason}") from exc

    try:
        if is_responses_api(config.base_url):
            output_item = data["output"][0]
            return sanitize_outline_bullets(output_item["content"][0]["text"].strip())
        return sanitize_outline_bullets(data["choices"][0]["message"]["content"].strip())
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"无法解析 API 返回内容：{raw}") from exc


def call_openai_compatible_api(
    config: SplitConfig,
    novel_text: str,
    retry_feedback: str = "",
    corpus_mode: bool = False,
) -> str:
    """Call the configured API for novel splitting."""
    messages = build_messages(novel_text, retry_feedback=retry_feedback, corpus_mode=corpus_mode)
    return call_model_with_messages(config, messages, use_openai_lib=False, progress_desc="AI 分析中")


def normalize_search_text(text: str) -> str:
    """Normalize text for lightweight local matching."""
    if not text:
        return ""
    normalized = str(text).lower()
    normalized = re.sub(r"\s+", "", normalized)
    normalized = re.sub(r"[^\w\u4e00-\u9fff]+", "", normalized)
    return normalized.strip()


def build_text_ngrams(text: str, min_n: int = 2, max_n: int = 4) -> collections.Counter[str]:
    """Build short ngrams for fuzzy overlap scoring."""
    normalized = normalize_search_text(text)
    grams: collections.Counter[str] = collections.Counter()
    if not normalized:
        return grams

    for n in range(min_n, max_n + 1):
        if len(normalized) < n:
            continue
        for index in range(len(normalized) - n + 1):
            grams[normalized[index:index + n]] += 1
    return grams


def count_overlap_hits(source_ngrams: collections.Counter[str], text: str) -> int:
    """Count overlap between source ngrams and another text."""
    target_ngrams = build_text_ngrams(text)
    return sum(min(source_ngrams.get(gram, 0), count) for gram, count in target_ngrams.items())


def extract_outline_chapter_plots(result_text: str) -> dict[int, str]:
    """Extract chapter plot summaries from the generated outline text."""
    plots: dict[int, str] = {}
    current_chapter: Optional[int] = None
    for raw_line in str(result_text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        chapter_match = re.match(r"^第(\d+)章[:：]?$", line)
        if chapter_match:
            current_chapter = int(chapter_match.group(1))
            continue
        if current_chapter is None:
            continue
        normalized = re.sub(r"^\s*-\s*", "", line)
        if normalized.startswith("剧情："):
            plots[current_chapter] = normalized.split("：", 1)[1].strip()
    return plots


def detect_plot_detail_issues(result_text: str) -> list[str]:
    """Detect chapter plots that are too short or too compressed for analysis use."""
    plots = extract_outline_chapter_plots(result_text)
    if len(plots) < 10:
        return []

    issues: list[str] = []
    for chapter_num in range(1, 11):
        plot = str(plots.get(chapter_num, "")).strip()
        if not plot:
            continue
        compact_len = len(re.sub(r"\s+", "", plot))
        sentence_like_count = len([s for s in re.split(r"[。！？!?；;]", plot) if s.strip()])
        clause_count = len([s for s in re.split(r"[，,、；;。！？!?]", plot) if s.strip()])
        if compact_len < 100:
            issues.append(f"拆解第{chapter_num}章剧情过短（约{compact_len}字），不利于后续分析")
            continue
        # 剧情过长改为警告，不阻止保存（已通过快速失败机制处理）
        if sentence_like_count < 2 and clause_count < 4:
            issues.append(f"拆解第{chapter_num}章剧情层次过少（仅{clause_count}个有效分句），不够细致")
    return issues


def split_plot_fragments(text: str) -> list[str]:
    """Split a plot summary into short event fragments for drift detection."""
    fragments: list[str] = []
    for chunk in re.split(r"[。！？!?；;]", str(text or "")):
        chunk = chunk.strip(" ，,、")
        if not chunk:
            continue
        for part in re.split(r"[，,、]", chunk):
            part = part.strip()
            if len(part) >= 6:
                fragments.append(part)
    return fragments


def split_chapter_sentences(text: str) -> list[str]:
    """Split original chapter text into sentence-like units."""
    sentences: list[str] = []
    for block in re.split(r"\n+", str(text or "")):
        block = block.strip()
        if not block:
            continue
        parts = re.split(r"(?<=[。！？!?；;])", block)
        for part in parts:
            part = part.strip()
            if part:
                sentences.append(part)
    return sentences


def chapter_text_similarity(summary_text: str, chapter_text: str) -> float:
    """Compute a lightweight similarity score between summary and source chapter."""
    summary = str(summary_text or "").strip()
    chapter = str(chapter_text or "").strip()
    if not summary or not chapter:
        return 0.0
    summary_ngrams = build_text_ngrams(summary)
    chapter_ngrams = build_text_ngrams(chapter)
    if not summary_ngrams or not chapter_ngrams:
        return 0.0
    overlap = sum(min(summary_ngrams.get(gram, 0), chapter_ngrams.get(gram, 0)) for gram in summary_ngrams)
    total = max(sum(summary_ngrams.values()), 1)
    overlap_ratio = overlap / total
    sequence_ratio = SequenceMatcher(None, normalize_search_text(summary), normalize_search_text(chapter)).ratio()
    return round(overlap_ratio * 0.7 + sequence_ratio * 0.3, 4)


def chapter_fragment_similarity(fragment_text: str, chapter_text: str) -> float:
    """Compute best similarity between a fragment and a chapter/sentence within that chapter."""
    fragment = str(fragment_text or "").strip()
    chapter = str(chapter_text or "").strip()
    if not fragment or not chapter:
        return 0.0

    best_score = chapter_text_similarity(fragment, chapter)
    for sentence in split_chapter_sentences(chapter):
        score = chapter_text_similarity(fragment, sentence)
        if score > best_score:
            best_score = score
    return round(best_score, 4)


CHAPTER_DRIFT_KEYWORDS = (
    "私信", "热搜", "决赛", "夺冠", "门槛", "下播", "感谢", "视频", "包养",
    "拒绝", "冠军", "联系方式", "状态不错", "表忠心", "季度赛", "C位",
)

AFTERMATH_FRAGMENT_KEYWORDS = (
    "消息", "热搜", "全网", "网络", "舆论", "网友", "弹幕", "刷屏",
    "发酵", "余波", "讨论", "疯传", "震惊", "引爆",
)


def is_specific_plot_fragment(fragment: str) -> bool:
    """Return True only for fragments specific enough to judge cross-chapter drift."""
    text = str(fragment or "").strip()
    if len(text) >= 9:
        return True
    return any(keyword in text for keyword in CHAPTER_DRIFT_KEYWORDS)


def is_aftermath_fragment(fragment: str) -> bool:
    """Return True for public aftermath/reaction fragments that may legally spill into next chapter."""
    text = str(fragment or "").strip()
    return any(keyword in text for keyword in AFTERMATH_FRAGMENT_KEYWORDS)


def detect_plot_alignment_for_chapter(
    plot: str,
    chapter_num: int,
    chapter_map: dict[int, str],
) -> list[str]:
    """Detect whether one chapter plot drifts into adjacent original chapters."""
    current_content = chapter_map.get(chapter_num, "")
    if not plot or not current_content:
        return []

    issues: list[str] = []
    current_score = chapter_text_similarity(plot, current_content)
    for neighbor_num in (chapter_num - 1, chapter_num + 1):
        neighbor_content = chapter_map.get(neighbor_num, "")
        if not neighbor_content:
            continue
        neighbor_score = chapter_text_similarity(plot, neighbor_content)
        if neighbor_score >= 0.18 and neighbor_score >= max(0.24, current_score * 0.72):
            issues.append(
                f"拆解第{chapter_num}章疑似混入原文第{neighbor_num}章内容"
                f"（对应章相似度 {current_score:.2f}，相邻章相似度 {neighbor_score:.2f}）"
            )
            return issues

    fragment_issues: list[str] = []
    fragment_neighbor_scores: list[float] = []
    for fragment in split_plot_fragments(plot):
        if not is_specific_plot_fragment(fragment):
            continue
        current_fragment_score = chapter_fragment_similarity(fragment, current_content)
        best_neighbor_num: Optional[int] = None
        best_neighbor_score = 0.0
        for neighbor_num in (chapter_num - 1, chapter_num + 1):
            neighbor_content = chapter_map.get(neighbor_num, "")
            if not neighbor_content:
                continue
            neighbor_fragment_score = chapter_fragment_similarity(fragment, neighbor_content)
            if neighbor_fragment_score > best_neighbor_score:
                best_neighbor_score = neighbor_fragment_score
                best_neighbor_num = neighbor_num

        if (
            best_neighbor_num is not None
            and best_neighbor_score >= 0.24
            and best_neighbor_score >= current_fragment_score + 0.10
        ):
            if (
                best_neighbor_num == chapter_num - 1
                and is_aftermath_fragment(fragment)
                and best_neighbor_score < max(0.38, current_fragment_score + 0.16)
            ):
                continue
            fragment_neighbor_scores.append(best_neighbor_score)
            fragment_issues.append(
                f"片段“{fragment}”更像原文第{best_neighbor_num}章"
                f"（当前章 {current_fragment_score:.2f}，相邻章 {best_neighbor_score:.2f}）"
            )

    if len(fragment_issues) >= 2 or any(score >= 0.50 for score in fragment_neighbor_scores):
        issues.append(f"拆解第{chapter_num}章疑似跨章借用了相邻章节事件：{'；'.join(fragment_issues[:3])}")
    return issues


def detect_chapter_alignment_issues(result_text: str, original_chapters: list[dict[str, str | int]]) -> list[str]:
    """Detect likely chapter drift into adjacent original chapters."""
    if len(original_chapters) != 10:
        return []

    chapter_map = {
        int(chapter["number"]): str(chapter["content"]).strip()
        for chapter in original_chapters
        if str(chapter.get("content", "")).strip()
    }
    plots = extract_outline_chapter_plots(result_text)
    if len(plots) < 10:
        return []

    issues: list[str] = []
    for chapter_num in range(1, 11):
        plot = plots.get(chapter_num, "")
        issues.extend(detect_plot_alignment_for_chapter(plot, chapter_num, chapter_map))
    return issues


def detect_source_chapter_count_issues(result_text: str, original_chapters: list[dict[str, str | int]]) -> list[str]:
    """In corpus mode, require outline chapter cards to match source chapter count."""
    if not original_chapters:
        return []
    expected = len(original_chapters)
    plots = extract_outline_chapter_plots(result_text)
    actual = len(plots)
    if actual == expected:
        return []
    return [f"RAG语料模式章节数不一致：原文{expected}章，但【八、小说大纲】输出了{actual}章"]


def build_source_chapter_count_retry_feedback(
    issues: list[str],
    original_chapters: Optional[list[dict[str, str | int]]] = None,
) -> str:
    if not issues:
        return ""
    expected = len(original_chapters or [])
    return (
        "你上一次输出不符合 RAG 语料建库章节规则。\n"
        f"原文实际章节数是 {expected} 章，【八、小说大纲】必须输出同样数量的章节卡。\n"
        "不得补齐为10章，不得合并原文章节，不得拆分原文章节。请重写整份拆解结果。"
    )


def build_alignment_retry_feedback(
    issues: list[str],
    original_chapters: Optional[list[dict[str, str | int]]] = None,
) -> str:
    """Build correction feedback when chapter drift is detected."""
    if not issues:
        return ""
    chapter_map = {
        int(chapter["number"]): str(chapter.get("content", "")).strip()
        for chapter in (original_chapters or [])
        if str(chapter.get("content", "")).strip()
    }
    lines = [
        "你上一次输出的【八、小说大纲】存在跨章借用剧情，属于严格禁止的剧透/漂移。",
        "请重写整份拆解结果，尤其是【八、小说大纲】；每一章只能概括原文同编号章节，不得引用原文前后相邻章节的事件。",
        "重写时，请严格以对应章锚点为准：写拆解第X章时，只能使用原文第X章锚点，不得提前或延后借用相邻章锚点。",
        "发现的问题：",
    ]
    lines.extend(f"- {issue}" for issue in issues)

    detailed_guidance: list[str] = []
    seen_pairs: set[tuple[int, int]] = set()
    for issue in issues:
        current_match = re.search(r"拆解第(\d+)章", issue)
        neighbor_match = re.search(r"原文第(\d+)章", issue)
        if not current_match or not neighbor_match:
            continue
        current_num = int(current_match.group(1))
        neighbor_num = int(neighbor_match.group(1))
        pair = (current_num, neighbor_num)
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)

        current_anchors = build_chapter_anchor_snippets(chapter_map.get(current_num, ""), max_snippets=4)
        neighbor_anchors = build_chapter_anchor_snippets(chapter_map.get(neighbor_num, ""), max_snippets=4)
        line = f"- 拆解第{current_num}章只允许使用原文第{current_num}章内容"
        if current_anchors:
            line += f"；可用锚点：{' / '.join(current_anchors)}"
        if neighbor_anchors:
            line += f"；禁止借用原文第{neighbor_num}章锚点：{' / '.join(neighbor_anchors)}"
        detailed_guidance.append(line)

    if detailed_guidance:
        lines.append("逐章纠正指引：")
        lines.extend(detailed_guidance)
    return "\n".join(lines)


def build_plot_detail_retry_feedback(issues: list[str]) -> str:
    """Build correction feedback when plot summaries are too short."""
    if not issues:
        return ""
    lines = [
        "你上一次输出的【八、小说大纲】里，部分章节的“剧情”写得太短、太粗，不利于后续分析。",
        "请重写整份拆解结果，尤其是【八、小说大纲】里的“剧情”字段。",
        "每章“剧情”必须满足：",
        "- 写成一段完整、连贯、细致的剧情摘要，不要再用“->”",
        "- 整行尽量写到约100-200字",
        "- 至少覆盖：开场场景、冲突动作、关键变化、本章结果或尾钩",
        "- 不要只写几个短词组，也不要只写一句总括",
        "发现的问题：",
    ]
    lines.extend(f"- {issue}" for issue in issues)
    return "\n".join(lines)


BLANK_RISK_FIELDS = [
    "世界观",
    "男/女频",
    "题材",
    "故事背景",
    "一句话卖点",
    "关系总述",
    "核心梗",
    "形象",
    "性格",
    "关键经历",
    "最终结局",
    "人物关系",
    "人物动机",
    "核心冲突",
    "核心冲突场景",
    "开场冲突",
    "主角画像",
    "主线事件",
    "结局",
    "成长弧线",
]

BLANK_PATTERN = re.compile(
    r"(【[^】]+】\s*[:：]\s*)(无|无信息|未提及|不明|暂无|N/A|null)\s*$",
    re.IGNORECASE,
)

SECTION_BODY_RISK_FIELDS = {
    "一、世界观": "世界观",
    "三、故事背景": "故事背景",
    "五、一句话卖点": "一句话卖点",
}

SECTION_HEADER_PATTERN = re.compile(r"^【([^】]+)】\s*$")
BLANK_VALUE_PATTERN = re.compile(r"^(无|无信息|未提及|不明|暂无|N/A|null)\s*$", re.IGNORECASE)


def scan_blank_fields(parsed_result: str) -> list[dict[str, str]]:
    """Find high-risk fields that still use blank placeholder values."""
    blank_fields: list[dict[str, str]] = []
    seen_keys: set[tuple[str, str]] = set()
    lines = str(parsed_result or "").splitlines()

    for index, raw_line in enumerate(lines):
        line = raw_line.strip()
        header_match = SECTION_HEADER_PATTERN.match(line)
        if header_match:
            section_name = header_match.group(1).strip()
            normalized_field = SECTION_BODY_RISK_FIELDS.get(section_name)
            if normalized_field:
                next_content = ""
                for next_line in lines[index + 1:]:
                    candidate = next_line.strip()
                    if not candidate:
                        continue
                    next_content = candidate
                    break
                if next_content and BLANK_VALUE_PATTERN.match(next_content):
                    raw_entry = f"【{section_name}】 -> {next_content}"
                    key = (normalized_field, raw_entry)
                    if key not in seen_keys:
                        seen_keys.add(key)
                        blank_fields.append({"field": normalized_field, "raw_line": raw_entry})
            continue

        match = BLANK_PATTERN.search(line.strip())
        if not match:
            continue
        field_label = re.search(r"【([^】]+)】", match.group(1))
        field_name = field_label.group(1).strip() if field_label else "未知字段"
        if not any(risk in field_name for risk in BLANK_RISK_FIELDS):
            continue
        key = (field_name, line.strip())
        if key in seen_keys:
            continue
        seen_keys.add(key)
        blank_fields.append({"field": field_name, "raw_line": line.strip()})
    return blank_fields


def build_fill_prompt(original_text: str, parsed_result: str, blank_fields: list[dict[str, str]]) -> str:
    """Build a focused prompt that fills only the blank placeholder fields."""
    fields_str = "\n".join(
        f"- 【{item['field']}】（当前值为空洞占位，需要补写）"
        for item in blank_fields
    )
    return f"""你是一个小说拆解结果补全助手。

以下是一篇小说原文，以及基于原文生成的拆解结果。
拆解结果中有若干字段被错误地写成了「无」或类似空洞占位词。请你只补这些字段，不要改动其他内容。

【补全要求】
1. 只补以下字段：
{fields_str}

2. 补写原则：
- 必须紧贴原文，不能凭空创造新人物关系或新剧情
- 允许做保守归纳，但措辞必须自然、具体、可用于后续改写
- 禁止再次输出「无」「无信息」「未提及」「不明」
- 如果原文确实没有正面展开，也要写成最小但有意义的描述

3. 输出格式必须严格为：
【字段名】：补全内容

【原文】
{original_text}

【已有拆解结果】
{parsed_result}
"""


def fill_missing_fields(
    config: SplitConfig,
    original_text: str,
    current_result: str,
    blank_fields: list[dict[str, str]],
    use_openai_lib: bool = False,
) -> str:
    """Use the current split model stack to fill placeholder fields."""
    if not blank_fields:
        return ""
    messages = [
        {
            "role": "system",
            "content": (
                "你是一个小说拆解结果补全助手。"
                "你只能补写指定字段，禁止重写整篇结果。"
                "输出中禁止出现“无”“无信息”“未提及”“不明”等空洞占位词。"
            ),
        },
        {
            "role": "user",
            "content": build_fill_prompt(original_text, current_result, blank_fields),
        },
    ]
    return call_model_with_messages(
        config,
        messages,
        use_openai_lib=use_openai_lib,
        progress_desc="空洞字段补全中",
    )


def post_process_remove_blanks(
    config: SplitConfig,
    original_text: str,
    parsed_result: str,
    use_openai_lib: bool = False,
) -> str:
    """Scan placeholder fields and replace them with conservative filled content."""
    blank_fields = scan_blank_fields(parsed_result)
    if not blank_fields:
        return parsed_result

    stats = get_active_split_stats()
    if stats is not None:
        stats.fill_triggered = True

    print(f"\n[后处理] 发现 {len(blank_fields)} 个空洞字段，触发定向补全：")
    for item in blank_fields:
        print(f"  · {item['raw_line']}")

    fill_result = fill_missing_fields(
        config,
        original_text,
        parsed_result,
        blank_fields,
        use_openai_lib=use_openai_lib,
    )

    updated_result = parsed_result
    for line in str(fill_result or "").splitlines():
        match = re.match(r"^【([^】]+)】[:：]\s*(.+)$", line.strip())
        if not match:
            continue
        field_name = match.group(1).strip()
        fill_value = match.group(2).strip()
        if not fill_value:
            continue
        updated_result = re.sub(
            rf"(【{re.escape(field_name)}】\s*[:：]\s*)(无|无信息|未提及|不明|暂无|N/A|null)\s*$",
            rf"\g<1>{fill_value}",
            updated_result,
            flags=re.IGNORECASE | re.MULTILINE,
        )
    return updated_result


def extract_stage_titles(result_text: str) -> dict[int, str]:
    """Extract stage title lines keyed by the chapter they start with."""
    defaults = {
        1: "第一阶段（起）：起势铺垫",
        4: "第二阶段（承）：冲突升级",
        7: "第三阶段（转）：反转爆发",
        9: "第四阶段（合）：结局收束",
    }
    patterns = (
        (1, r"(?m)^(第一阶段（起）：.*)$"),
        (4, r"(?m)^(第二阶段（承）：.*)$"),
        (7, r"(?m)^(第三阶段（转）：.*)$"),
        (9, r"(?m)^(第四阶段（合）：.*)$"),
    )
    stage_titles = dict(defaults)
    for start_chapter, pattern in patterns:
        match = re.search(pattern, result_text)
        if match:
            stage_titles[start_chapter] = match.group(1).strip()
    return stage_titles


def extract_plot_from_chapter_block(block_text: str) -> str:
    """Extract the plot paragraph from a single chapter block."""
    match = re.search(r"(?m)^-\s*剧情：(.+)$", block_text)
    return match.group(1).strip() if match else ""


def clamp_plot_text_length(plot_text: str, max_len: int = 200) -> str:
    """Clamp one-para plot text to max length while keeping sentence boundary when possible."""
    text = re.sub(r"\s+", "", str(plot_text or "").strip())
    if not text:
        return ""
    if len(text) <= max_len:
        return text

    sentence_parts = [part for part in re.split(r"(?<=[。！？!?])", text) if part.strip()]
    merged = ""
    for part in sentence_parts:
        candidate = f"{merged}{part}"
        if len(candidate) <= max_len:
            merged = candidate
        else:
            break

    if not merged:
        merged = text[:max_len]
        merged = re.sub(r"[，,、；;:：\s]+$", "", merged)
        if merged and merged[-1] not in "。！？!?":
            merged += "。"
        return merged

    if len(merged) < 80:
        tail_allowance = min(max_len - len(merged), len(text) - len(merged))
        if tail_allowance > 0:
            merged += text[len(merged):len(merged) + tail_allowance]
    return merged[:max_len]


def normalize_single_chapter_block(block_text: str, chapter_num: int) -> str:
    """Normalize a single generated chapter block into the fixed 4-line format."""
    text = sanitize_outline_bullets(str(block_text or "")).strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]

    plot = ""
    article_emotion = ""
    reader_emotion = ""
    rhythm = ""
    for line in lines:
        normalized = re.sub(r"^\s*-\s*", "", line)
        if normalized.startswith("剧情：") and not plot:
            plot = normalized.split("：", 1)[1].strip()
        elif normalized.startswith("文章情绪：") and not article_emotion:
            article_emotion = normalized.split("：", 1)[1].strip()
        elif normalized.startswith("读者情绪：") and not reader_emotion:
            reader_emotion = normalized.split("：", 1)[1].strip()
        elif normalized.startswith("本章节奏：") and not rhythm:
            rhythm = normalized.split("：", 1)[1].strip()

    plot = clamp_plot_text_length(plot, max_len=200)

    output_lines = [
        f"第{chapter_num}章：",
        f"- 剧情：{plot or '无'}",
        f"- 文章情绪：{article_emotion or '无'}",
        f"- 读者情绪：{reader_emotion or '无'}",
        f"- 本章节奏：{rhythm or '无'}",
    ]
    return "\n".join(output_lines)


def build_single_chapter_messages(
    chapter_num: int,
    chapter_title: str,
    chapter_content: str,
    stage_title: str,
    prev_anchors: list[str],
    next_anchors: list[str],
    retry_feedback: str = "",
) -> list[dict[str, str]]:
    """Build messages to rewrite one outline chapter from one original chapter only."""
    system_message = (
        "你是一个严格遵守格式的短篇小说拆解助手。"
        "你现在只重写【八、小说大纲】中的单个章节块。"
        "必须只输出这个章节块，不要输出阶段标题，不要输出其他章节，不要解释。"
        "剧情必须写成一段完整、细致、按时间顺序推进的摘要，不要使用“->”。"
    )

    user_lines = [
        f"请只输出拆解第{chapter_num}章，格式必须严格如下：",
        f"第{chapter_num}章：",
        "- 剧情：用一段完整、细致的中文摘要，约100-200字，按时间顺序讲清楚本章发生了什么，不要使用“->”",
        "- 文章情绪：",
        "- 读者情绪：",
        "- 本章节奏：",
        "",
        "严格规则：",
        f"1. 只能概括原文第{chapter_num}章，不得借用前后相邻章节的事件。",
        "2. “剧情”必须写成一个自然段，不能拆点，不能写成箭头链。",
        "3. 剧情至少覆盖：开场场景、冲突动作、关键变化、本章结果或尾钩。",
        "4. 只要原文没有明确写到，就不能提前剧透下一章内容。",
        f"5. 本章所属阶段：{stage_title}",
        f"原文第{chapter_num}章标题：{chapter_title or '无标题'}",
    ]
    current_anchors = build_chapter_anchor_snippets(chapter_content, max_snippets=4)
    if current_anchors:
        user_lines.append(f"本章可用锚点：{' / '.join(current_anchors)}")
    if prev_anchors:
        user_lines.append(f"禁止借用前一章锚点：{' / '.join(prev_anchors)}")
    if next_anchors:
        user_lines.append(f"禁止借用后一章锚点：{' / '.join(next_anchors)}")
    user_lines.extend([
        "",
        "原文第X章正文如下：".replace("X", str(chapter_num)),
        chapter_content,
    ])
    if retry_feedback.strip():
        user_lines.extend(["", "上次输出纠正要求：", retry_feedback.strip()])

    return [
        {"role": "system", "content": system_message},
        {"role": "user", "content": "\n".join(user_lines)},
    ]


OUTLINE_STAGE_TITLE_RE = re.compile(r"^\s*第?[一二三四1234]+\s*阶段.*[:：].*$")


def extract_outline_chapter_blocks(result_text: str, section_header: str = "【八、小说大纲】") -> dict[int, str]:
    """Extract existing outline chapter blocks from the current split result."""
    if section_header not in result_text:
        return {}

    _, _, outline_text = result_text.partition(section_header)
    chapter_blocks: dict[int, str] = {}
    current_num: int | None = None
    current_lines: list[str] = []

    def flush_current_block() -> None:
        nonlocal current_num, current_lines
        if current_num is not None and current_lines:
            chapter_blocks[current_num] = "\n".join(current_lines).strip()
        current_num = None
        current_lines = []

    for raw_line in outline_text.splitlines():
        line = raw_line.strip()
        chapter_match = re.match(r"^第\s*([0-9]{1,3})\s*章[:：]?\s*$", line)
        if chapter_match:
            flush_current_block()
            current_num = int(chapter_match.group(1))
            current_lines = [line]
            continue
        if OUTLINE_STAGE_TITLE_RE.match(line):
            flush_current_block()
            continue
        if current_num is not None:
            current_lines.append(line)

    flush_current_block()
    return chapter_blocks


def evaluate_outline_chapter_issues(
    block_text: str,
    chapter_num: int,
    chapter_map: dict[int, dict[str, str]],
) -> list[str]:
    """Evaluate whether one outline chapter block needs targeted rewriting."""
    if not block_text.strip():
        return ["缺少章节块"]

    plot = extract_plot_from_chapter_block(block_text)
    plot_issues: list[str] = []
    compact_len = len(re.sub(r"\s+", "", plot))
    sentence_like_count = len([s for s in re.split(r"[。！？!?；;]", plot) if s.strip()])
    clause_count = len([s for s in re.split(r"[，,、；;。！？!?]", plot) if s.strip()])
    if compact_len < 100:
        plot_issues.append(f"剧情过短（约{compact_len}字）")
    if compact_len > 200:
        plot_issues.append(f"剧情过长（约{compact_len}字）")
    if sentence_like_count < 2 and clause_count < 4:
        plot_issues.append(f"剧情层次过少（仅{clause_count}个有效分句）")
    plot_issues.extend(
        detect_plot_alignment_for_chapter(
            plot,
            chapter_num,
            {num: str(info.get('content', '')) for num, info in chapter_map.items()},
        )
    )
    return plot_issues


def find_problematic_outline_chapters(
    result_text: str,
    chapter_map: dict[int, dict[str, str]],
    section_header: str = "【八、小说大纲】",
) -> dict[int, list[str]]:
    """Return the chapter numbers whose current outline blocks fail local checks."""
    existing_blocks = extract_outline_chapter_blocks(result_text, section_header=section_header)
    problematic: dict[int, list[str]] = {}
    for chapter_num in range(1, 11):
        issues = evaluate_outline_chapter_issues(
            existing_blocks.get(chapter_num, ""),
            chapter_num,
            chapter_map,
        )
        if issues:
            problematic[chapter_num] = issues
    return problematic


def rewrite_outline_chapters_individually(
    config: SplitConfig,
    base_result: str,
    original_chapters: list[dict[str, str | int]],
    use_openai_lib: bool = False,
    max_retries_per_chapter: int = 2,
) -> str:
    """Rewrite chapter outline blocks one by one to reduce cross-chapter drift."""
    if len(original_chapters) != 10:
        return base_result

    stage_titles = extract_stage_titles(base_result)
    stage_for_chapter = {
        1: stage_titles[1], 2: stage_titles[1], 3: stage_titles[1],
        4: stage_titles[4], 5: stage_titles[4], 6: stage_titles[4],
        7: stage_titles[7], 8: stage_titles[7],
        9: stage_titles[9], 10: stage_titles[9],
    }
    chapter_map = {
        int(chapter["number"]): {
            "title": str(chapter.get("title", "")).strip(),
            "content": str(chapter.get("content", "")).strip(),
        }
        for chapter in original_chapters
    }
    existing_blocks = extract_outline_chapter_blocks(base_result, section_header="【八、小说大纲】")
    problematic_chapters = find_problematic_outline_chapters(base_result, chapter_map)
    stats = get_active_split_stats()

    chapter_blocks: list[str] = []
    for chapter_num in range(1, 11):
        if chapter_num not in problematic_chapters and chapter_num in existing_blocks:
            chapter_blocks.append(existing_blocks[chapter_num])
            continue

        content = chapter_map.get(chapter_num, {}).get("content", "")
        title = chapter_map.get(chapter_num, {}).get("title", "")
        prev_anchors = build_chapter_anchor_snippets(chapter_map.get(chapter_num - 1, {}).get("content", ""), max_snippets=3)
        next_anchors = build_chapter_anchor_snippets(chapter_map.get(chapter_num + 1, {}).get("content", ""), max_snippets=3)
        retry_feedback = ""
        if chapter_num in problematic_chapters:
            retry_feedback = "请仅重写本章，并修正以下问题：\n- " + "\n- ".join(problematic_chapters[chapter_num])
        block_text = existing_blocks.get(chapter_num, "")

        for attempt in range(max_retries_per_chapter + 1):
            if stats is not None:
                stats.mark_chapter_rewrite(chapter_num)
            messages = build_single_chapter_messages(
                chapter_num=chapter_num,
                chapter_title=title,
                chapter_content=content,
                stage_title=stage_for_chapter[chapter_num],
                prev_anchors=prev_anchors,
                next_anchors=next_anchors,
                retry_feedback=retry_feedback,
            )
            raw_block = call_model_with_messages(
                config,
                messages,
                use_openai_lib=use_openai_lib,
                progress_desc=f"重写第{chapter_num}章",
            )
            block_text = normalize_single_chapter_block(raw_block, chapter_num)
            chapter_issues = evaluate_outline_chapter_issues(block_text, chapter_num, chapter_map)
            if not chapter_issues:
                break
            if attempt < max_retries_per_chapter:
                retry_feedback = "请仅重写本章，并修正以下问题：\n- " + "\n- ".join(chapter_issues)

        chapter_blocks.append(block_text)

    outline_lines: list[str] = []
    for chapter_num in range(1, 11):
        if chapter_num in stage_titles:
            outline_lines.append(stage_titles[chapter_num])
            outline_lines.append("")
        outline_lines.append(chapter_blocks[chapter_num - 1])
        if chapter_num != 10:
            outline_lines.append("")

    outline_text = "\n".join(outline_lines).strip()
    if "【八、小说大纲】" not in base_result:
        return base_result

    prefix, _, _ = base_result.partition("【八、小说大纲】")
    rebuilt = prefix.rstrip() + "\n\n【八、小说大纲】\n" + outline_text + "\n"
    return rebuilt


def load_hook_tags() -> list[dict]:
    """Load hook tag library from the local JSON file."""
    if not HOOK_TAGS_PATH.exists():
        return []

    try:
        data = json.loads(HOOK_TAGS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []

    raw_tags = data.get("tags", []) if isinstance(data, dict) else data
    return [tag for tag in raw_tags if isinstance(tag, dict)]


def build_tag_lookup(tags: list[dict]) -> dict[str, dict]:
    """Build exact lookup from canonical names and aliases."""
    lookup: dict[str, dict] = {}
    for tag_obj in tags:
        tag_name = str(tag_obj.get("tag", "")).strip()
        normalized_tag_name = normalize_search_text(tag_name)
        if normalized_tag_name and normalized_tag_name not in lookup:
            lookup[normalized_tag_name] = tag_obj

        for alias in tag_obj.get("aliases", []) or []:
            normalized_alias = normalize_search_text(alias)
            if normalized_alias and normalized_alias not in lookup:
                lookup[normalized_alias] = tag_obj
    return lookup


def build_hook_tag_doc_frequency(tags: list[dict]) -> tuple[collections.Counter[str], int]:
    """Build lightweight document frequency for local retrieval."""
    doc_frequency: collections.Counter[str] = collections.Counter()
    for tag_obj in tags:
        searchable_parts = [
            str(tag_obj.get("tag", "")).strip(),
            str(tag_obj.get("category", "")).strip(),
            str(tag_obj.get("description", "")).strip(),
            *[str(alias).strip() for alias in tag_obj.get("aliases", []) or [] if str(alias).strip()],
        ]
        searchable_text = " ".join(part for part in searchable_parts if part)
        if not searchable_text:
            continue
        for gram in set(build_text_ngrams(searchable_text).keys()):
            doc_frequency[gram] += 1
    return doc_frequency, max(1, len(tags))


def build_semantic_text_units(tag_obj: dict) -> list[str]:
    """Build the semantic text used for core-tag matching."""
    tag_name = str(tag_obj.get("tag", "")).strip()
    description = str(tag_obj.get("description", "")).strip()
    text_units = [tag_name] if tag_name else []
    if description:
        text_units.append(description)
    return text_units


def build_semantic_query_text(source_text: str) -> str:
    """Prefer structured core-tag text; otherwise fall back to the source text itself."""
    source = str(source_text or "").strip()
    if not source:
        return ""

    parts: list[str] = []
    for pattern in [
        r"【男/女频】\s*[:：]\s*(.+)",
        r"【题材】\s*[:：]\s*(.+)",
        r"【核心梗】\s*[:：]\s*(.+)",
        r"【核心冲突】\s*[:：]\s*(.+)",
        r"【核心冲突场景】\s*[:：]\s*(.+)",
        r"【一句话卖点】\s*[:：]\s*(.+)",
        r"【开场冲突】\s*[:：]\s*(.+)",
        r"【主线事件】\s*[:：]\s*(.+)",
    ]:
        match = re.search(pattern, source)
        if match:
            value = match.group(1).strip()
            if value and value != "无":
                parts.append(value)

    if not parts:
        parts.append(source[:1200])

    return re.sub(r"\s+", " ", " ".join(parts)).strip()


def load_hook_tag_embedding_index() -> tuple[list[dict], object] | tuple[None, None]:
    """Load the precomputed tag embedding index if available."""
    if not HOOK_TAG_SEMANTIC_RETRIEVAL_ENABLED or not HOOK_TAG_EMBEDDINGS_PATH.exists():
        return None, None

    try:
        with open(HOOK_TAG_EMBEDDINGS_PATH, "rb") as f:
            data = pickle.load(f)
    except (OSError, pickle.PickleError, EOFError, AttributeError, ValueError, ImportError, ModuleNotFoundError):
        return None, None

    metadata = data.get("metadata")
    embeddings = data.get("embeddings")
    if not isinstance(metadata, list) or embeddings is None:
        return None, None
    if len(metadata) != len(embeddings):
        return None, None
    return metadata, embeddings


def cosine_similarity_list(query_vector: list[float], target_vector: list[float]) -> float:
    """Compute cosine similarity without introducing a hard numpy dependency here."""
    numerator = 0.0
    left_norm = 0.0
    right_norm = 0.0
    for left, right in zip(query_vector, target_vector):
        left_value = float(left)
        right_value = float(right)
        numerator += left_value * right_value
        left_norm += left_value * left_value
        right_norm += right_value * right_value
    if left_norm <= 0.0 or right_norm <= 0.0:
        return 0.0
    return numerator / math.sqrt(left_norm * right_norm)


def get_hook_tag_semantic_embedder():
    """Lazy-load the BGE-M3 encoder used by the standalone embedding script."""
    global HOOK_TAG_SEMANTIC_EMBEDDER, HOOK_TAG_SEMANTIC_EMBEDDER_FAILED

    if HOOK_TAG_SEMANTIC_EMBEDDER is not None:
        return HOOK_TAG_SEMANTIC_EMBEDDER
    if HOOK_TAG_SEMANTIC_EMBEDDER_FAILED:
        return None

    try:
        import torch
        import torch.nn.functional as torch_f
        from transformers import AutoModel, AutoTokenizer
    except ImportError:
        HOOK_TAG_SEMANTIC_EMBEDDER_FAILED = True
        return None

    class HookTagSemanticEmbedder:
        def __init__(self, model_name: str = "BAAI/bge-m3"):
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            self.tokenizer = AutoTokenizer.from_pretrained(model_name)
            self.model = AutoModel.from_pretrained(model_name).to(self.device)
            self.model.eval()
            self.torch_f = torch_f
            self.torch = torch

        def encode(self, text: str) -> list[float]:
            inputs = self.tokenizer(
                [text],
                padding=True,
                truncation=True,
                max_length=512,
                return_tensors="pt",
            ).to(self.device)
            with self.torch.no_grad():
                outputs = self.model(**inputs)
                embeddings = outputs.last_hidden_state[:, 0]
                embeddings = self.torch_f.normalize(embeddings, p=2, dim=1)
            return embeddings[0].detach().cpu().tolist()

    try:
        HOOK_TAG_SEMANTIC_EMBEDDER = HookTagSemanticEmbedder()
    except Exception:
        HOOK_TAG_SEMANTIC_EMBEDDER_FAILED = True
        return None

    return HOOK_TAG_SEMANTIC_EMBEDDER


def build_embedding_lookup(indexed_metadata: list[dict], indexed_embeddings: object) -> dict[str, tuple[dict, object]]:
    """Map tag name to its precomputed semantic vector row."""
    lookup: dict[str, tuple[dict, object]] = {}
    for meta, embedding in zip(indexed_metadata, indexed_embeddings):
        tag_name = str(meta.get("tag", "")).strip()
        if tag_name and tag_name not in lookup:
            lookup[tag_name] = (meta, embedding)
    return lookup


def score_hook_tag(
    source_text: str,
    source_ngrams: collections.Counter[str],
    tag_obj: dict,
    doc_frequency: collections.Counter[str],
    total_docs: int,
) -> float:
    """Score a tag against the provided text using exact hits plus light fuzzy overlap."""
    normalized_source = normalize_search_text(source_text)
    tag_name = str(tag_obj.get("tag", "")).strip()
    description = str(tag_obj.get("description", "")).strip()
    aliases = [str(alias).strip() for alias in tag_obj.get("aliases", []) or [] if str(alias).strip()]

    score = 0.0
    for candidate, weight in [(tag_name, 30.0), *[(alias, 20.0) for alias in aliases]]:
        normalized_candidate = normalize_search_text(candidate)
        if not normalized_candidate:
            continue
        if normalized_candidate in normalized_source:
            score += weight
        else:
            score += min(count_overlap_hits(source_ngrams, candidate) * (weight / 8.0), weight * 0.6)

    if description:
        score += min(count_overlap_hits(source_ngrams, description) * 1.5, 8.0)

    tag_ngrams = build_text_ngrams(" ".join([tag_name, description, *aliases]))
    for gram, gram_weight in tag_ngrams.items():
        hits = source_ngrams.get(gram, 0)
        if hits <= 0:
            continue
        inverse_doc_freq = math.log((total_docs + 1) / (doc_frequency.get(gram, 0) + 1)) + 1.0
        score += min(hits, 3) * min(gram_weight, 2) * inverse_doc_freq

    return score


def retrieve_relevant_hook_tags(novel_text: str, tags: list[dict], top_k: int = 12) -> list[dict]:
    """Recall locally relevant hook tags as a fallback, not as the primary authority."""
    normalized_novel = normalize_search_text(novel_text)
    if not normalized_novel or not tags:
        return []

    indexed_metadata, indexed_embeddings = load_hook_tag_embedding_index()
    semantic_embedder = get_hook_tag_semantic_embedder() if indexed_metadata is not None else None
    if indexed_metadata is not None and indexed_embeddings is not None and semantic_embedder is not None:
        query_text = build_semantic_query_text(novel_text)
        if query_text:
            query_vector = semantic_embedder.encode(query_text)
            query_ngrams = build_text_ngrams(query_text)
            embedding_lookup = build_embedding_lookup(indexed_metadata, indexed_embeddings)
            scored_candidates: list[tuple[float, int, dict]] = []

            for index, tag_obj in enumerate(tags):
                tag_name = str(tag_obj.get("tag", "")).strip()
                target = embedding_lookup.get(tag_name)
                if not tag_name or target is None:
                    continue

                meta, embedding = target
                semantic_score = cosine_similarity_list(query_vector, list(embedding))
                overlap_bonus = min(
                    count_overlap_hits(query_ngrams, " ".join(build_semantic_text_units(meta))) * 0.15,
                    0.2,
                )
                exact_bonus = 0.0
                if normalize_search_text(tag_name) in normalized_novel:
                    exact_bonus += 0.12

                final_score = semantic_score + overlap_bonus + exact_bonus
                if final_score > 0.15:
                    scored_candidates.append((final_score, index, tag_obj))

            if scored_candidates:
                scored_candidates.sort(key=lambda item: (-item[0], item[1]))
                selected: list[dict] = []
                consumed_groups: set[int] = set()
                seen_names: set[str] = set()
                dedup_groups = [
                    {"假戏真做", "协议结婚", "先婚后爱", "契约恋爱", "契约情人", "契约婚恋"},
                    {"互相救赎", "双向救赎", "单向救赎"},
                    {"霸总", "霸总掠夺", "豪门世家", "豪门恩怨"},
                    {"人设反转", "信息差", "真假千金"},
                    {"打脸虐渣", "虐渣"},
                ]

                for _, _, tag_obj in scored_candidates:
                    tag_name = str(tag_obj.get("tag", "")).strip()
                    if not tag_name or tag_name in seen_names or tag_name in BACKGROUND_ONLY_TAGS:
                        continue
                    group_index = next((idx for idx, group in enumerate(dedup_groups) if tag_name in group), None)
                    if group_index is not None and group_index in consumed_groups:
                        continue
                    selected.append(tag_obj)
                    seen_names.add(tag_name)
                    if group_index is not None:
                        consumed_groups.add(group_index)
                    if len(selected) >= top_k:
                        break

                if selected:
                    return selected

    novel_ngrams = build_text_ngrams(novel_text)
    doc_frequency, total_docs = build_hook_tag_doc_frequency(tags)
    scored_candidates: list[tuple[float, int, dict]] = []

    for index, tag_obj in enumerate(tags):
        score = score_hook_tag(normalized_novel, novel_ngrams, tag_obj, doc_frequency, total_docs)
        if score > 0:
            scored_candidates.append((score, index, tag_obj))

    scored_candidates.sort(key=lambda item: (-item[0], item[1]))
    selected: list[dict] = []
    consumed_groups: set[int] = set()
    seen_names: set[str] = set()
    dedup_groups = [
        {"假戏真做", "协议结婚", "先婚后爱", "契约恋爱", "契约情人", "契约婚恋"},
        {"互相救赎", "双向救赎", "单向救赎"},
        {"霸总", "霸总掠夺", "豪门世家", "豪门恩怨"},
        {"人设反转", "信息差", "真假千金"},
        {"打脸虐渣", "虐渣"},
    ]

    for _, _, tag_obj in scored_candidates:
        tag_name = str(tag_obj.get("tag", "")).strip()
        if not tag_name or tag_name in seen_names or tag_name in BACKGROUND_ONLY_TAGS:
            continue
        group_index = next((idx for idx, group in enumerate(dedup_groups) if tag_name in group), None)
        if group_index is not None and group_index in consumed_groups:
            continue
        selected.append(tag_obj)
        seen_names.add(tag_name)
        if group_index is not None:
            consumed_groups.add(group_index)
        if len(selected) >= top_k:
            break

    return selected


def extract_ai_core_tag_texts(result_text: str) -> list[str]:
    """Extract AI raw core-tag phrases from the output text."""
    match = re.search(r"【核心梗】\s*[:：]\s*(.+)", result_text)
    if not match:
        return []

    raw_value = match.group(1).strip()
    if not raw_value or raw_value == "无":
        return []

    return [
        part.strip()
        for part in re.split(r"[、,，/；;|]+", raw_value)
        if part.strip()
    ]


def make_virtual_tag(tag_name: str) -> dict:
    """Create a lightweight tag object for an AI raw label kept as-is."""
    return {"tag": str(tag_name).strip(), "category": "AI原词", "_virtual": True}


def is_generic_ai_core_tag(tag_name: str) -> bool:
    """Filter out background-only tags and single-char terms. Preserve generic but meaningful tags like 甜宠 as virtual tags."""
    normalized_name = normalize_search_text(tag_name)
    if not normalized_name:
        return True
    # 分层过滤：背景词必须过滤，单字词过滤；通用词汇保留为虚拟标签
    background_terms = {normalize_search_text(name) for name in BACKGROUND_ONLY_TAGS}
    return normalized_name in background_terms or len(normalized_name) <= 1


def text_contains_any(text: str, terms: set[str]) -> bool:
    """Whether normalized text contains any term from the provided set."""
    normalized_text = normalize_search_text(text)
    if not normalized_text:
        return False
    return any(normalize_search_text(term) in normalized_text for term in terms if normalize_search_text(term))


def passes_directional_tag_guard(tag_name: str, context_text: str) -> bool:
    """Require explicit relationship direction before keeping chase-fire tags."""
    if tag_name == "追妻火葬场":
        return (
            text_contains_any(context_text, CHASE_WIFE_HURT_MARKERS)
            and text_contains_any(context_text, CHASE_WIFE_ACTION_MARKERS)
            and text_contains_any(context_text, CHASE_WIFE_SUBJECT_MARKERS)
            and text_contains_any(context_text, CHASE_WIFE_TARGET_MARKERS)
        )

    if tag_name == "追夫火葬场":
        return (
            text_contains_any(context_text, CHASE_HUSBAND_HURT_MARKERS)
            and text_contains_any(context_text, CHASE_HUSBAND_ACTION_MARKERS)
            and text_contains_any(context_text, CHASE_HUSBAND_SUBJECT_MARKERS)
            and text_contains_any(context_text, CHASE_HUSBAND_TARGET_MARKERS)
        )

    if tag_name == "带球跑":
        return text_contains_any(context_text, PREGNANCY_MARKERS) and text_contains_any(context_text, RUNAWAY_MARKERS)

    if tag_name in {"契约情人", "契约恋爱", "契约婚恋"}:
        has_contract = text_contains_any(context_text, CONTRACT_RELATION_MARKERS)
        if tag_name == "契约情人":
            return has_contract and text_contains_any(context_text, LOVER_RELATION_MARKERS)
        if tag_name == "契约婚恋":
            return has_contract and text_contains_any(context_text, MARRIAGE_MARKERS)
        return has_contract

    if tag_name == "霸总掠夺":
        return text_contains_any(context_text, CEO_IDENTITY_MARKERS) and text_contains_any(context_text, DOMINANT_ROMANCE_MARKERS)

    if tag_name == "霸总":
        return text_contains_any(context_text, CEO_IDENTITY_MARKERS)

    return True


def canonicalize_ai_core_tags(ai_core_tags: list[str], tags: list[dict]) -> list[dict]:
    """Weak-reference mapping: exact alias maps to canonical tag, otherwise preserve AI raw wording."""
    if not ai_core_tags:
        return []

    tag_lookup = build_tag_lookup(tags)
    normalized_seen: set[str] = set()
    final_tags: list[dict] = []

    for raw_tag in ai_core_tags:
        raw_name = str(raw_tag).strip()
        if not raw_name:
            continue

        normalized_raw = normalize_search_text(raw_name)
        if not normalized_raw:
            continue

        matched = tag_lookup.get(normalized_raw)
        if matched is None:
            mapped_name = AI_TAG_PHRASE_MAP.get(raw_name)
            if mapped_name:
                matched = tag_lookup.get(normalize_search_text(mapped_name))

        if matched is not None:
            candidate = matched
            candidate_name = str(matched.get("tag", "")).strip()
        else:
            if is_generic_ai_core_tag(raw_name):
                continue
            candidate = make_virtual_tag(raw_name)
            candidate_name = raw_name

        normalized_name = normalize_search_text(candidate_name)
        if normalized_name in normalized_seen:
            continue

        final_tags.append(candidate)
        normalized_seen.add(normalized_name)

    return final_tags


def classify_tag_strength(tag_obj: dict) -> str:
    """Classify final-tag usefulness with a lightweight heuristic."""
    tag_name = str(tag_obj.get("tag", "")).strip()
    category = str(tag_obj.get("category", "")).strip()

    if tag_obj.get("_virtual"):
        return "strong"
    if tag_name in BACKGROUND_ONLY_TAGS:
        return "background"
    if tag_name in {"假戏真做", "先婚后爱", "协议结婚", "久别重逢", "打脸虐渣", "公开处刑", "重生", "强反转", "微悬疑"}:
        return "strong"
    if tag_name in {"互相救赎", "双向救赎", "单向救赎", "为女撑腰", "信息差", "人设反转", "真假千金", "婚姻背叛"}:
        return "emotional"
    if tag_name in {"霸总", "霸总掠夺", "豪门世家", "豪门恩怨", "带娃逼宫", "破镜重圆"}:
        return "supporting"
    if category == "感情梗":
        return "strong"
    if category in {"爽点梗", "人设梗"}:
        return "emotional"
    if category == "题材梗":
        return "supporting"
    return "supporting"


def deduplicate_hook_tags(scored_tags: list[tuple[float, int, dict]], top_k: int) -> list[dict]:
    """Deduplicate overlapping tags while preserving priority order."""
    selected: list[dict] = []
    seen_names: set[str] = set()
    consumed_groups: set[int] = set()
    dedup_groups = [
        {"假戏真做", "协议结婚", "先婚后爱", "契约恋爱", "契约情人", "契约婚恋"},
        {"互相救赎", "双向救赎", "单向救赎"},
        {"霸总", "霸总掠夺", "豪门世家", "豪门恩怨"},
        {"人设反转", "信息差", "真假千金"},
        {"打脸虐渣", "虐渣"},
    ]

    for _, _, tag_obj in sorted(scored_tags, key=lambda item: (-item[0], item[1])):
        tag_name = str(tag_obj.get("tag", "")).strip()
        if not tag_name or tag_name in seen_names:
            continue
        group_index = next((idx for idx, group in enumerate(dedup_groups) if tag_name in group), None)
        if group_index is not None and group_index in consumed_groups:
            continue
        selected.append(tag_obj)
        seen_names.add(tag_name)
        if group_index is not None:
            consumed_groups.add(group_index)
        if len(selected) >= top_k:
            break
    return selected


def filter_final_core_tags(candidate_tags: list[dict], top_k: int = 4) -> list[dict]:
    """Keep 3-4 readable core tags with AI-first priority."""
    weighted_candidates: list[tuple[float, int, dict]] = []
    supporting_count = 0

    for index, tag in enumerate(candidate_tags):
        tag_name = str(tag.get("tag", "")).strip()
        if not tag_name:
            continue

        strength = classify_tag_strength(tag)
        if strength == "background":
            continue

        if tag.get("_virtual"):
            weight = 28.0 - index * 0.1
        elif strength == "strong":
            weight = 24.0 - index * 0.1
        elif strength == "emotional":
            weight = 18.0 - index * 0.1
        else:
            if supporting_count >= 1:
                continue
            weight = 12.0 - index * 0.1
            supporting_count += 1

        weighted_candidates.append((weight, index, tag))

    return deduplicate_hook_tags(weighted_candidates, max(1, min(4, top_k)))


def calibrate_hook_tags(
    ai_result_text: str,
    local_tags: list[dict],
    all_tags: list[dict],
    top_k: int = 6,
) -> tuple[list[dict], list[dict], list[dict]]:
    """AI-first calibration: preserve AI wording, use local tags only to fill obvious gaps."""
    ai_tags = filter_final_core_tags(
        [
            tag
            for tag in canonicalize_ai_core_tags(extract_ai_core_tag_texts(ai_result_text), all_tags)
            if passes_directional_tag_guard(str(tag.get("tag", "")).strip(), ai_result_text)
        ],
        top_k=min(4, top_k),
    )
    local_mainline_tags = filter_final_core_tags(
        [
            tag
            for tag in local_tags
            if passes_directional_tag_guard(str(tag.get("tag", "")).strip(), ai_result_text)
        ],
        top_k=min(4, top_k),
    )

    if not ai_tags:
        return local_mainline_tags, [], local_mainline_tags

    final_tags = list(ai_tags)
    seen_names = {
        normalize_search_text(str(tag.get("tag", "")).strip())
        for tag in final_tags
        if str(tag.get("tag", "")).strip()
    }
    if len(final_tags) < min(4, top_k):
        for tag in local_mainline_tags:
            tag_name = str(tag.get("tag", "")).strip()
            normalized_name = normalize_search_text(tag_name)
            if not tag_name or not normalized_name or normalized_name in seen_names:
                continue
            final_tags.append(tag)
            seen_names.add(normalized_name)
            if len(final_tags) >= min(4, top_k):
                break

    return final_tags, ai_tags, local_mainline_tags


def build_calibrated_hook_tags_header(final_tags: list[dict], ai_tags: list[dict], local_tags: list[dict]) -> str:
    """Format calibrated tags and sources for optional debugging."""
    def names(tags_list: list[dict]) -> str:
        return "、".join(str(tag.get("tag", "")).strip() for tag in tags_list if str(tag.get("tag", "")).strip()) or "无"

    return "\n".join([
        "【校准后核心梗标签】",
        f"最终保留：{names(final_tags)}",
        f"AI原始保留：{names(ai_tags)}",
        f"本地兜底召回：{names(local_tags)}",
    ]).strip()


def should_override_ai_core_tags(ai_tags: list[dict], final_tags: list[dict]) -> bool:
    """Override only when normalization/fallback materially changes the final list."""
    if not final_tags:
        return False
    if not ai_tags:
        return True

    ai_names = [str(tag.get("tag", "")).strip() for tag in ai_tags if str(tag.get("tag", "")).strip()]
    final_names = [str(tag.get("tag", "")).strip() for tag in final_tags if str(tag.get("tag", "")).strip()]
    return ai_names != final_names


def replace_core_tag_line(result_text: str, final_tags: list[dict]) -> str:
    """Rewrite the core-tag line using the provided tag list."""
    if not result_text or not final_tags:
        return result_text

    final_names = "、".join(
        str(tag.get("tag", "")).strip()
        for tag in final_tags
        if str(tag.get("tag", "")).strip()
    ).strip()
    if not final_names:
        return result_text

    updated_text, replaced = re.subn(
        r"(【核心梗】\s*[:：]\s*)(.+)",
        rf"\1{final_names}",
        result_text,
        count=1,
    )
    return updated_text if replaced else result_text


def apply_calibrated_core_tags(result_text: str, final_tags: list[dict], ai_tags: list[dict]) -> str:
    """Apply AI-first calibration result back to the output text."""
    if not should_override_ai_core_tags(ai_tags, final_tags):
        return result_text
    return replace_core_tag_line(result_text, final_tags)


def choose_ai_core_tags(ai_result_text: str, all_tags: list[dict], top_k: int = 4) -> tuple[list[dict], list[str]]:
    """Choose final tags from AI output with weak-reference normalization only."""
    ai_raw_tags = extract_ai_core_tag_texts(ai_result_text)
    ai_tags = filter_final_core_tags(
        [
            tag
            for tag in canonicalize_ai_core_tags(ai_raw_tags, all_tags)
            if passes_directional_tag_guard(str(tag.get("tag", "")).strip(), ai_result_text)
        ],
        top_k=min(4, top_k),
    )
    return ai_tags, ai_raw_tags


def resolve_final_core_tags(
    ai_result_text: str,
    novel_text: str,
    all_tags: list[dict],
    top_k: int = 4,
) -> tuple[str, list[dict], list[dict]]:
    """Resolve final core tags with AI-first priority and local fallback."""
    local_tags = retrieve_relevant_hook_tags(
        ai_result_text or novel_text,
        all_tags,
        top_k=max(3, min(top_k, HOOK_TAG_RETRIEVAL_TOP_K)),
    )
    final_tags, ai_tags, local_mainline_tags = calibrate_hook_tags(
        ai_result_text,
        local_tags,
        all_tags,
        top_k=top_k,
    )
    return replace_core_tag_line(ai_result_text, final_tags), ai_tags, local_mainline_tags


def print_api_presets() -> None:
    """Print all available API presets."""
    print("\n可用 API 预设配置：")
    print("=" * 60)
    for name, preset in API_PRESETS.items():
        default_mark = " (默认)" if (
            preset["url"] == DEFAULT_BASE_URL and preset["model"] == DEFAULT_MODEL
        ) else ""
        print(f"\n{name}{default_mark}:")
        print(f"  URL: {preset['url']}")
        print(f"  Model: {preset['model']}")
        print(f"  API Key Env: {preset['api_key_env']}")
    print("=" * 60)


def resolve_api_key(args: argparse.Namespace) -> str:
    """Resolve API key with CLI > preset env > global env > default order."""
    if args.api_key:
        return args.api_key

    preset_name = args.api_preset or "volcengine"
    preset = API_PRESETS.get(preset_name, {})
    preset_api_key_env = preset.get("api_key_env")
    if preset_api_key_env:
        preset_api_key = os.getenv(preset_api_key_env, "").strip()
        if preset_api_key:
            return preset_api_key

    preset_default_api_key = str(preset.get("default_api_key", "")).strip()
    if preset_default_api_key:
        return preset_default_api_key

    global_api_key = os.getenv("NOVEL_SPLIT_API_KEY", "").strip()
    if global_api_key:
        return global_api_key

    return DEFAULT_API_KEY


def wrap_text(text: str, width: int = 88) -> str:
    """Simple text wrapper for human-friendly terminal output."""
    lines = []
    for paragraph in text.splitlines():
        if not paragraph.strip():
            lines.append("")
            continue
        lines.extend(
            textwrap.wrap(
                paragraph,
                width=width,
                break_long_words=False,
                break_on_hyphens=False,
            )
        )
    return "\n".join(lines)


def sanitize_outline_bullets(text: str) -> str:
    """Normalize malformed outline bullets returned by the model."""
    if not text:
        return text

    replacements = (
        (r"(?m)^\s*-\s*(【男/女频】\s*[:：])", r"\1"),
        (r"(?m)^\s*-\s*(【题材】\s*[:：])", r"\1"),
        (r"(?m)^\s*-\s*(【核心梗】\s*[:：])", r"\1"),
        (r"(?m)^\s*-\s*(【核心冲突】\s*[:：])", r"\1"),
        (r"(?m)^\s*-\s*(【核心冲突场景】\s*[:：])", r"\1"),
        (r"(?m)^\s*-\s*(【关系总述】\s*[:：])", r"\1"),
        (r"(?m)^\s*-\s*(【核心人物】\s*[:：]?)", r"\1"),
        (r"(?m)^\s*-\s*(【核心关系】\s*[:：]?)", r"\1"),
        (r"(?m)^\s*-\s*(【开场冲突】\s*[:：])", r"\1"),
        (r"(?m)^\s*-\s*(【主角画像】\s*[:：])", r"\1"),
        (r"(?m)^\s*-\s*(【主线事件】\s*[:：])", r"\1"),
        (r"(?m)^\s*-\s*(【结局】\s*[:：])", r"\1"),
        (r"(?m)^-\s*[O0o○◦●]\s*(剧情：)", r"- \1"),
        (r"(?m)^-\s*[O0o○◦●]\s*(文章情绪：)", r"- \1"),
        (r"(?m)^-\s*[O0o○◦●]\s*(读者情绪：)", r"- \1"),
        (r"(?m)^-\s*[O0o○◦●]\s*(本章节奏：)", r"- \1"),
    )

    normalized = text
    for pattern, replacement in replacements:
        normalized = re.sub(pattern, replacement, normalized)
    return normalized


def extract_single_field(result_text: str, label: str) -> str:
    match = re.search(rf"{re.escape(label)}\s*[:：]\s*(.+)", result_text)
    return match.group(1).strip() if match else ""


def extract_relationship_data_from_result(result_text: str) -> dict:
    text = sanitize_outline_bullets(str(result_text or ""))
    summary = extract_single_field(text, "【关系总述】")

    section_match = re.search(
        r"【六、人物关系】([\s\S]*?)(?:\n\s*【七、人物小传】|\n\s*1\.\s*核心主角|\n\s*核心主角|\n\s*2\.\s*核心反派|$)",
        text,
    )
    section = section_match.group(1) if section_match else ""
    lines = [line.strip() for line in section.splitlines() if line.strip()]

    characters: list[dict] = []
    relationships: list[dict] = []
    mode = ""
    for line in lines:
        if line.startswith("【关系总述】"):
            continue
        if line.startswith("【核心人物】"):
            mode = "characters"
            continue
        if line.startswith("【核心关系】"):
            mode = "relationships"
            continue
        if not line.startswith("-"):
            continue

        content = line[1:].strip()
        if mode == "characters":
            parts = [part.strip() for part in content.split("｜")]
            if len(parts) < 4:
                continue
            name, role, group, traits_text = parts[:4]
            traits = [item.strip() for item in re.split(r"[、,，/]", traits_text) if item.strip()]
            characters.append(
                {
                    "id": str(len(characters) + 1),
                    "name": name,
                    "description": f"{role}；{'、'.join(traits)}" if traits else role,
                    "group": group,
                    "role_function": role,
                    "traits": traits,
                }
            )
        elif mode == "relationships":
            left, sep, right = content.partition("：")
            if not sep:
                left, sep, right = content.partition(":")
            if not sep:
                continue
            source_target = [item.strip() for item in re.split(r"\s*[×xX]\s*", left) if item.strip()]
            if len(source_target) != 2:
                continue
            relation, desc_sep, description = right.partition("；")
            if not desc_sep:
                relation, desc_sep, description = right.partition(";")
            relationships.append(
                {
                    "source": source_target[0],
                    "target": source_target[1],
                    "relation": relation.strip(),
                    "description": description.strip() if desc_sep else right.strip(),
                }
            )

    return {
        "characters": characters,
        "relationships": relationships,
        "relationship_summary": summary,
    }


def build_sidecar_payload(result_text: str) -> dict:
    return {
        "target_audience": extract_single_field(result_text, "【男/女频】"),
        "genre": extract_single_field(result_text, "【题材】"),
        "core_conflict_scene": extract_single_field(result_text, "【核心冲突场景】"),
        "relationship_data": extract_relationship_data_from_result(result_text),
    }


def save_sidecar_json(output_path: str, payload: dict) -> str:
    sidecar_path = f"{output_path}.relationship.json"
    Path(sidecar_path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return sidecar_path


def save_output(output_path: str, content: str) -> None:
    """Save text content to a UTF-8 file."""
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    if HAS_TQDM:
        with tqdm(total=100, desc="保存结果", unit="%", colour="blue") as pbar:
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(content)
                pbar.update(100)
    else:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(content)


def build_output_path(input_path: Optional[str], output_path: Optional[str] = None) -> Optional[str]:
    """Build output file path, respecting an explicit output destination."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if output_path:
        return str(Path(output_path).expanduser())

    if input_path:
        input_file = Path(input_path)
        return str(OUTPUT_DIR / f"{input_file.stem}_拆解结果.txt")

    timestamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    return str(OUTPUT_DIR / f"result_{timestamp}.txt")


def list_input_files() -> list[Path]:
    """List candidate input files under the input directory."""
    if not INPUT_DIR.exists():
        return []
    return sorted(
        [
            path
            for path in INPUT_DIR.iterdir()
            if path.is_file() and path.suffix.lower() in {".txt", ".docx", ".md"}
        ],
        key=lambda path: path.name.lower(),
    )


def print_input_files() -> None:
    """Print available files under the input directory."""
    files = list_input_files()
    print(f"\ninput 文件夹：{INPUT_DIR}")
    if not files:
        print("当前没有可用文件，请先把 .txt / .docx / .md 文件放进 input 文件夹。")
        return

    print("可用输入文件：")
    for index, path in enumerate(files, start=1):
        print(f"  {index}. {path.name}")


def resolve_input_path(input_value: Optional[str]) -> Optional[str]:
    """Resolve CLI input to an actual file path, preferring the input directory."""
    if not input_value:
        return None

    raw_text = str(input_value).strip()
    if not raw_text:
        return None

    raw_path = Path(raw_text).expanduser()
    if raw_path.exists():
        return str(raw_path.resolve())

    candidate = INPUT_DIR / raw_text
    if candidate.exists():
        return str(candidate.resolve())

    return None


def prompt_for_input_file() -> Optional[str]:
    """Prompt the user to choose a file from the input directory."""
    files = list_input_files()
    if not files:
        return None

    user_value = input(
        "\n请输入序号、文件名，或直接把文件拖到终端："
    ).strip()
    if not user_value:
        return None

    if user_value.isdigit():
        index = int(user_value)
        if 1 <= index <= len(files):
            return str(files[index - 1].resolve())
        print("输入的序号超出范围，请重新选择。")
        return None

    return resolve_input_path(user_value)


def is_placeholder_input(input_value: Optional[str]) -> bool:
    """Treat example filenames like novel.txt as interactive placeholders."""
    if not input_value:
        return False
    input_path = Path(str(input_value).strip())
    return input_path.name in PLACEHOLDER_INPUT_NAMES


def generate_split_result(
    config: SplitConfig,
    novel_text: str,
    use_openai_lib: bool = False,
    max_alignment_retries: int = 2,
    fast_history: bool = False,
    corpus_mode: bool = False,
) -> str:
    """Generate result text with strict anti-spoiler chapter-alignment validation."""
    global LAST_SPLIT_STATS_SNAPSHOT
    stats = SplitRunStats()
    stats_token = ACTIVE_SPLIT_STATS.set(stats)
    original_chapters = extract_original_chapters(novel_text)
    retry_feedback = ""
    last_issues: list[str] = []
    previous_issues: list[str] = []

    if fast_history or corpus_mode:
        max_alignment_retries = min(max_alignment_retries, 1)
        enable_chapter_rewrite = (
            corpus_mode
            and len(original_chapters) == 10
            and os.getenv("ENABLE_CORPUS_CHAPTER_REWRITE", "0") == "1"
        )
    else:
        # 高质量链路默认开启逐章重写；仅在显式设置时允许关闭。
        enable_chapter_rewrite = os.getenv("ENABLE_CHAPTER_REWRITE", "1") == "1"

    try:
        for attempt in range(max_alignment_retries + 1):
            result = call_openai_compatible_api(
                config,
                novel_text,
                retry_feedback=retry_feedback,
                corpus_mode=corpus_mode,
            )

            # 只在明确启用时才进行逐章重写
            if enable_chapter_rewrite and len(original_chapters) == 10:
                result = rewrite_outline_chapters_individually(
                    config,
                    result,
                    original_chapters,
                    use_openai_lib=use_openai_lib,
                    max_retries_per_chapter=2,
                )

            alignment_issues = detect_chapter_alignment_issues(result, original_chapters)
            source_count_issues = detect_source_chapter_count_issues(result, original_chapters) if corpus_mode else []
            detail_issues = detect_plot_detail_issues(result)
            last_issues = alignment_issues + source_count_issues + detail_issues
            if not last_issues:
                return post_process_remove_blanks(
                    config,
                    novel_text,
                    result,
                    use_openai_lib=use_openai_lib,
                )

            # 快速失败：如果连续两次出现相同错误，停止重试
            if attempt > 0 and last_issues == previous_issues:
                print("\n检测到重复错误，停止无效重试，返回当前结果")
                return post_process_remove_blanks(
                    config,
                    novel_text,
                    result,
                    use_openai_lib=use_openai_lib,
                )

            if attempt < max_alignment_retries:
                stats.alignment_retries += 1
                print("\n检测到大纲质量问题，准备自动重试：")
                for issue in last_issues:
                    print(f"  - {issue}")
                feedback_parts: list[str] = []
                if alignment_issues:
                    feedback_parts.append(build_alignment_retry_feedback(alignment_issues, original_chapters))
                if source_count_issues:
                    feedback_parts.append(build_source_chapter_count_retry_feedback(source_count_issues, original_chapters))
                if detail_issues:
                    feedback_parts.append(build_plot_detail_retry_feedback(detail_issues))
                retry_feedback = "\n\n".join(part for part in feedback_parts if part.strip())
                previous_issues = last_issues.copy()
                continue

        raise RuntimeError(
            "大纲质量校验未通过，已停止保存结果。\n"
            + "\n".join(f"- {issue}" for issue in last_issues)
        )
    finally:
        LAST_SPLIT_STATS_SNAPSHOT = snapshot_split_stats(stats)
        print_split_stats(stats)
        ACTIVE_SPLIT_STATS.reset(stats_token)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="爆款短篇小说逻辑框架拆解工具（纯命令行版）",
        formatter_class=argparse.RawTextHelpFormatter,
        allow_abbrev=False,
    )
    parser.add_argument(
        "input",
        nargs="?",
        help="输入小说文本文件路径；不传则从标准输入读取",
    )
    parser.add_argument("--output", "-o", help="输出到文件路径；不传则打印到终端")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"模型名称，默认：{DEFAULT_MODEL}")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"接口地址，默认：{DEFAULT_BASE_URL}")
    parser.add_argument("--api-key", help="API Key；优先级高于环境变量")
    parser.add_argument("--max-tokens", type=int, default=4000, help="最大 token 数，默认 4000")
    parser.add_argument(
        "--temperature",
        type=float,
        default=None,
        help="采样温度；不传时按模型预设，通用默认 0.2",
    )
    parser.add_argument(
        "--api-preset",
        choices=list(API_PRESETS.keys()),
        help="使用预设的 API 配置（volcengine）",
    )
    parser.add_argument(
        "--list-presets",
        action="store_true",
        help="显示所有可用的 API 预设配置",
    )
    parser.add_argument(
        "--fast-history",
        action="store_true",
        help="历史爆款批处理快速模式：减少重试并跳过逐章重写",
    )
    parser.add_argument(
        "--rag-corpus-mode",
        "--preserve-source-chapters",
        dest="rag_corpus_mode",
        action="store_true",
        help="RAG语料建库模式：小说大纲尊重原文章节数，不强制拆成10章",
    )
    return parser.parse_args()


def run_cli(args: argparse.Namespace) -> int:
    if args.list_presets:
        print_api_presets()
        return 0

    if args.api_preset:
        preset = API_PRESETS[args.api_preset]
        args.base_url = preset["url"]
        args.model = preset["model"]
        if "temperature" in preset and args.temperature is None:
            args.temperature = preset["temperature"]
        if "max_tokens" in preset and args.max_tokens == 4000:
            args.max_tokens = preset["max_tokens"]
        print(f"\n✓ 使用 {args.api_preset} 预设配置")
        print(f"  API: {args.base_url}")
        print(f"  Model: {args.model}")
        print(f"  API Key Env: {preset['api_key_env']}")

    if args.temperature is None:
        args.temperature = DEFAULT_TEMPERATURE

    print_input_files()

    if sys.stdin.isatty() and args.input:
        if is_placeholder_input(args.input):
            print(f"\n检测到示例输入文件名：{args.input}")
            print("将切换为手动选择 input 文件夹中的文件。")
            args.input = prompt_for_input_file()
        else:
            resolved_input = resolve_input_path(args.input)
            if resolved_input is None:
                print(f"\n未找到输入文件：{args.input}")
                print("将切换为手动选择 input 文件夹中的文件。")
                args.input = prompt_for_input_file()
            else:
                args.input = resolved_input

    if not args.input and sys.stdin.isatty():
        args.input = prompt_for_input_file()

    args.input = resolve_input_path(args.input)
    if args.input is None and sys.stdin.isatty():
        print("\n未选择有效的输入文件。")
        return 1

    novel_text = read_input_text(args.input)
    if not novel_text:
        print("未检测到输入文本。请传入小说文件或通过标准输入提供内容。", file=sys.stderr)
        return 1

    config = SplitConfig(
        api_key=resolve_api_key(args),
        base_url=args.base_url,
        model=args.model,
        temperature=args.temperature,
        max_tokens=args.max_tokens,
    )

    print("\n开始 AI 分析:")
    print(f"  模型：{config.model}")
    print(f"  接口：{config.base_url}")
    print(f"  Temperature：{config.temperature}")
    print(f"  拆解模式：{'RAG语料建库（尊重原文章节）' if args.rag_corpus_mode else '生成输入（固定10章）'}")

    result = generate_split_result(
        config,
        novel_text,
        use_openai_lib=False,
        fast_history=args.fast_history,
        corpus_mode=args.rag_corpus_mode,
    )

    hook_tags = load_hook_tags()
    if hook_tags:
        selected_hook_tags = retrieve_relevant_hook_tags(
            result,
            hook_tags,
            top_k=HOOK_TAG_RETRIEVAL_TOP_K,
        )
        calibrated_tags, ai_tags, _ = calibrate_hook_tags(
            result,
            selected_hook_tags,
            hook_tags,
            top_k=min(6, HOOK_TAG_RETRIEVAL_TOP_K),
        )
        result = apply_calibrated_core_tags(result, calibrated_tags, ai_tags)

    final_output_path = build_output_path(args.input, args.output)
    save_output(final_output_path, result)
    sidecar_path = save_sidecar_json(final_output_path, build_sidecar_payload(result))
    print(f"结果已保存到：{final_output_path}")
    print(f"结构化关系数据已保存到：{sidecar_path}")

    return 0


def main() -> int:
    args = parse_args()
    if args.list_presets:
        print_api_presets()
        return 0
    return run_cli(args)


if __name__ == "__main__":
    raise SystemExit(main())
