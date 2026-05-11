#!/usr/bin/env python3
"""本地特征提取器 —— 替代 system.pipeline.phase1_build_reference.extract_features"""

import re
import math
from collections import Counter
from typing import Dict, List


# —— 句子 / 段落分割 ——
_SENT_SPLIT_RE = re.compile(r"[。！？!?\n]+")
_PARA_SPLIT_RE = re.compile(r"\n{2,}")

# —— 独白标记 ——
_MONOLOGUE_MARKERS = re.compile(
    r"(心想|心说|暗道|暗想|心道|心里|心中|思忖|思索|琢磨"
    r"|其实|原来|难道|莫非|怕是|估计|大概|或许|说不定"
    r"|凭什么|为什么|怎么会|怎么可能|怎么可以|怎么敢"
    r"|我算是|我这才|我终于|我忽然|我突然|我一下子)"
)

# —— 推进动词 ——
_PROGRESS_VERBS = re.compile(
    r"(冲进|闯进|推开|拍案|拍桌|摔门|踹开|砸了|扔下|撕碎|扯掉"
    r"|冲上去|站出来|走出去|转身|回头|离开|赶到|跑去|走进|走出"
    r"|拿出|掏出|亮出|展示|揭露|揭穿|戳穿|说破|承认|否认"
    r"|质问|反问|逼问|盘问|追问|打断|插话|抢话|怼|吼|冷笑)"
)

# —— 揭露/强情绪组合 ——
_REVEAL_EMOTION_RE = re.compile(
    r"(原来|其实|真相|证据|监控|录音|截图|转账|协议|合同|证明"
    r"|竟然|居然|没想到|谁知道|哪知道|不料|结果|最后|终于)"
)

# —— 叠词 ——
_REDUP_RE = re.compile(
    r"(慢慢|缓缓|轻轻|重重|狠狠|静静|默默|淡淡|深深|浅浅"
    r"|悄悄|偷偷|长长|短短|远远|近近|高高|低低|团团|层层"
    r"|一步步|一点点|一声声|一遍遍|一天天|一次次|一件件"
    r"|看了看|想了想|顿了顿|笑了笑|叹了口气|摇了摇头|点了点头)"
)

# —— 正向情绪词 ——
_POS_EMOTION_RE = re.compile(
    r"(开心|高兴|兴奋|激动|痛快|爽|扬眉吐气|扬眉|得意|骄傲"
    r"|欣慰|安心|放心|踏实|满足|满足感|幸福|甜蜜|温暖|感动"
    r"|释然|如释重负|松了一口气|长出一口气|笑了|笑起来|笑出声)"
)

# —— 负向情绪词 ——
_NEG_EMOTION_RE = re.compile(
    r"(愤怒|生气|恼火|恼怒|暴躁|崩溃|绝望|心寒|心酸|心痛|心碎"
    r"|委屈|憋屈|不甘|恨|恨意|厌恶|恶心|恐惧|害怕|慌张|紧张"
    r"|焦虑|不安|烦躁|难受|痛苦|疼|窒息|压抑|抑郁|崩溃边缘"
    r"|哭了|流泪|眼泪|泪水|红了|鼻子一酸|喉咙|发抖|颤抖|哆嗦)"
)

# —— 事实锚点 ——
_FACT_ANCHOR_RE = re.compile(
    r"(\d+[万亿千百十]?\d*[元块张份个件条次位名]?"
    r"|证据|监控|录音|截图|转账记录|银行流水|合同|协议|文件|档案"
    r"|身份证|户口本|结婚证|离婚证|房产证|驾照|护照|学历|学位"
    r"|律师|法官|警察|报警|举报|起诉|开庭|判决|赔偿)"
)

# —— 转折信号 ——
_TURN_MARKERS = re.compile(
    r"(但是|可是|然而|不过|却|竟然|居然|没想到|谁知道|哪知道"
    r"|不料|结果|最后|终于|突然|忽然|猛地|一下子|一瞬间|转眼"
    r"|下一秒|紧接着|随即|立刻|马上|当即|当下)"
)

# —— 第一人称（去除对白后） ——
_FIRST_PERSON_RE = re.compile(r"我")
_DIALOG_STRIP_RE = re.compile(r"[「「『“\"“”「」].*?[」』”“」「\"”]")
_DIALOG_LINE_RE = re.compile(r"^[「「『“\"].*[」』”“」\"”]$")

# —— 章尾悬念信号 ——
_ENDING_HOOK_RE = re.compile(
    r"(然后呢|接下来|怎么办|什么意思|为什么|怎么|难道|到底|究竟"
    r"|就在这时|突然|忽然|猛地|下一秒|紧接着|谁知|哪知|不料"
    r"|手机响了|门开了|回头一看|抬起头|转过身|话音|还没说完)"
)
_ENDING_SUMMARY_RE = re.compile(
    r"(终于|最后|从此|就这样|一切|都好了|结束了|圆满了|安顿|收尾)"
)

# —— 疑问/感叹 ——
_QUESTION_RE = re.compile(r"[？?]")
_EXCLAIM_RE = re.compile(r"[！!]")


def _clean_text(text: str) -> str:
    """去除章节标题等标记"""
    text = re.sub(r"第[一二三四五六七八九十\d]+章[：:\s]*", "", text)
    text = re.sub(r"【[^】]+】", "", text)
    return text


def _split_sentences(text: str) -> List[str]:
    return [s.strip() for s in _SENT_SPLIT_RE.split(text) if s.strip()]


def _split_paragraphs(text: str) -> List[str]:
    return [p.strip() for p in _PARA_SPLIT_RE.split(text) if p.strip()]


def extract_features(text: str, characters: list = None) -> Dict[str, float]:
    """
    本地特征提取，接口完全兼容 system.pipeline.phase1_build_reference.extract_features
    """
    text = _clean_text(text)
    chars_total = max(len(text.replace("\n", "").replace(" ", "")), 1)
    sentences = _split_sentences(text)
    sent_count = max(len(sentences), 1)
    paragraphs = _split_paragraphs(text)
    para_count = max(len(paragraphs), 1)

    # P01: 句均字数
    P01 = chars_total / sent_count

    # P02: 段落字数标准差
    para_lens = [len(p.replace("\n", "").replace(" ", "")) for p in paragraphs]
    para_mean = sum(para_lens) / para_count
    P02 = math.sqrt(sum((x - para_mean) ** 2 for x in para_lens) / para_count)

    # P03: 段落句数标准差
    para_sent_counts = [len(_split_sentences(p)) for p in paragraphs]
    ps_mean = sum(para_sent_counts) / para_count
    P03 = math.sqrt(sum((x - ps_mean) ** 2 for x in para_sent_counts) / para_count)

    # P04: 独白句占比
    monologue_sents = sum(1 for s in sentences if _MONOLOGUE_MARKERS.search(s))
    P04 = monologue_sents / sent_count

    # P05: 叠词密度
    redup_count = len(_REDUP_RE.findall(text))
    P05 = redup_count / chars_total

    # P06: 正向情绪词密度
    pos_count = len(_POS_EMOTION_RE.findall(text))
    P06 = pos_count / chars_total

    # P07: 负向情绪词密度
    neg_count = len(_NEG_EMOTION_RE.findall(text))
    P07 = neg_count / chars_total

    # P08: 高频词重复率 (top-10 CJK chars)
    cjk_chars = re.findall(r"[一-鿿]", text)
    if cjk_chars:
        top10_count = sum(c for _, c in Counter(cjk_chars).most_common(10))
        P08 = top10_count / len(cjk_chars)
    else:
        P08 = 0.0

    # P09: 第一人称密度 (去除对白)
    no_dialog = _DIALOG_STRIP_RE.sub("", text)
    first_count = len(_FIRST_PERSON_RE.findall(no_dialog))
    P09 = first_count / chars_total

    # P11: 感叹句占比
    exclaim_sents = sum(1 for s in sentences if _EXCLAIM_RE.search(s))
    P11 = exclaim_sents / sent_count

    # P12: 疑问句占比
    question_sents = sum(1 for s in sentences if _QUESTION_RE.search(s))
    P12 = question_sents / sent_count

    # I1: 事实锚点密度
    fact_count = len(_FACT_ANCHOR_RE.findall(text))
    I1 = fact_count / chars_total

    # I3: 叙事转折密度
    turn_count = len(_TURN_MARKERS.findall(text))
    I3 = turn_count / chars_total

    # I4: 剧情推进密度
    progress_count = len(_PROGRESS_VERBS.findall(text))
    reveal_count = len(_REVEAL_EMOTION_RE.findall(text))
    I4 = (progress_count + reveal_count) / chars_total

    # S02: 章尾悬念强度 (取最后20%句子的信号)
    tail_start = max(0, sent_count - max(1, sent_count // 5))
    tail_sents = sentences[tail_start:]
    hook_count = sum(1 for s in tail_sents if _ENDING_HOOK_RE.search(s))
    summary_count = sum(1 for s in tail_sents if _ENDING_SUMMARY_RE.search(s))
    S02 = max(0.0, (hook_count - summary_count) / max(len(tail_sents), 1))

    return {
        "P01_sentence_avg_len": P01,
        "P02_paragraph_len_std": P02,
        "P03_para_sentence_std": P03,
        "P04_monologue_ratio": P04,
        "P05_redup_density": P05,
        "P06_pos_emotion_density": P06,
        "P07_neg_emotion_density": P07,
        "P08_top10_repeat_ratio": P08,
        "P09_first_person_density": P09,
        "P11_exclaim_ratio": P11,
        "P12_question_ratio": P12,
        "I1_fact_anchor_density": I1,
        "I3_narrative_turn_density": I3,
        "I4_plot_progress_density": I4,
        "S02_ending_hook_strength": S02,
    }
