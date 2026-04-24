#!/usr/bin/env python3
"""
中文短篇小说 AI 味打分器 V4

核心目标：
1. 不再只靠禁词表，避免“躲词高分”
2. 引入剧情/情绪/环境三类识别函数
3. 重点排查：
   - 旁白与说明文
   - 情绪直述而非动作化
   - 环境描写是否服务情绪或剧情
   - 剧情推进是否稀薄
   - 对话是否过度解释
"""

import argparse
import os
import re
import statistics
from collections import Counter
from datetime import datetime

DEFAULT_OUTPUT_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "outputs",
    "score_reports",
)


SCORE_BANDS = [
    (87, "A", "✅ 低 AI 味"),
    (72, "B", "🟡 基本过关"),
    (58, "C", "⚠️ AI 味明显"),
    (0, "D", "❌ AI 味过重"),
]


AI_CLICHES = [
    "命运的齿轮", "这一切才刚刚开始", "不仅仅是", "值得注意的是",
    "不可否认", "毋庸置疑", "未来充满希望", "一切都会好起来",
    "复杂的情绪", "五味杂陈", "难以言喻", "不可名状",
    "心中涌起", "内心深处", "感到一阵", "感到一种",
    "泪水夺眶而出", "嘴唇颤抖", "眼眶微红", "瞳孔骤然收缩",
]

NARRATOR_PATTERNS = [
    r"她不知道的是",
    r"他不知道的是",
    r"这一切(才)?刚刚开始",
    r"命运的齿轮",
    r"等待着[她他]的将是",
    r"故事还远没有结束",
    r"没有人知道",
    r"谁也没想到",
    r"其实(这|事情|命运)",
    r"原来(这|命运|事情)",
    r"从那以后",
    r"后来她才知道",
    r"后来他才知道",
    r"这(不是|不仅是|不仅仅是)",
]

DIRECT_EMOTION_PATTERNS = [
    r"(她|他|我)(只?觉得|感到|感觉|意识到|明白|知道)[^。！？\n]{0,18}",
    r"(她|他|我)的心[^。！？\n]{0,12}(一沉|一紧|一颤|乱了)",
    r"(愤怒|难过|委屈|痛苦|绝望|恶心|紧张|害怕|崩溃|后悔|心疼|悲伤|欢喜)",
    r"五味杂陈",
    r"百感交集",
]

BODY_ACTION_WORDS = [
    "攥", "捏", "抠", "咬", "顿住", "僵住", "发抖", "颤", "别开脸", "偏过头",
    "吸了口气", "屏住呼吸", "后退", "抬手", "垂下眼", "红了眼", "发紧", "手心",
    "指节", "喉咙", "鼻尖", "背脊", "太阳穴", "额角", "胸口", "呼吸",
]

ENVIRONMENT_WORDS = [
    "天", "雨", "雪", "风", "夜", "晨光", "夕阳", "灯", "月光", "走廊", "楼道",
    "窗", "窗外", "门", "门口", "房间", "病房", "办公室", "化妆间", "客厅",
    "雨声", "风声", "空调", "地板", "桌面", "玻璃", "街灯", "雾", "潮气", "寒气",
]

PLOT_VERBS = [
    "说", "问", "骂", "打", "推", "拉", "拿", "递", "甩", "砸", "摔", "跪", "笑",
    "哭", "冲", "跑", "追", "拦", "按", "签", "发", "删", "挂", "接", "看", "盯",
    "站", "坐", "起身", "离开", "回来", "进去", "出来", "出现", "报警", "离婚",
    "辞职", "揭开", "曝光", "直播", "宣布", "开口", "转身", "抬头", "走", "进",
    "出", "开", "关", "靠", "躺", "落", "照", "停下", "迈", "扑",
]

EXPLANATORY_DIALOGUE_PATTERNS = [
    r"我认为",
    r"你应该",
    r"这件事对你造成了",
    r"我已经决定",
    r"因为我",
    r"所以我",
]

SAFE_BRIDGE_PATTERNS = [
    r"第二天(早上|上午|中午|下午|晚上)?",
    r"当天(晚上|夜里)?",
    r"回到家(里)?",
    r"进门时",
    r"出门时",
    r"电梯门开时",
    r"挂断电话后",
    r"天亮时",
]

SAFE_DIALOGUE_EXPLANATION_PATTERNS = [
    r"你听我说",
    r"我跟你说",
    r"你知道吗",
    r"我告诉你",
    r"你给我听清楚",
    r"我的意思是",
]

SAFE_DIALOGUE_INFO_PATTERNS = [
    r"(房子|婚房|彩礼|离婚|奖金|项目|合同|股份|热搜|证据|录音|直播|手术|住院)",
    r"(第[一二三四五六七八九十1-9]步|第一步|第二步)",
]


def count_chars(text):
    return len([c for c in text if not c.isspace()])


def split_sentences(text):
    parts = re.split(r"(?<=[。！？!?])|\n+", text)
    return [p.strip() for p in parts if p and p.strip()]


def split_paragraphs(text):
    return [p.strip() for p in text.split("\n") if p.strip()]


def normalize_text(text):
    text = text.replace("\u3000", " ")
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def contains_any(text, words):
    return any(word in text for word in words)


def count_pattern_hits(text, patterns):
    count = 0
    hits = []
    for pattern in patterns:
        matched = re.findall(pattern, text)
        if matched:
            count += len(matched)
            hits.append(pattern)
    return count, hits


def identify_plot_sentences(text):
    """剧情识别函数：识别真正发生了动作、冲突、对话推进的句子。"""
    sentences = split_sentences(text)
    plot_sentences = []
    for sentence in sentences:
        if "“" in sentence or "”" in sentence:
            plot_sentences.append(sentence)
            continue
        if contains_any(sentence, PLOT_VERBS):
            plot_sentences.append(sentence)
            continue
        if re.search(r"(忽然|立刻|当场|马上|随即|下一秒|转头|回头)", sentence):
            plot_sentences.append(sentence)
    return plot_sentences


def identify_emotion_sentences(text):
    """情绪识别函数：区分直述情绪和动作化情绪。"""
    sentences = split_sentences(text)
    direct = []
    direct_in_dialogue = []
    embodied = []
    for sentence in sentences:
        if any(re.search(pattern, sentence) for pattern in DIRECT_EMOTION_PATTERNS):
            if "“" in sentence or "”" in sentence:
                direct_in_dialogue.append(sentence)
            else:
                direct.append(sentence)
        elif contains_any(sentence, BODY_ACTION_WORDS):
            embodied.append(sentence)
    return {
        "direct": direct,
        "direct_in_dialogue": direct_in_dialogue,
        "embodied": embodied,
    }


def identify_environment_sentences(text):
    """环境识别函数：识别环境句，并判断是否与情绪/剧情发生关联。"""
    sentences = split_sentences(text)
    environment = []
    related = []
    detached = []

    for sentence in sentences:
        if not contains_any(sentence, ENVIRONMENT_WORDS):
            continue
        if "“" in sentence or "”" in sentence:
            continue
        environment.append(sentence)
        related_flag = contains_any(sentence, BODY_ACTION_WORDS + PLOT_VERBS)
        related_flag = related_flag or any(re.search(pattern, sentence) for pattern in DIRECT_EMOTION_PATTERNS)
        related_flag = related_flag or re.search(r"(像|仿佛|压得|映着|透着|裹着|扑面)", sentence)
        if related_flag:
            related.append(sentence)
        else:
            detached.append(sentence)

    return {
        "all": environment,
        "related": related,
        "detached": detached,
    }


def detect_narrator_lines(text):
    sentences = split_sentences(text)
    bad = []
    for sentence in sentences:
        if "“" in sentence or "”" in sentence:
            continue
        if any(re.search(pattern, sentence) for pattern in SAFE_BRIDGE_PATTERNS):
            continue
        for pattern in NARRATOR_PATTERNS:
            if re.search(pattern, sentence):
                bad.append(sentence)
                break
        else:
            if re.search(r"(命运|人生|世界|真相|现实)[^。！？\n]{0,10}(就是|从来|总会|终究)", sentence):
                bad.append(sentence)
            elif len(sentence) > 35 and re.search(r"(这场|这一场|这一刻|那一刻)[^。！？\n]{0,18}(不是|意味着|象征)", sentence):
                bad.append(sentence)
    return bad


def detect_explanatory_dialogue(text):
    dialogues = re.findall(r"“([^”]{8,})”", text)
    explanatory = []
    for dialogue in dialogues:
        if any(re.search(pattern, dialogue) for pattern in SAFE_DIALOGUE_EXPLANATION_PATTERNS):
            continue
        if any(re.search(pattern, dialogue) for pattern in SAFE_DIALOGUE_INFO_PATTERNS) and len(dialogue) < 88:
            continue
        if any(re.search(pattern, dialogue) for pattern in EXPLANATORY_DIALOGUE_PATTERNS):
            explanatory.append(dialogue)
        elif len(dialogue) >= 52 and "，" in dialogue:
            explanatory.append(dialogue)
    return dialogues, explanatory


def detect_repeated_body_actions(text):
    repeated_markers = [
        "抿了抿嘴唇", "咬住下唇", "垂下眼", "手指一紧", "呼吸一滞",
        "喉咙发紧", "眼眶一热", "心口发紧", "攥紧手机", "指尖发白",
    ]
    hits = []
    for marker in repeated_markers:
        count = text.count(marker)
        if count >= 2:
            hits.append((marker, count))
    return hits


def detect_overall_explanation(text):
    sentences = split_sentences(text)
    bad = []
    for sentence in sentences:
        if "“" in sentence or "”" in sentence:
            continue
        if any(re.search(pattern, sentence) for pattern in SAFE_BRIDGE_PATTERNS):
            continue
        if re.search(r"(意思是|也就是说|换句话说|说白了|简单来说)", sentence):
            bad.append(sentence)
        elif len(sentence) >= 42 and re.search(r"(因为|所以|如果|既然|否则|意味着)", sentence):
            bad.append(sentence)
    return bad


def analyze_structure(text):
    paragraphs = split_paragraphs(text)
    lengths = [len(p) for p in paragraphs if len(p) >= 3]
    cv = 0.0
    if len(lengths) >= 4:
        cv = statistics.stdev(lengths) / max(statistics.mean(lengths), 1)

    streak = 0
    max_streak = 0
    for para in paragraphs:
        if para[:1] in {"她", "他", "我"}:
            streak += 1
            max_streak = max(max_streak, streak)
        else:
            streak = 0

    openers = [para[:2] for para in paragraphs if len(para) >= 2]
    opener_counts = Counter(openers)
    repeated_openers = [(k, v) for k, v in opener_counts.items() if v >= 4]

    return {
        "paragraph_count": len(paragraphs),
        "paragraph_cv": round(cv, 3),
        "max_pronoun_streak": max_streak,
        "repeated_openers": sorted(repeated_openers, key=lambda x: x[1], reverse=True)[:5],
    }


def detect_ai_cliches(text):
    hits = []
    for phrase in AI_CLICHES:
        count = text.count(phrase)
        if count:
            hits.append((phrase, count))
    return hits


def score_text(text):
    text = normalize_text(text)
    total_chars = count_chars(text)
    sentences = split_sentences(text)

    plot_info = identify_plot_sentences(text)
    emotion_info = identify_emotion_sentences(text)
    environment_info = identify_environment_sentences(text)
    narrator_lines = detect_narrator_lines(text)
    dialogues, explanatory_dialogues = detect_explanatory_dialogue(text)
    structure = analyze_structure(text)
    cliche_hits = detect_ai_cliches(text)
    repeated_body_actions = detect_repeated_body_actions(text)
    explanation_lines = detect_overall_explanation(text)

    plot_ratio = len(plot_info) / max(len(sentences), 1)
    direct_emotion_ratio = len(emotion_info["direct"]) / max(len(sentences), 1)
    direct_dialogue_ratio = len(emotion_info["direct_in_dialogue"]) / max(len(sentences), 1)
    embodied_emotion_ratio = len(emotion_info["embodied"]) / max(len(sentences), 1)
    detached_env_ratio = len(environment_info["detached"]) / max(len(environment_info["all"]), 1) if environment_info["all"] else 0.0
    narrator_ratio = len(narrator_lines) / max(len(sentences), 1)
    explanatory_dialogue_ratio = len(explanatory_dialogues) / max(len(dialogues), 1) if dialogues else 0.0

    scores = {
        "旁白控制": 25,
        "情绪动作化": 25,
        "环境有效性": 20,
        "剧情推进": 20,
        "结构与对白": 10,
    }
    reasons = []

    if narrator_lines:
        deduction = min(20, len(narrator_lines) * 4)
        scores["旁白控制"] -= deduction
        reasons.append(f"发现 {len(narrator_lines)} 处旁白/总结句")
    if narrator_ratio > 0.08:
        scores["旁白控制"] -= 4
        reasons.append("旁白占比偏高")
    if explanation_lines:
        scores["旁白控制"] -= min(6, len(explanation_lines) * 2)
        reasons.append("说明句偏多")

    if direct_emotion_ratio > 0.12:
        deduction = min(16, int(direct_emotion_ratio * 100 / 2.8))
        scores["情绪动作化"] -= deduction
        reasons.append("情绪直述比例偏高")
    elif direct_emotion_ratio > 0.06:
        scores["情绪动作化"] -= 8
        reasons.append("情绪直述偏多")
    elif direct_emotion_ratio > 0.03:
        scores["情绪动作化"] -= 4
        reasons.append("存在较明显情绪直述")

    if direct_dialogue_ratio > 0.06:
        scores["情绪动作化"] -= 2
        reasons.append("对白里情绪说破偏多")

    if embodied_emotion_ratio < 0.03:
        scores["情绪动作化"] -= 8
        reasons.append("动作化情绪过少")
    elif embodied_emotion_ratio < 0.06:
        scores["情绪动作化"] -= 5
        reasons.append("动作化情绪偏少")
    elif embodied_emotion_ratio < 0.09:
        scores["情绪动作化"] -= 2

    if len(emotion_info["direct"]) >= len(emotion_info["embodied"]) and len(emotion_info["direct"]) >= 2:
        scores["情绪动作化"] -= 4
        reasons.append("情绪更多停留在说明层")
    if repeated_body_actions:
        scores["情绪动作化"] -= min(4, len(repeated_body_actions) * 2)
        reasons.append("身体反应模板重复")

    if environment_info["all"]:
        if detached_env_ratio > 0.6:
            scores["环境有效性"] -= 10
            reasons.append("环境描写多数与情绪/剧情脱节")
        elif detached_env_ratio > 0.35:
            scores["环境有效性"] -= 6
            reasons.append("部分环境描写是空镜头")
        elif detached_env_ratio > 0.18:
            scores["环境有效性"] -= 3
        if len(environment_info["related"]) < 2 and len(environment_info["all"]) >= 3:
            scores["环境有效性"] -= 3
            reasons.append("环境没有形成有效情绪支点")
    else:
        if total_chars > 2500:
            scores["环境有效性"] -= 3
            reasons.append("几乎没有环境支点，画面单薄")

    if plot_ratio < 0.4:
        scores["剧情推进"] -= 10
        reasons.append("剧情推进密度偏低")
    elif plot_ratio < 0.5:
        scores["剧情推进"] -= 5
        reasons.append("剧情句比例偏少")
    long_sentences = [s for s in sentences if len(s) >= 45]
    if len(long_sentences) / max(len(sentences), 1) > 0.18 and plot_ratio < 0.58:
        scores["剧情推进"] -= 4
        reasons.append("长句解释偏多，拖慢推进")

    long_explanatory_count = len(explanatory_dialogues)
    if long_explanatory_count:
        scores["结构与对白"] -= min(6, long_explanatory_count * 2)
        reasons.append("对话存在解释腔")
    if explanatory_dialogue_ratio > 0.25:
        scores["结构与对白"] -= 2
    elif explanatory_dialogue_ratio > 0.14:
        scores["结构与对白"] -= 1

    if structure["paragraph_cv"] and structure["paragraph_cv"] < 0.24:
        scores["结构与对白"] -= 3
        reasons.append("段落长度过于均匀")
    if structure["max_pronoun_streak"] >= 4:
        scores["结构与对白"] -= 3
        reasons.append("连续同主语起段过多")
    if structure["repeated_openers"]:
        scores["结构与对白"] -= 2
        reasons.append("段落开头重复")

    cliche_deduction = min(12, sum(count for _, count in cliche_hits) * 2)
    if cliche_deduction:
        scores["旁白控制"] -= min(6, cliche_deduction // 2)
        scores["情绪动作化"] -= min(6, cliche_deduction - min(6, cliche_deduction // 2))
        reasons.append("存在典型 AI 套话/情绪模板")

    evidence_count = (
        len(narrator_lines)
        + len(explanatory_dialogues)
        + len(cliche_hits)
        + len(repeated_body_actions)
        + len(explanation_lines)
    )
    if evidence_count >= 6:
        total_penalty = 3
    elif evidence_count >= 4:
        total_penalty = 2
    else:
        total_penalty = 0

    for key in scores:
        scores[key] = max(0, scores[key])

    total_score = sum(scores.values()) - total_penalty
    total_score = max(0, total_score)
    if total_score > 93 and evidence_count >= 2:
        total_score = 93
    elif total_score > 95:
        total_score = 95
    grade = next((code, label) for threshold, code, label in SCORE_BANDS if total_score >= threshold)

    return {
        "total_score": total_score,
        "grade": grade,
        "scores": scores,
        "metrics": {
            "sentence_count": len(sentences),
            "plot_sentence_count": len(plot_info),
            "plot_ratio": round(plot_ratio, 3),
            "direct_emotion_count": len(emotion_info["direct"]),
            "direct_emotion_ratio": round(direct_emotion_ratio, 3),
            "direct_dialogue_emotion_count": len(emotion_info["direct_in_dialogue"]),
            "direct_dialogue_emotion_ratio": round(direct_dialogue_ratio, 3),
            "embodied_emotion_count": len(emotion_info["embodied"]),
            "embodied_emotion_ratio": round(embodied_emotion_ratio, 3),
            "environment_count": len(environment_info["all"]),
            "detached_environment_count": len(environment_info["detached"]),
            "detached_environment_ratio": round(detached_env_ratio, 3),
            "narrator_count": len(narrator_lines),
            "narrator_ratio": round(narrator_ratio, 3),
            "dialogue_count": len(dialogues),
            "explanatory_dialogue_count": len(explanatory_dialogues),
            "explanatory_dialogue_ratio": round(explanatory_dialogue_ratio, 3),
            "paragraph_cv": structure["paragraph_cv"],
            "max_pronoun_streak": structure["max_pronoun_streak"],
            "evidence_count": evidence_count,
        },
        "evidence": {
            "narrator_lines": narrator_lines[:5],
            "direct_emotion_lines": emotion_info["direct"][:5],
            "direct_dialogue_emotion_lines": emotion_info["direct_in_dialogue"][:5],
            "embodied_emotion_lines": emotion_info["embodied"][:5],
            "detached_environment_lines": environment_info["detached"][:5],
            "explanatory_dialogues": explanatory_dialogues[:5],
            "ai_cliches": cliche_hits[:10],
            "repeated_body_actions": repeated_body_actions[:8],
            "explanation_lines": explanation_lines[:5],
            "reasons": reasons,
        },
    }


def get_grade_label(score):
    for threshold, code, label in SCORE_BANDS:
        if score >= threshold:
            return code, label
    return "D", "❌ AI 味过重"


def parse_novel_file(filepath):
    with open(filepath, "r", encoding="utf-8") as f:
        content = normalize_text(f.read())

    chapter_pattern = re.compile(r"(第\s*[0-9一二三四五六七八九十百]+\s*章[^\n]*)")
    parts = chapter_pattern.split(content)

    chapters = []
    if len(parts) < 3:
        return [{"num": 1, "title": "全文", "text": content}]

    idx = 1
    while idx < len(parts) - 1:
        header = parts[idx].strip()
        body = parts[idx + 1].strip()
        num_match = re.search(r"[0-9]+", header)
        num = int(num_match.group()) if num_match else len(chapters) + 1
        title = re.sub(r"^第\s*[0-9一二三四五六七八九十百]+\s*章[　 ：:《【\[]*", "", header)
        title = re.sub(r"[》】\]]$", "", title).strip() or f"第{num}章"
        if body:
            chapters.append({"num": num, "title": title, "text": body})
        idx += 2

    return chapters or [{"num": 1, "title": "全文", "text": content}]


def format_bar(score, width=20):
    filled = int(score / 100 * width)
    return "[" + "█" * filled + "░" * (width - filled) + f"] {score:.1f}/100"


def build_report(filepath, chapter_results):
    avg_score = round(sum(item["result"]["total_score"] for item in chapter_results) / max(len(chapter_results), 1), 1)
    code, label = get_grade_label(avg_score)
    lines = []
    lines.append("=" * 66)
    lines.append("  小说 AI 味打分报告 V4.2")
    lines.append(f"  文件：{os.path.basename(filepath)}")
    lines.append(f"  时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append("=" * 66)
    lines.append("")
    lines.append(f"  全书综合得分：{avg_score}/100  {label}")
    lines.append(f"  {format_bar(avg_score)}")
    lines.append("  [评分重点：旁白、情绪动作化、环境有效性、剧情推进、结构对白]")

    for item in chapter_results:
        chapter = item["chapter"]
        result = item["result"]
        lines.append("")
        lines.append("-" * 66)
        lines.append(f"  第{chapter['num']}章《{chapter['title']}》  {result['total_score']}/100  {result['grade'][1]}")
        lines.append("-" * 66)
        for key, score in result["scores"].items():
            lines.append(f"  {key}：{score}")

        metrics = result["metrics"]
        lines.append("")
        lines.append("  [核心指标]")
        lines.append(f"  剧情句占比：{metrics['plot_ratio']}")
        lines.append(f"  情绪直述占比：{metrics['direct_emotion_ratio']}")
        lines.append(f"  对白情绪直述占比：{metrics['direct_dialogue_emotion_ratio']}")
        lines.append(f"  动作化情绪占比：{metrics['embodied_emotion_ratio']}")
        lines.append(f"  失效环境占比：{metrics['detached_environment_ratio']}")
        lines.append(f"  旁白句占比：{metrics['narrator_ratio']}")
        lines.append(f"  解释型对白占比：{metrics['explanatory_dialogue_ratio']}")
        lines.append(f"  段落 CV：{metrics['paragraph_cv']}")
        lines.append(f"  连续同主语起段：{metrics['max_pronoun_streak']}")
        lines.append(f"  证据点数量：{metrics['evidence_count']}")

        evidence = result["evidence"]
        if evidence["reasons"]:
            lines.append("")
            lines.append("  [主要问题]")
            for reason in evidence["reasons"][:6]:
                lines.append(f"  - {reason}")

        if evidence["narrator_lines"]:
            lines.append("")
            lines.append("  [旁白/总结句样本]")
            for line in evidence["narrator_lines"]:
                lines.append(f"  - {line}")

        if evidence["direct_emotion_lines"]:
            lines.append("")
            lines.append("  [情绪直述样本]")
            for line in evidence["direct_emotion_lines"]:
                lines.append(f"  - {line}")

        if evidence["direct_dialogue_emotion_lines"]:
            lines.append("")
            lines.append("  [对白情绪直述样本]")
            for line in evidence["direct_dialogue_emotion_lines"]:
                lines.append(f"  - {line}")

        if evidence["detached_environment_lines"]:
            lines.append("")
            lines.append("  [失效环境样本]")
            for line in evidence["detached_environment_lines"]:
                lines.append(f"  - {line}")

        if evidence["explanatory_dialogues"]:
            lines.append("")
            lines.append("  [解释型对白样本]")
            for line in evidence["explanatory_dialogues"]:
                lines.append(f"  - {line}")

        if evidence["explanation_lines"]:
            lines.append("")
            lines.append("  [说明句样本]")
            for line in evidence["explanation_lines"]:
                lines.append(f"  - {line}")

        if evidence["repeated_body_actions"]:
            lines.append("")
            lines.append("  [重复身体反应]")
            for phrase, count in evidence["repeated_body_actions"]:
                lines.append(f"  - {phrase} x {count}")

        if evidence["ai_cliches"]:
            lines.append("")
            lines.append("  [AI 套话]")
            for phrase, count in evidence["ai_cliches"]:
                lines.append(f"  - {phrase} x {count}")

    return avg_score, "\n".join(lines)


def save_report(filepath, report_text, output_dir):
    os.makedirs(output_dir, exist_ok=True)
    base_name = os.path.splitext(os.path.basename(filepath))[0]
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = os.path.join(output_dir, f"{base_name}_V4_2反AI报告_{timestamp}.txt")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(report_text)
    return out_path


def score_file(filepath):
    chapters = parse_novel_file(filepath)
    results = []
    for chapter in chapters:
        results.append({
            "chapter": chapter,
            "result": score_text(chapter["text"]),
        })
    return results


def main():
    parser = argparse.ArgumentParser(description="中文短篇小说 AI 味打分器 V4.2")
    parser.add_argument("input", help="待评分小说 txt 文件")
    parser.add_argument("--output", "-o", default=DEFAULT_OUTPUT_DIR,
                        help="报告输出目录（默认 system/outputs/score_reports）")
    args = parser.parse_args()

    chapter_results = score_file(args.input)
    avg_score, report_text = build_report(args.input, chapter_results)
    out_path = save_report(args.input, report_text, args.output)

    code, label = get_grade_label(avg_score)
    print("=" * 66)
    print("小说 AI 味打分器 V4.2")
    print(f"文件：{args.input}")
    print(f"综合得分：{avg_score}/100  {label}")
    print(f"报告已保存：{out_path}")
    print("=" * 66)


if __name__ == "__main__":
    main()
