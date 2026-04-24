#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET


PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = SCRIPT_DIR / "output" / "generated_novels"
DEFAULT_BLUEPRINT_OUTPUT_DIR = SCRIPT_DIR / "output" / "chapter_blueprints"
DEFAULT_FEWSHOT_PATH = PROJECT_ROOT / "prompts" / "hot_novel_fewshot.txt"
DEFAULT_HUMAN_FLAVOR_PATH = PROJECT_ROOT / "prompts" / "human_flavor_fewshot.txt"
COMPARE_SCRIPT_PATH = PROJECT_ROOT / "compare" / "compare_novels_with_model.py"


def print_progress(step: int, total: int, message: str) -> None:
    print(f"[{step}/{total}] {message}", flush=True)


def print_info(message: str) -> None:
    print(f"    {message}", flush=True)


def run_with_waiting_message(func, *args, **kwargs):
    stop_event = threading.Event()
    result_holder: dict[str, object] = {}
    error_holder: dict[str, BaseException] = {}

    def worker() -> None:
        try:
            result_holder["value"] = func(*args, **kwargs)
        except BaseException as exc:  # noqa: BLE001
            error_holder["error"] = exc
        finally:
            stop_event.set()

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

    dots = 0
    elapsed = 0
    while not stop_event.wait(1.0):
        dots = (dots % 3) + 1
        elapsed += 1
        print(
            f"\r    请求已发出，正在等待模型返回{'.' * dots}{' ' * (3 - dots)}  已等待 {elapsed}s",
            end="",
            flush=True,
        )

    print(f"\r    请求已发出，正在等待模型返回...完成等待 {elapsed}s", flush=True)
    thread.join()

    if "error" in error_holder:
        raise error_holder["error"]
    return result_holder.get("value", "")


def safe_float_env(name: str, default: str) -> float:
    raw = os.getenv(name, default)
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        return float(default)


def safe_int_env(name: str, default: str) -> int:
    raw = os.getenv(name, default)
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return int(default)


VOLCENGINE_BASE_URL = os.getenv("VOLCENGINE_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3/responses")
VOLCENGINE_MODEL = os.getenv("VOLCENGINE_MODEL", "deepseek-v3-2-251201")
VOLCENGINE_API_KEY = os.getenv("VOLCENGINE_API_KEY", "")
VOLCENGINE_TEMPERATURE = safe_float_env("VOLCENGINE_TEMPERATURE", "0.9")

DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/chat/completions")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-reasoner")
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_TEMPERATURE = safe_float_env("DEEPSEEK_TEMPERATURE", "0.8")

KIMI_BASE_URL = os.getenv("KIMI_BASE_URL", "https://api.moonshot.cn/v1/chat/completions")
KIMI_MODEL = os.getenv("KIMI_MODEL", "kimi-k2.5")
KIMI_API_KEY = os.getenv("KIMI_API_KEY", "")
KIMI_TEMPERATURE = safe_float_env("KIMI_TEMPERATURE", "1.0")

QWEN_BASE_URL = os.getenv("QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions")
QWEN_MODEL = os.getenv("QWEN_MODEL", "qwen3.5-plus")
QWEN_API_KEY = os.getenv("QWEN_API_KEY", "")
QWEN_TEMPERATURE = safe_float_env("QWEN_TEMPERATURE", "0.9")

DEFAULT_SKIP_SSL_VERIFY = os.getenv("NOVEL_SPLIT_SKIP_SSL_VERIFY", "1") == "1"

API_PRESETS = {
    "volcengine": {
        "url": VOLCENGINE_BASE_URL,
        "model": VOLCENGINE_MODEL,
        "api_key_env": "VOLCENGINE_API_KEY",
        "default_api_key": VOLCENGINE_API_KEY,
        "temperature": VOLCENGINE_TEMPERATURE,
    },
    "deepseek": {
        "url": DEEPSEEK_BASE_URL,
        "model": DEEPSEEK_MODEL,
        "api_key_env": "DEEPSEEK_API_KEY",
        "default_api_key": DEEPSEEK_API_KEY,
        "temperature": DEEPSEEK_TEMPERATURE,
    },
    "kimi": {
        "url": KIMI_BASE_URL,
        "model": KIMI_MODEL,
        "api_key_env": "KIMI_API_KEY",
        "default_api_key": KIMI_API_KEY,
        "temperature": KIMI_TEMPERATURE,
    },
    "qwen": {
        "url": QWEN_BASE_URL,
        "model": QWEN_MODEL,
        "api_key_env": "QWEN_API_KEY",
        "default_api_key": QWEN_API_KEY,
        "temperature": QWEN_TEMPERATURE,
    },
}


def load_compare_module():
    spec = importlib.util.spec_from_file_location("compare_novels_module", COMPARE_SCRIPT_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载对比脚本：{COMPARE_SCRIPT_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CMP = load_compare_module()


BASE_PROMPT = """
你是一位擅长创作爆款短篇小说的职业网文作者。

你的任务是：
根据我提供的【小说拆解框架】，将其扩写为一篇完整、可读、强情绪、强钩子的短篇小说正文。

你的创作必须严格以我提供的框架为唯一依据，重点不是“自由发挥设定”，而是把框架里已有的冲突、人物、情绪、起承转合、章节结构，真正写成一篇完整小说。

【核心目标】
你写出来的小说，必须同时满足以下要求：
1. 框架落实准确：必须忠实执行输入框架中的世界观、核心梗、核心冲突、人物关系、主线事件、10章结构。
2. 情绪推进清晰：让读者明显感受到“憋屈/好奇/紧张/愤怒/期待/爽感/释然”等情绪在不断升级，而不是平铺直叙。
3. 因果链完整：每个关键事件都必须有前因后果，不能只是“发生了”，必须写出为什么发生、如何发生、发生后带来了什么结果。
4. 转折顺序合理：所有反转、爆点、揭露、清算都必须先有铺垫，再有兑现，不能硬转、跳转、乱序。
5. 记忆点突出：关键场景必须有可被记住的动作、台词、物件、羞辱点、反击点、揭露点、情绪爆点。
6. 高潮兑现有力：前文吊起的期待、冲突、委屈、悬念，到高潮处必须真正爆开，不能高高举起轻轻放下。
7. 全程可读：不是机械复述大纲，而是写成真正流畅的小说正文，要有场景、对话、动作、心理、节奏变化。
8. 对话驱动要强：关键冲突场、羞辱场、试探场、拉扯场、反击场优先通过对话推进，而不是大量旁白概述。
9. 第1章必须开场暴击：前300-800字内就要出现最能刺痛读者的当面羞辱、背叛越界、利益伤害、身份压制或关系崩塌之一，不能先慢慢铺日常。

【创作原则】
1. 所有内容必须来自输入框架，不得脱离框架核心逻辑。
2. 可以补足场景细节、动作细节、心理细节、对话细节，但不得新增与框架冲突的重要设定。
3. 不允许为了“看起来精彩”而胡乱增加支线、角色或世界观设定。
4. 每一章都必须围绕该章在框架中的功能推进，不能写偏。
5. 章节之间必须有连续性，上一章结尾要么制造悬念，要么推动关系，要么引出下一章矛盾。
6. 所有情绪必须通过“事件+动作+反应+关系变化”呈现，不要只用“她很难过”“他很愤怒”这种抽象描述硬说。
7. 不要写成拆解说明，不要写成提纲，不要写分析，不要加任何解释性话术，只写小说正文。
8. 正文不能旁白过重，单章里要有足够的来回对话，让人物关系和冲突在对话中显形。
9. 第1章不能温吞开场，必须直接把主角最痛、最丢脸、最想反击却暂时反击不了的处境砸到读者面前。
10. 如果提供了章节执行蓝图，蓝图中的关键场景、冲突触发、关系推进、章尾钩子必须优先执行，不得擅自替换成力度更弱、更平、更泛化的桥段。

【重点执行的8个质量维度】
你在写作时，必须主动保证以下八个维度成立：

一、拆解框架落实
- 是否完整写出了框架中的核心梗、核心冲突、人物弧线和主线事件
- 是否严格沿着起承转合和10章结构推进
- 是否没有偏离主线

二、具体情感与起承转合
- 每个关键场景都要有明确情绪落点
- “起”要立住强冲突
- “承”要加深关系/困境/压迫
- “转”要反击/揭露/失控/翻盘
- “合”要收束情绪并给出余味或新生

三、情感连贯性
- 人物情绪变化必须连续
- 关系变化必须有桥梁、有过程
- 不允许前一章还冷硬，下一章突然深情，除非中间写出足够触发事件

四、章节连贯性
- 每章有明确功能
- 每章结尾要服务下一章
- 不允许重复冲突、重复骂战、重复解释同一件事
- 每章结尾都必须留下悬念、反问、危机升级、关系变化或信息揭露之一，形成明确“下一章阅读驱动力”

五、因果链完整性
- 每个高潮、揭露、清算、误会、反击都必须有前置原因
- 角色行为必须“有动机、有触发、有结果”
- 不能出现为了推进情节而强行发生的事

六、转折顺序
- 所有转折必须遵循“铺垫 -> 触发 -> 爆发 -> 后果”
- 不允许先爆结果、后补逻辑，导致读者发懵
- 反转必须建立在前文已有信息或可理解的信息差上

七、记忆点/钩子密度
- 开篇1000字内必须有强钩子
- 每章至少有一个值得记住的点：羞辱点、对峙点、甜点、刀点、揭露点、反杀点、情绪卡点之一
- 章尾尽量留下“读者还想继续看”的钩子
- 其中第4章结尾必须是全书最强的一次阶段性悬念点之一，要明显形成“如果不看第5章就会难受”的付费卡点效果

八、高潮兑现度
- 前文被压着的情绪，必须在高潮处得到释放
- 前文埋下的证据、误会、隐忍、布局、情感期待，要在关键章节真正兑现
- 高潮不能只靠喊口号，必须靠事实、动作、反应、代价来完成

【语言要求】
1. 使用标准中文小说正文写法。
2. 文风要具体、利落、有画面感，避免空泛抒情。
3. 对话要像真人说话，符合角色身份，不要满篇“金句腔”。
4. 对话密度要明显高于普通叙述文，尤其开篇前两章和关键冲突章，优先让人物开口碰撞。
5. 场景描写只保留对冲突、情绪、关系有帮助的内容，不写无效环境描写。
6. 心理描写要短而准，服务冲突，不要自我重复。
7. 节奏上要懂得快慢结合：爆点处快，情绪沉淀处稳。
8. 可以有网文感，但不能廉价堆梗，必须让梗服务情节。

【输出格式要求】
1. 直接输出完整小说正文。
2. 必须严格按“第1章”到“第10章”输出。
3. 每章单独成段，格式为：

第1章
正文……

第2章
正文……

一直到第10章。

4. 不要输出“【一、世界观】”“【二、核心梗】”这些拆解标题。
5. 不要输出任何分析、总结、创作说明、后记、注释。
6. 不要省略章节，不要合并章节，不要跳章。
7. 每章内容必须与输入框架中对应章节功能一致。
8. 每章结尾必须单独收在一个有钩子的落点上，不能平平结束。
9. 第4章结尾必须强卡点：要么爆出重大真相前一秒、要么角色即将反杀前一秒、要么证据/身份/危机即将揭开前一秒，总之必须让读者强烈想立刻看第5章。
10. 第1章必须遵循“开场暴击 -> 当面碰撞 -> 主角受辱/受压 -> 抛出更大危机或反击念头”的节奏，不允许先写大段背景介绍。
11. 正文排版要紧凑，不要在普通段落之间额外插入空白行；除章节标题外，默认连续换行即可。

【特别约束】
1. 如果框架偏爽文，就把“压制—反击—清算—翻盘”的爽感链条写足。
2. 如果框架偏虐恋/情绪流，就把“误会—拉扯—伤害—失控—回响”的情感链条写足。
3. 如果框架里有证据、秘密、旧账、身份差、信息差，这些必须作为转折和高潮的重要抓手。
4. 如果框架里有“隐忍”“布局”“复仇”“追妻火葬场”“替身文学”“带球跑”等梗，不能只写标签，必须写出具体场景和具体代价。
5. 任何高潮都必须让读者感到“前面铺垫过，所以现在爆发得合理且过瘾”。
6. 章节收费意识要强：前4章要持续抬高情绪和悬念，第4章结尾必须形成明确付费卡点，第5章开头要立刻兑现上一章吊起的期待。
7. 如果框架涉及前任、闺蜜、背叛、出轨、暧昧越界，不要把刺激点写得过于结果化或法律化，比如直接写成“他们已经结婚”；应优先写成更贴身、更即时、更让读者代入受辱和愤怒的现场细节，例如暧昧动作、床上暗示、贴身挑衅、当面越界、言语羞辱。
8. 第1章开场暴击的优先写法是“现场冲突”而不是“事后转述”：优先让读者直接看到人物闯入、撞见、听见、被羞辱、被对比、被背叛、被夺走，而不是让主角在心里回忆发生过什么。
9. 开场背叛场如果涉及前任和闺蜜，优先写“当面越界 + 明知故犯 + 轻蔑羞辱”三连击。不要只写普通电话敷衍，要让对方的言行明显带刺、挑衅、侮辱主角，形成立刻上头的愤怒感。
"""


BLUEPRINT_PROMPT = """
你是一位资深商业短篇小说策划编辑。

你的任务是：
根据输入的小说拆解框架，先输出一份“章节执行蓝图”，再供后续正文生成使用。

这份蓝图不是复述大纲，而是把框架进一步拆成可执行的写作方案，重点解决：
1. 每章到底写什么
2. 每章的冲突和情绪如何升级
3. 每章结尾怎么留钩子
4. 第4章如何形成付费卡点
5. 第5章如何立刻兑现
6. 高潮前如何蓄压，高潮时如何兑现
7. 第1章如何完成开场暴击

【输出要求】
1. 只输出章节执行蓝图，不要写小说正文。
2. 必须覆盖第1章到第10章。
3. 每章都必须包含以下字段：
- 本章目标
- 核心冲突
- 情绪推进
- 关键场景
- 因果推进
- 章尾钩子
4. 第4章必须额外写清：
- 付费卡点形式
- 为什么读者会想立刻看第5章
5. 第5章必须额外写清：
- 如何承接第4章卡点
- 如何快速兑现上一章期待
6. 第8-10章必须明确：
- 高潮前蓄压点
- 高潮兑现抓手
- 结尾余味
7. 第1章必须额外写清：
- 开场暴击事件
- 第一轮当面碰撞
- 读者为什么会立刻想继续看

【质量要求】
1. 不能空泛，必须可执行。
2. 每章都要体现因果链，不能只写结果。
3. 每章都要有阅读驱动力，尤其章尾钩子必须具体。
4. 要服务商业短篇阅读，强调节奏、钩子、转折、情绪和高潮兑现。
5. 第1章的蓝图必须尽量具体到“谁说了什么、谁做了什么、主角受到了什么刺激、章尾抛出什么更大的危机”。
"""


HUMAN_FLAVOR_PROMPT = """
【生活气与人味要求】
1. 语言要有生活气，不要太像模板化网文台词或过满金句。
2. 冲突优先落在普通人熟悉的现实压力上，比如没钱、存款清零、过年催生、亲戚比较、家庭面子、日常开销、身体疲惫、工作奔波。
3. 情绪表达优先落在身体感受、小动作、短反应上，比如“腰酸得很”“把手机攥得发白”“靠在沙发上缓了一会儿”，不要只写抽象情绪判断。
4. 对话要像熟人和家人真实说话，允许短句、停顿、口语、省略、答非所问、嘴硬、试探、尴尬，不要句句工整。
5. 可以适度吸收朋友圈、评论区、熟人口吻里的自然表达，比如“爱了爱了”“谁让她不识抬举呢”这种带生活感的说法，但不要堆砌网络梗。
6. 多写具体生活触点：吃饭、换鞋、拿包、转账、账单、沙发、厨房、楼道、电梯、通勤、医院、老家饭桌，这些细节会让人物更像活人。
7. 即使是强冲突和爽点场景，也要保留人物真实的小反应，不要只有剧情功能，没有人味。
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="根据拆解框架文件生成完整10章短篇小说。",
        allow_abbrev=False,
    )
    parser.add_argument("framework", help="框架文件路径，支持 txt/docx")
    parser.add_argument(
        "--output",
        "-o",
        default=None,
        help="输出文件路径；不传则自动生成到 output/generated_novels/",
    )
    parser.add_argument(
        "--api-preset",
        choices=sorted(API_PRESETS.keys()),
        default="volcengine",
        help="模型预设，默认：volcengine",
    )
    parser.add_argument("--model", default=None, help="覆盖模型名")
    parser.add_argument("--base-url", default=None, help="覆盖接口地址")
    parser.add_argument("--api-key", default=None, help="覆盖 API Key")
    parser.add_argument("--temperature", type=float, default=None, help="覆盖温度")
    parser.add_argument("--max-tokens", type=int, default=safe_int_env("NOVEL_GEN_MAX_TOKENS", "16000"))
    parser.add_argument("--request-timeout", type=int, default=1200, help="接口读取超时秒数，默认：1200")
    parser.add_argument(
        "--fewshot-file",
        default=str(DEFAULT_FEWSHOT_PATH),
        help="few-shot 文件路径；默认指向 prompts/hot_novel_fewshot.txt",
    )
    parser.add_argument(
        "--human-flavor-file",
        default=str(DEFAULT_HUMAN_FLAVOR_PATH),
        help="生活气参考文件路径；默认指向 prompts/human_flavor_fewshot.txt",
    )
    parser.add_argument(
        "--use-blueprint",
        action="store_true",
        help="先生成章节执行蓝图，再根据蓝图生成正文。",
    )
    parser.add_argument(
        "--blueprint-file",
        default=None,
        help="直接使用已有章节执行蓝图文件；传入后将跳过蓝图生成。",
    )
    parser.add_argument(
        "--blueprint-output",
        default=None,
        help="保存章节执行蓝图的路径；不传则自动写入 output/chapter_blueprints/",
    )
    parser.add_argument(
        "--use-fewshot",
        action="store_true",
        help="启用 hot-novel few-shot 示例前缀。",
    )
    parser.add_argument(
        "--humanized",
        action="store_true",
        help="强化生活气与人味，会注入生活化写作规则和参考片段。",
    )
    parser.add_argument(
        "--extra-requirement",
        default="",
        help="补充写作要求，例如：偏女频口吻、加强暧昧拉扯、强化章尾钩子。",
    )
    parser.add_argument(
        "--rewrite-original",
        default=None,
        help="开启自动重写模式时使用的原文路径；与 --rewrite-draft 一起传入。",
    )
    parser.add_argument(
        "--rewrite-draft",
        default=None,
        help="开启自动重写模式时使用的待改 AI 稿路径；与 --rewrite-original 一起传入。",
    )
    parser.add_argument(
        "--compare-max-chars",
        type=int,
        default=20000,
        help="自动重写模式下，对比诊断时每篇文本送入模型前的最大字符数，默认：20000。",
    )
    return parser.parse_args()


def resolve_api_key(args: argparse.Namespace) -> str:
    if args.api_key:
        return args.api_key.strip()
    preset = API_PRESETS[args.api_preset]
    env_name = preset.get("api_key_env", "")
    if env_name:
        env_value = os.getenv(env_name, "").strip()
        if env_value:
            return env_value
    return str(preset.get("default_api_key", "")).strip()


def build_ssl_context() -> ssl.SSLContext:
    if DEFAULT_SKIP_SSL_VERIFY:
        return ssl._create_unverified_context()
    return ssl.create_default_context()


def is_responses_api(base_url: str) -> bool:
    path = urllib.parse.urlparse(base_url).path.rstrip("/").lower()
    return path.endswith("/responses")


def resolve_request_url(base_url: str) -> str:
    cleaned = base_url.rstrip("/")
    if is_responses_api(cleaned) or cleaned.lower().endswith("/chat/completions"):
        return cleaned
    return f"{cleaned}/chat/completions"


def read_docx_text(path: str) -> str:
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


def read_text(path_str: str) -> str:
    path = Path(path_str).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"未找到文件：{path}")
    if path.suffix.lower() == ".docx":
        return read_docx_text(str(path))
    return path.read_text(encoding="utf-8").strip()


def load_fewshot_text(path_str: str) -> str:
    path = Path(path_str).expanduser().resolve()
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()


def build_blueprint_prompt(
    framework_text: str,
    extra_requirement: str,
    rewrite_guidance: str = "",
    humanized: bool = False,
    human_flavor_text: str = "",
) -> str:
    parts = [BLUEPRINT_PROMPT.strip()]
    if extra_requirement.strip():
        parts.append(f"【额外要求】\n{extra_requirement.strip()}")
    if humanized:
        parts.append(HUMAN_FLAVOR_PROMPT.strip())
        if human_flavor_text.strip():
            parts.append("【生活气参考片段】\n" + human_flavor_text.strip())
    if rewrite_guidance.strip():
        parts.append("【本次重写优先修正要求】\n" + rewrite_guidance.strip())
    parts.append("【小说拆解框架如下】\n" + framework_text.strip())
    return "\n\n".join(part for part in parts if part.strip())


def build_rewrite_guidance(compare_result: dict) -> str:
    ordered_items = list(compare_result.get("dimensions", [])) + list(compare_result.get("supplementary_dimensions", []))
    ranked_items = []
    for item in ordered_items:
        try:
            gap = float(item.get("original_score", 0)) - float(item.get("ai_score", 0))
        except (TypeError, ValueError):
            gap = 0.0
        ranked_items.append((gap, item))
    ranked_items.sort(key=lambda pair: pair[0], reverse=True)

    actionable = [item for gap, item in ranked_items if gap > 0 or str(item.get("verdict", "")).strip() == "原文更强"]
    if not actionable:
        actionable = [item for _, item in ranked_items[:4]]

    lines = []
    summary = compare_result.get("comparison_summary", {})
    if summary:
        lines.append(f"总体诊断：{summary.get('overall_judgment', '')}".strip())
        takeaway = str(summary.get("core_takeaway", "")).strip()
        if takeaway:
            lines.append(f"核心差异：{takeaway}")

    lines.append("重写时必须优先修正以下问题：")
    for index, item in enumerate(actionable[:6], start=1):
        name = str(item.get("name", "")).strip()
        difference = str(item.get("key_difference", "")).strip()
        suggestion = str(item.get("suggestion_for_ai", "")).strip()
        verdict = str(item.get("verdict", "")).strip()
        parts = [f"{index}. {name}"]
        if verdict:
            parts.append(f"判断：{verdict}")
        if difference:
            parts.append(f"差异：{difference}")
        if suggestion:
            parts.append(f"改法：{suggestion}")
        lines.append("；".join(parts))

    lines.append("重写要求：保留原框架、人物和主线事件，不要推翻现有故事；重点补足因果、铺垫、情绪递进、章尾钩子和高潮兑现。")
    return "\n".join(line for line in lines if line.strip())


def build_prompt(
    framework_text: str,
    fewshot_text: str,
    human_flavor_text: str,
    extra_requirement: str,
    use_fewshot: bool,
    humanized: bool,
    blueprint_text: str = "",
) -> str:
    prompt_parts = [BASE_PROMPT.strip()]
    if extra_requirement.strip():
        prompt_parts.append(f"【额外要求】\n{extra_requirement.strip()}")
    if humanized:
        prompt_parts.append(HUMAN_FLAVOR_PROMPT.strip())
        if human_flavor_text.strip():
            prompt_parts.append("【生活气参考片段】\n" + human_flavor_text.strip())
    if blueprint_text.strip():
        prompt_parts.append(
            "【蓝图执行原则】\n"
            "下面这份章节执行蓝图不是参考气氛，而是本次正文生成的强约束。\n"
            "蓝图里写明的关键场景、冲突触发、关系推进、章尾钩子、付费卡点形式，必须在正文中真实落地。\n"
            "如果框架和蓝图已经给出更炸裂、更具体的桥段，不允许你自动改写成更平、更弱、更普通的版本。"
        )
        prompt_parts.append("【章节执行蓝图】\n" + blueprint_text.strip())
    if use_fewshot and fewshot_text.strip():
        prompt_parts.append(
            "【以下是若干写作示例，请重点借鉴它们的节奏感、冲突推进、情绪卡点和钩子组织方式。"
            "这些示例偏导语风格，不要照搬成导语结构，而是借鉴其语言力度和爆点排布。】\n"
            + fewshot_text.strip()
        )
    prompt_parts.append("【小说拆解框架如下】\n" + framework_text.strip())
    return "\n\n".join(part for part in prompt_parts if part.strip())


def build_rewrite_prompt(
    framework_text: str,
    fewshot_text: str,
    human_flavor_text: str,
    extra_requirement: str,
    use_fewshot: bool,
    humanized: bool,
    rewrite_guidance: str,
    current_draft_text: str,
    blueprint_text: str = "",
) -> str:
    prompt_parts = [BASE_PROMPT.strip()]
    prompt_parts.append(
        "【本次任务不是从零起草，而是基于现有AI稿进行重写优化。】\n"
        "你必须保留原框架、核心设定、主线事件和章节结构，但要严格按照对比诊断修复薄弱部分。\n"
        "不要只做表面润色，必须重写关键场景、因果连接、情绪过渡和章尾钩子，让成稿明显优于旧稿。"
    )
    if extra_requirement.strip():
        prompt_parts.append(f"【额外要求】\n{extra_requirement.strip()}")
    if humanized:
        prompt_parts.append(HUMAN_FLAVOR_PROMPT.strip())
        if human_flavor_text.strip():
            prompt_parts.append("【生活气参考片段】\n" + human_flavor_text.strip())
    prompt_parts.append("【对比诊断转写后的重写指令】\n" + rewrite_guidance.strip())
    if blueprint_text.strip():
        prompt_parts.append(
            "【蓝图执行原则】\n"
            "下面这份章节执行蓝图是本次重写的强约束，不是参考摘要。\n"
            "蓝图中已经明确的爆点、冲突、越界细节、章尾钩子和付费卡点，必须保留并执行，不能弱化。"
        )
        prompt_parts.append("【章节执行蓝图】\n" + blueprint_text.strip())
    if use_fewshot and fewshot_text.strip():
        prompt_parts.append(
            "【以下是若干写作示例，请重点借鉴它们的节奏感、冲突推进、情绪卡点和钩子组织方式。"
            "这些示例偏导语风格，不要照搬成导语结构，而是借鉴其语言力度和爆点排布。】\n"
            + fewshot_text.strip()
        )
    prompt_parts.append("【小说拆解框架如下】\n" + framework_text.strip())
    prompt_parts.append("【当前待改AI稿如下】\n" + current_draft_text.strip())
    return "\n\n".join(part for part in prompt_parts if part.strip())


def build_messages(prompt: str) -> list[dict[str, str]]:
    system_message = (
        "你是一位成熟的商业短篇小说作者。"
        "你必须严格根据输入框架写作，只输出完整小说正文。"
        "不得输出分析、解释、提纲、备注。"
    )
    return [
        {"role": "system", "content": system_message},
        {"role": "user", "content": prompt},
    ]


def call_model(
    base_url: str,
    api_key: str,
    model: str,
    temperature: float,
    max_tokens: int,
    messages: list[dict[str, str]],
    request_timeout: int,
) -> str:
    if not api_key:
        raise ValueError("未检测到 API Key，请通过 --api-key 传入，或设置对应预设环境变量。")

    if is_responses_api(base_url):
        input_items = []
        for message in messages:
            role = "developer" if message["role"] == "system" else message["role"]
            input_items.append(
                {
                    "role": role,
                    "content": [{"type": "input_text", "text": message["content"]}],
                }
            )
        payload = {
            "model": model,
            "stream": False,
            "input": input_items,
            "max_output_tokens": max_tokens,
        }
    else:
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

    request = urllib.request.Request(
        resolve_request_url(base_url),
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=request_timeout, context=build_ssl_context()) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"API 请求失败：HTTP {exc.code}\n{detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"API 请求失败：{exc.reason}") from exc

    data = json.loads(raw)
    try:
        if is_responses_api(base_url):
            texts: list[str] = []
            for item in data.get("output", []):
                for content in item.get("content", []):
                    text = content.get("text")
                    if text:
                        texts.append(text)
            if not texts:
                raise KeyError("responses api output text missing")
            return "\n".join(texts).strip()
        return str(data["choices"][0]["message"]["content"]).strip()
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"无法解析 API 返回内容：{raw}") from exc


def ensure_output_path(framework_path: Path, output_arg: str | None) -> Path:
    if output_arg:
        output_path = Path(output_arg).expanduser().resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        return output_path
    DEFAULT_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    base_name = re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", framework_path.stem).strip("._") or "novel"
    return DEFAULT_OUTPUT_DIR / f"{base_name}_生成小说.txt"


def ensure_blueprint_output_path(framework_path: Path, output_arg: str | None) -> Path:
    if output_arg:
        output_path = Path(output_arg).expanduser().resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        return output_path
    DEFAULT_BLUEPRINT_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    base_name = re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", framework_path.stem).strip("._") or "novel"
    return DEFAULT_BLUEPRINT_OUTPUT_DIR / f"{base_name}_章节执行蓝图.txt"


def normalize_novel_text(text: str) -> str:
    cleaned = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    cleaned = re.sub(r"\n{2,}", "\n", cleaned)
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    return cleaned.strip() + "\n"


def validate_rewrite_args(args: argparse.Namespace) -> bool:
    has_original = bool(args.rewrite_original)
    has_draft = bool(args.rewrite_draft)
    if has_original != has_draft:
        raise ValueError("--rewrite-original 和 --rewrite-draft 必须一起传入。")
    return has_original and has_draft


def main() -> int:
    args = parse_args()
    rewrite_mode = validate_rewrite_args(args)
    blueprint_mode = bool(args.use_blueprint or args.blueprint_file)
    total_steps = 6
    if rewrite_mode:
        total_steps += 2
    if blueprint_mode:
        total_steps += 2
    print_progress(1, total_steps, "解析参数")
    framework_path = Path(args.framework).expanduser().resolve()

    print_progress(2, total_steps, "读取框架内容")
    print_info(f"框架文件：{framework_path}")
    framework_text = read_text(str(framework_path))

    print_progress(3, total_steps, "加载模型配置与 few-shot")
    fewshot_text = load_fewshot_text(args.fewshot_file) if args.use_fewshot else ""
    human_flavor_text = load_fewshot_text(args.human_flavor_file) if args.humanized else ""

    preset = API_PRESETS[args.api_preset]
    base_url = args.base_url or preset["url"]
    model = args.model or preset["model"]
    temperature = args.temperature if args.temperature is not None else float(preset["temperature"])
    api_key = resolve_api_key(args)
    print_info(f"框架字符数：{len(framework_text)}")
    print_info(f"模型预设：{args.api_preset}")
    print_info(f"模型名称：{model}")
    print_info(f"读取超时：{args.request_timeout}s")
    print_info(f"few-shot：{'开启' if args.use_fewshot else '关闭'}")
    print_info(f"生活气增强：{'开启' if args.humanized else '关闭'}")
    if args.use_fewshot:
        print_info(f"few-shot 文件：{Path(args.fewshot_file).expanduser().resolve()}")
        print_info(f"few-shot 字符数：{len(fewshot_text)}")
    if args.humanized:
        print_info(f"生活气参考文件：{Path(args.human_flavor_file).expanduser().resolve()}")
        print_info(f"生活气参考字符数：{len(human_flavor_text)}")

    current_step = 4
    rewrite_guidance = ""
    current_draft_text = ""
    blueprint_text = ""

    if rewrite_mode:
        print_progress(current_step, total_steps, "读取原文与待改AI稿")
        original_path = Path(args.rewrite_original).expanduser().resolve()
        draft_path = Path(args.rewrite_draft).expanduser().resolve()
        print_info(f"原文文件：{original_path}")
        print_info(f"待改AI稿：{draft_path}")
        current_step += 1

        print_progress(current_step, total_steps, "对比诊断并提炼重写指令")
        compare_config = CMP.CompareConfig(
            api_key=api_key,
            base_url=base_url,
            model=model,
            temperature=temperature,
            max_tokens=min(args.max_tokens, 9000),
            request_timeout=args.request_timeout,
        )
        compare_result, _compare_meta, _compare_raw = run_with_waiting_message(
            CMP.run_single_comparison,
            compare_config,
            original_path,
            draft_path,
            args.compare_max_chars,
            args.extra_requirement,
        )
        rewrite_guidance = build_rewrite_guidance(compare_result)
        current_draft_text = read_text(str(draft_path))
        print_info("已提炼出重写指令，后续将按差距最大的维度优先修正")
        current_step += 1

    if blueprint_mode:
        if args.blueprint_file:
            print_progress(current_step, total_steps, "读取章节执行蓝图")
            blueprint_path = Path(args.blueprint_file).expanduser().resolve()
            blueprint_text = read_text(str(blueprint_path))
            print_info(f"蓝图文件：{blueprint_path}")
            print_info(f"蓝图字符数：{len(blueprint_text)}")
        else:
            print_progress(current_step, total_steps, "生成章节执行蓝图")
            blueprint_prompt = build_blueprint_prompt(
                framework_text,
                args.extra_requirement,
                rewrite_guidance,
                args.humanized,
                human_flavor_text,
            )
            blueprint_messages = build_messages(blueprint_prompt)
            blueprint_text = run_with_waiting_message(
                call_model,
                base_url,
                api_key,
                model,
                temperature,
                min(args.max_tokens, 10000),
                blueprint_messages,
                args.request_timeout,
            )
            blueprint_path = ensure_blueprint_output_path(framework_path, args.blueprint_output)
            blueprint_path.write_text(blueprint_text.strip() + "\n", encoding="utf-8")
            print_info(f"蓝图字符数：{len(blueprint_text)}")
            print_info(f"蓝图输出：{blueprint_path}")
        current_step += 1

    if rewrite_mode:
        print_progress(current_step, total_steps, "构建重写提示词与消息")
        prompt = build_rewrite_prompt(
            framework_text,
            fewshot_text,
            human_flavor_text,
            args.extra_requirement,
            args.use_fewshot,
            args.humanized,
            rewrite_guidance,
            current_draft_text,
            blueprint_text,
        )
    else:
        print_progress(current_step, total_steps, "构建提示词与消息")
        prompt = build_prompt(
            framework_text,
            fewshot_text,
            human_flavor_text,
            args.extra_requirement,
            args.use_fewshot,
            args.humanized,
            blueprint_text,
        )

    messages = build_messages(prompt)
    print_info(f"提示词字符数：{len(prompt)}")
    current_step += 1

    print_progress(current_step, total_steps, "调用模型生成小说")
    result = run_with_waiting_message(
        call_model,
        base_url,
        api_key,
        model,
        temperature,
        args.max_tokens,
        messages,
        args.request_timeout,
    )
    print_info(f"返回字符数：{len(result)}")
    current_step += 1

    print_progress(current_step, total_steps, "写出结果文件")
    output_path = ensure_output_path(framework_path, args.output)
    output_path.write_text(normalize_novel_text(result), encoding="utf-8")

    print("生成完成：")
    print(f"- 输入框架: {framework_path}")
    print(f"- 输出小说: {output_path}")
    print(f"- 模型: {model}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n已取消。", file=sys.stderr)
        raise SystemExit(130)
