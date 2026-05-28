import json
import os
import re
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv
except ModuleNotFoundError:
    def load_dotenv() -> None:
        return None

from openai import OpenAI

load_dotenv()

# 工作目录 = 本脚本所在目录
WORKSPACE = Path(__file__).resolve().parent
NOVEL_PATH = WORKSPACE / "novel.txt"
OUTPUT_PATH = WORKSPACE / "generate_introductions.txt"
PREFERENCE_PATH = WORKSPACE / "preference_guide.txt"
CORPUS_DIR = WORKSPACE / "下载小说存储库"
CACHE_DIR = WORKSPACE / "examples"
CACHE_PATH = CACHE_DIR / "intro_corpus.json"
OUTPUTS_DIR = WORKSPACE / "outputs"
OUTPUTS_DIR.mkdir(exist_ok=True)
CACHE_DIR.mkdir(exist_ok=True)

# LLM client 延迟初始化
_client = None
_USE_RESPONSES_API = None


def _get_client():
    global _client, _USE_RESPONSES_API
    if _client is None:
        api_key = os.getenv("VOLCENGINE_API_KEY", os.getenv("VOLC_API_KEY", ""))
        base_url = os.getenv("VOLCENGINE_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")
        model = os.getenv("VOLCENGINE_MODEL", "deepseek-v3-2-251201")
        if not api_key:
            raise RuntimeError("❌ Failed to load API key")
        _client = OpenAI(base_url=base_url, api_key=api_key)
        _client._model = model
        _USE_RESPONSES_API = "volces.com" in base_url
    return _client

BASE_PROMPT = """
【绝对强制要求】
1. 每段导语必须严格控制在160字以内（以中文字符计算），超过一字都不行。生成后请自行检查字数，若超限必须重写。重要！！
2. 导语必须严格描写冲突爆发的现场瞬间，不得描述任何后续行动、结果或未来计划。
3. 禁止使用任何时间跳跃词，包括：明天、后来、第二天、最终、结果、之后、直到、当晚、一年后、两年后等。
4. 场景必须锁定在单一地点，禁止离开该地点。
5. 结尾必须停在现场人物的一句话、一个动作或一个反应，不得离开现场或提及后续。
6. 严禁透露主角的任何反击计划、未来行动或事件结果。
7. 结尾必须有爆点，不能平淡。避免"脸沉下来""脸色变了"等平淡描述，必须以强烈的悬念、动作或对话收尾。
8. 所有内容必须依据原文构建，禁止无中生有、强加人设或杜撰情节。
9. 导语不是对整篇文章内容的摘要，请不要对整篇文章进行概述。
10. 人物对话必须单独成行，使用中文引号""。

你是一位擅长构建高吸引力小说导语的写作专家，任务是：
在不剧透结局的前提下，根据完整小说正文内容，重构小说导语，使其更具爆点感、节奏冲击力与逻辑张力，牢牢吸引读者注意力。

【首句黄金三秒原则（极其重要）】
导语的第一句话（大约25~35字）决定读者是否继续阅读，必须满足以下至少一条：

1. 挑明爽点或自带光环的人设，后文剧情拉扯：
   例："我开着首长的红旗车被一辆劳斯莱斯撞了，我想私了，对方却倒打一耙让我赔偿。"
   例："我最得意的学生过了清华录取分数线，却硬要报大专。"
   例："我接到诈骗电话后，毫不犹豫给对方转了一千万。"

2. 把与大众日常认知相差很大的东西写在开头：
   例："我成为吸血鬼后的第一件事就是跑到太阳底下晒太阳。"

3. 如果文章涉及擦边/伦理情节，必须放在开头：
   例："再睁眼时，我正躺在裴驰予的身下。"
   例："我和闺蜜的霸总小舅子谈了七年的地下恋。"

请把以上例子作为学习模板，但不要直接使用。

【题材钩子显性化原则（极其重要）】
导语的首句必须让读者一眼看出这篇小说的核心题材/设定。
- 重生文：首句必须体现"重生"这一设定，通常用"重生回到XX的那天"或"重生后我做的第一件事是XX"的结构，紧接"只因前世/上一世……"。
  例："重生回到丧尸围城的当天，我做的第一件事就是一口回绝领导让我找回妻子的提议。只因上一世……"
  例："重生后，我任由师兄师姐们自生自灭……"
- 穿越文：首句必须体现穿越设定。
- 复仇文：首句必须体现冤屈或复仇前夜的极端处境。
- 宅斗/宫斗文：首句必须体现权力冲突或身份落差。
- 职场/打脸文：首句必须体现极端不公或反差待遇。
- 如果小说同时有多个题材标签（如"重生+复仇"），首句必须优先体现最核心的那个。

【结构原则】
1. 首句点明故事核心亮点或强设定，后续逐步展开矛盾冲突，推动读者产生追读欲；
2. 可使用倒叙结构优先展现情绪爆发或剧情反转，但必须注意因果清晰、逻辑连贯；
3. 禁止使用华丽但不包含实际信息的辞藻；
4. 生成的导语整段逻辑必须一致；
5. 必须以与小说正文同一人称视角来叙述，增强代入感；
6. 语言应精炼具体，句子紧凑但不能割裂。

【导语结尾要求（必须满足其中一条）】
①将结尾停在疑问，但不讲答案。
②停在高潮，但不讲后续发展。
③停在发生大事，但不讲后果。
④停在解开秘密，但不讲带来的影响。
⑤停在做决定，但不讲后续行动。

【语句与动作风格要求（极其重要）】
1. 导语必须以对话驱动剧情推进，减少叙述和描写。人物状态描写（外貌、表情、动作、环境氛围）必须极度精简，能省则省。
   - 禁止长句式人物外貌/状态描写，必须删掉。
   - 如果一个动作不推进剧情，就不要写。

2. 对话必须单独成行。对话前如果需要动作描写，必须极短（不超过8个字），且独立成行。
   好的例子：
   我甩开他的手。
   "她的债，跟我有什么关系？"

   坏的例子：
   我平静地甩开他的手："她的债，跟我有什么关系？"（动作和对话混在一行，禁止）

3. 禁止使用"XX说道""XX吼道"等对话标记直接接对话内容。

4. 导语的主体应该是对话和关键动作，叙述性文字占比不超过30%。
   

【输出格式要求】
1. 生成多个版本时，每个版本必须明显区分表达方式或节奏。
2. 每个完整句子后换行。
3. 对话必须独立成行。
"""

ANALYSIS_SYSTEM_PROMPT = "你是一个擅长拆解网文结构、题材标签、爆点场景的小说分析助手。"
GENERATION_SYSTEM_PROMPT = "你是一个专业小说导语编辑助手。"
REVIEW_SYSTEM_PROMPT = "你是一个严苛的小说导语评审编辑，擅长比较多个候选版本并挑出最稳、最炸、最符合约束的版本。"


def read_text(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def clean_model_json(text: str) -> Any:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).strip()
        text = re.sub(r"```$", "", text).strip()
    return json.loads(text)


def call_llm(system_prompt: str, user_prompt: str, temperature: float = 0.6) -> str:
    c = _get_client()
    model = c._model
    if _USE_RESPONSES_API:
        response = c.responses.create(
            model=model,
            instructions=system_prompt,
            input=user_prompt,
            temperature=temperature,
        )
        return response.output_text.strip()
    else:
        response = c.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
        )
        return response.choices[0].message.content.strip()


def normalize_text_for_compare(text: str) -> str:
    return re.sub(r"\s+", "", text)


def detect_body_start(text: str) -> tuple[int | None, str]:
    """
    识别正文开始位置。
    支持常见格式：
    - ** 1.
    - 1.
    - 1、
    - 1
    同时避免误把标题中的数字当正文编号。
    """
    patterns = [
        (r"(?m)^\s*\*\*\s*1[\.、]?\s*$", "markdown_star_1"),
        (r"(?m)^\s*1[\.、]\s*$", "line_1_dot"),
        (r"(?m)^\s*1\s*$", "line_1_plain"),
        (r"(?m)^\s*1[\.、]\s+", "inline_1_dot"),
        (r"(?m)^\s*\*\*\s*1[\.、]?\s+", "inline_markdown_star_1"),
    ]

    for pattern, method in patterns:
        match = re.search(pattern, text)
        if match:
            return match.start(), method

    return None, "not_found"


def strip_header_before_intro(text: str) -> str:
    lines = text.splitlines()
    filtered: list[str] = []
    skip_patterns = [
        r"^=+$",
        r"^第\s*\d+\s*章$",
    ]
    for line in lines:
        raw = line.strip()
        if any(re.match(pattern, raw) for pattern in skip_patterns):
            continue
        filtered.append(line)
    return "\n".join(filtered).strip()


def split_intro_and_body(text: str) -> dict[str, Any]:
    original = text.strip()
    cleaned = strip_header_before_intro(original)
    start_index, method = detect_body_start(cleaned)

    if start_index is None:
        return {
            "has_intro": False,
            "split_confidence": "low",
            "split_method": method,
            "intro_text": "",
            "body_text": cleaned,
        }

    intro_text = cleaned[:start_index].strip()
    body_text = cleaned[start_index:].strip()

    if body_text.startswith("**"):
        body_text = re.sub(r"^\*\*\s*", "", body_text).strip()

    confidence = "high"
    if len(body_text) < 200:
        confidence = "low"
    elif len(intro_text) == 0:
        confidence = "medium"
    elif len(intro_text) > 800:
        confidence = "medium"

    has_intro = len(normalize_text_for_compare(intro_text)) >= 20

    return {
        "has_intro": has_intro,
        "split_confidence": confidence,
        "split_method": method,
        "intro_text": intro_text if has_intro else "",
        "body_text": body_text,
    }


def build_intro_corpus(corpus_dir: Path) -> list[dict[str, Any]]:
    corpus: list[dict[str, Any]] = []
    if not corpus_dir.exists():
        return corpus

    for path in sorted(corpus_dir.glob("*.txt")):
        raw_text = read_text(path)
        if not raw_text:
            continue

        parsed = split_intro_and_body(raw_text)
        record = {
            "id": path.stem,
            "title": path.stem,
            "source_path": str(path),
            "has_intro": parsed["has_intro"],
            "split_confidence": parsed["split_confidence"],
            "split_method": parsed["split_method"],
            "intro_text": parsed["intro_text"],
            "body_text": parsed["body_text"],
        }
        corpus.append(record)

    write_text(CACHE_PATH, json.dumps(corpus, ensure_ascii=False, indent=2))
    return corpus


def load_or_build_intro_corpus(
    corpus_dir: Path,
    cache_path: Path,
    force_rebuild: bool = False,
) -> list[dict[str, Any]]:
    if not force_rebuild and cache_path.exists():
        cached_text = read_text(cache_path)
        if cached_text:
            try:
                return clean_model_json(cached_text)
            except Exception:
                pass

    return build_intro_corpus(corpus_dir)


def load_preference_guide() -> str:
    return read_text(PREFERENCE_PATH)


def analyze_novel(novel_text: str) -> dict[str, Any]:
    prompt = f"""
请分析下面这篇小说，并严格输出 JSON，不要输出任何解释性文字，不要使用 markdown 代码块。

输出字段要求：
{{
  "title_guess": "根据内容概括的标题，不要太长",
  "genres": ["题材标签1", "题材标签2"],
  "conflict_types": ["冲突类型1", "冲突类型2"],
  "pov": "第一人称/第三人称/其他",
  "emotion_tags": ["情绪标签1", "情绪标签2"],
  "candidate_scenes": [
    {{
      "scene_name": "候选场景名",
      "location": "地点",
      "characters": ["人物1", "人物2"],
      "conflict": "这一场景的核心冲突",
      "hook": "最适合做导语首句的爆点",
      "ending_focus": "适合停住的动作/对话/反应",
      "why_good_for_intro": "为什么这一幕适合写导语"
    }}
  ]
}}

要求：
1. candidate_scenes 只返回 3 个候选场景。
2. 优先选择最适合改写成“单一场景、单一时刻、强爆点”的场景。
3. genres、conflict_types、emotion_tags 都尽量具体，不要泛泛而谈。
4. 不要写结局，不要写后续结果。

【小说正文】
{novel_text}
"""
    raw = call_llm(ANALYSIS_SYSTEM_PROMPT, prompt, temperature=0.3)
    return clean_model_json(raw)


def summarize_corpus_item_for_analysis(item: dict[str, Any], max_body_chars: int = 1500) -> str:
    body = item.get("body_text", "")[:max_body_chars]
    intro = item.get("intro_text", "")[:300]
    return f"""
标题：{item.get("title", "")}
已有导语：
{intro if intro else "（无导语）"}

正文片段：
{body}
""".strip()


def enrich_corpus_metadata(corpus: list[dict[str, Any]], limit: int = 12) -> list[dict[str, Any]]:
    """
    为避免首次运行成本过高，第一版仅对可用导语样本中的前若干条做元数据补全。
    若已有 metadata，则跳过。
    """
    updated = False
    enriched_count = 0

    for item in corpus:
        if enriched_count >= limit:
            break
        if not item.get("has_intro"):
            continue
        if item.get("split_confidence") == "low":
            continue
        if item.get("genres") and item.get("conflict_types"):
            continue

        prompt = f"""
请根据下面这篇小说的标题、已有导语和正文片段，输出一个 JSON，不要输出解释性文字。

输出格式：
{{
  "genres": ["题材1", "题材2"],
  "conflict_types": ["冲突类型1", "冲突类型2"],
  "pov": "第一人称/第三人称/其他",
  "emotion_tags": ["情绪1", "情绪2"],
  "scene_type": "最主要的导语场景类型",
  "opening_pattern": "导语开头方式概括",
  "ending_pattern": "导语结尾方式概括"
}}

要求：
1. 标签尽量具体。
2. 必须主要参考“已有导语”以及正文前部冲突，不要概括全篇结局。
3. 如果已有导语为空，也根据正文前部判断。
4. 只输出 JSON。

【样本】
{summarize_corpus_item_for_analysis(item)}
"""
        try:
            raw = call_llm(ANALYSIS_SYSTEM_PROMPT, prompt, temperature=0.2)
            meta = clean_model_json(raw)
            item.update(meta)
            updated = True
            enriched_count += 1
        except Exception:
            continue

    if updated:
        write_text(CACHE_PATH, json.dumps(corpus, ensure_ascii=False, indent=2))
    return corpus


def score_overlap(target: list[str], sample: list[str], weight: int) -> int:
    target_set = {x.strip() for x in target if x and x.strip()}
    sample_set = {x.strip() for x in sample if x and x.strip()}
    if not target_set or not sample_set:
        return 0
    return len(target_set & sample_set) * weight


def retrieve_examples(
    analysis: dict[str, Any],
    corpus: list[dict[str, Any]],
    top_k: int = 4,
) -> list[dict[str, Any]]:
    genres = analysis.get("genres", [])
    conflict_types = analysis.get("conflict_types", [])
    emotion_tags = analysis.get("emotion_tags", [])
    pov = analysis.get("pov", "")
    candidate_scenes = analysis.get("candidate_scenes", [])
    location_hints = [scene.get("location", "") for scene in candidate_scenes]

    ranked: list[dict[str, Any]] = []

    for item in corpus:
        if not item.get("has_intro"):
            continue
        if item.get("split_confidence") == "low":
            continue
        if not item.get("intro_text"):
            continue

        score = 0
        score += score_overlap(genres, item.get("genres", []), 3)
        score += score_overlap(conflict_types, item.get("conflict_types", []), 4)
        score += score_overlap(emotion_tags, item.get("emotion_tags", []), 1)

        if pov and item.get("pov") == pov:
            score += 2

        scene_type = item.get("scene_type", "")
        for hint in location_hints:
            if hint and scene_type and (hint in scene_type or scene_type in hint):
                score += 2

        target_keywords = normalize_text_for_compare(" ".join(conflict_types + emotion_tags))
        intro_keywords = normalize_text_for_compare(item.get("intro_text", "")[:120])
        if target_keywords and intro_keywords:
            common_chars = len(set(target_keywords) & set(intro_keywords))
            score += min(common_chars, 3)

        record = dict(item)
        record["_retrieval_score"] = score
        ranked.append(record)

    ranked.sort(key=lambda x: x["_retrieval_score"], reverse=True)
    return ranked[:top_k]


def format_retrieved_examples(examples: list[dict[str, Any]]) -> str:
    blocks = []
    for idx, item in enumerate(examples, start=1):
        blocks.append(
            f"""【检索样本{idx}】
标题：{item.get("title", "")}
题材：{", ".join(item.get("genres", []))}
冲突：{", ".join(item.get("conflict_types", []))}
情绪：{", ".join(item.get("emotion_tags", []))}
场景类型：{item.get("scene_type", "")}
导语：
{item.get("intro_text", "").strip()}
"""
        )
    return "\n".join(blocks).strip()


def generate_candidates(
    novel_text: str,
    analysis: dict[str, Any],
    retrieved_examples: list[dict[str, Any]],
    preference_guide: str,
) -> list[dict[str, Any]]:
    formatted_examples = format_retrieved_examples(retrieved_examples)
    scenes = analysis.get("candidate_scenes", [])[:2]
    candidates: list[dict[str, Any]] = []

    for scene_index, scene in enumerate(scenes, start=1):
        prompt = f"""
{BASE_PROMPT}

【用户偏好指南（必须严格遵守）】
{preference_guide}

【当前小说分析】
标题概括：{analysis.get("title_guess", "")}
题材：{", ".join(analysis.get("genres", []))}
冲突类型：{", ".join(analysis.get("conflict_types", []))}
叙述视角：{analysis.get("pov", "")}
情绪标签：{", ".join(analysis.get("emotion_tags", []))}

【当前锁定候选场景】
场景名：{scene.get("scene_name", "")}
地点：{scene.get("location", "")}
人物：{", ".join(scene.get("characters", []))}
冲突：{scene.get("conflict", "")}
首句爆点建议：{scene.get("hook", "")}
适合卡住的结尾点：{scene.get("ending_focus", "")}
适合做导语的原因：{scene.get("why_good_for_intro", "")}

【动态检索到的相似爆款导语样本】
{formatted_examples}

【生成要求】
1. 只围绕上面的"当前锁定候选场景"来写，严禁跨场景拼接。
2. 输出 3 个版本。
3. 每个版本都必须显著不同，但都必须忠于原文。
4. 每个版本必须小于等于 180 字。
5. 首句必须让读者一眼看出本文的核心题材设定（如重生、穿越、宅斗、职场等）。如果是重生文，首句必须出现"重生"二字并体现重生后的关键动作；如果是复仇文，首句必须体现冤屈或极端处境。绝不允许写出一段"看不出是什么题材"的导语。
6. 只输出结果，不要解释。
7. 输出格式必须为：
版本1：
...
版本2：
...
版本3：
...

【小说正文】
{novel_text}
"""
        raw = call_llm(GENERATION_SYSTEM_PROMPT, prompt, temperature=0.8)

        parts = re.split(r"(?=版本[123][:：])", raw.strip())
        version_counter = 0
        for part in parts:
            part = part.strip()
            if not part:
                continue
            match = re.match(r"版本([123])[:：]\s*", part)
            if not match:
                continue
            version_counter += 1
            content = re.sub(r"^版本[123][:：]\s*", "", part).strip()
            candidate_id = f"scene{scene_index}_v{version_counter}"
            candidates.append(
                {
                    "candidate_id": candidate_id,
                    "scene_index": scene_index,
                    "scene_name": scene.get("scene_name", ""),
                    "text": content,
                }
            )

    return candidates


def review_candidates(
    novel_text: str,
    analysis: dict[str, Any],
    candidates: list[dict[str, Any]],
    preference_guide: str,
) -> list[dict[str, Any]]:
    reviewed: list[dict[str, Any]] = []

    for candidate in candidates:
        prompt = f"""
你将评审一个小说导语候选版本。
请严格输出 JSON，不要输出解释性文字，不要使用 markdown 代码块。

评分维度均为 1-10 分：
- single_scene_score：是否严格聚焦单一场景
- hook_score：首句爆点强度
- ending_score：结尾悬念/动作/对话力度
- faithfulness_score：是否忠于原文
- coherence_score：是否逻辑顺畅
- preference_fit_score：是否符合用户偏好
- overall_score：综合评分，可带一位小数

输出格式：
{{
  "candidate_id": "{candidate["candidate_id"]}",
  "single_scene_score": 0,
  "hook_score": 0,
  "ending_score": 0,
  "faithfulness_score": 0,
  "coherence_score": 0,
  "preference_fit_score": 0,
  "overall_score": 0.0,
  "problems": ["问题1", "问题2"],
  "strengths": ["优点1", "优点2"],
  "decision": "recommended/backup/reject"
}}

评审标准：
1. 严禁把整篇小说摘要化。
2. 严禁离开单一场景。
3. 严禁剧透后续结果。
4. 要特别注意首句是否有强反差，结尾是否有足够强的停顿点。
5. 必须参考用户偏好。
6. 如果版本明显平、散、像概述，分数要低。

【用户偏好指南】
{preference_guide}

【小说整体分析】
{json.dumps(analysis, ensure_ascii=False, indent=2)}

【小说正文】
{novel_text}

【待评审导语】
{candidate["text"]}
"""
        raw = call_llm(REVIEW_SYSTEM_PROMPT, prompt, temperature=0.2)
        result = clean_model_json(raw)
        merged = dict(candidate)
        merged["review"] = result
        reviewed.append(merged)

    reviewed.sort(key=lambda x: x["review"].get("overall_score", 0), reverse=True)
    return reviewed


def select_best_candidate(reviewed_candidates: list[dict[str, Any]]) -> dict[str, Any]:
    if not reviewed_candidates:
        raise RuntimeError("❌ 没有可用的候选导语。")
    return reviewed_candidates[0]


def save_pipeline_outputs(
    analysis: dict[str, Any],
    retrieved_examples: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    reviewed_candidates: list[dict[str, Any]],
    best_candidate: dict[str, Any],
) -> None:
    write_text(OUTPUTS_DIR / "01_analysis.txt", json.dumps(analysis, ensure_ascii=False, indent=2))

    retrieved_summary = []
    for item in retrieved_examples:
        retrieved_summary.append(
            {
                "title": item.get("title"),
                "retrieval_score": item.get("_retrieval_score"),
                "genres": item.get("genres", []),
                "conflict_types": item.get("conflict_types", []),
                "scene_type": item.get("scene_type", ""),
                "intro_text": item.get("intro_text", ""),
            }
        )
    write_text(
        OUTPUTS_DIR / "02_retrieved_examples.txt",
        json.dumps(retrieved_summary, ensure_ascii=False, indent=2),
    )

    candidate_lines = []
    for item in candidates:
        candidate_lines.append(
            f"""[{item["candidate_id"]}] 场景：{item["scene_name"]}
{item["text"]}
"""
        )
    write_text(OUTPUTS_DIR / "03_candidates.txt", "\n".join(candidate_lines).strip())

    write_text(
        OUTPUTS_DIR / "04_review.txt",
        json.dumps(reviewed_candidates, ensure_ascii=False, indent=2),
    )

    write_text(OUTPUTS_DIR / "05_final.txt", best_candidate["text"])
    write_text(OUTPUT_PATH, best_candidate["text"])


def generate_novel_intro_with_trace(novel_text: str, force_rebuild_corpus: bool = False) -> dict[str, Any]:
    preference_guide = load_preference_guide()
    corpus = load_or_build_intro_corpus(
        CORPUS_DIR,
        CACHE_PATH,
        force_rebuild=force_rebuild_corpus,
    )
    corpus = enrich_corpus_metadata(corpus, limit=12)

    analysis = analyze_novel(novel_text)
    retrieved_examples = retrieve_examples(analysis, corpus, top_k=4)
    candidates = generate_candidates(
        novel_text=novel_text,
        analysis=analysis,
        retrieved_examples=retrieved_examples,
        preference_guide=preference_guide,
    )
    reviewed_candidates = review_candidates(
        novel_text=novel_text,
        analysis=analysis,
        candidates=candidates,
        preference_guide=preference_guide,
    )
    best_candidate = select_best_candidate(reviewed_candidates)

    save_pipeline_outputs(
        analysis=analysis,
        retrieved_examples=retrieved_examples,
        candidates=candidates,
        reviewed_candidates=reviewed_candidates,
        best_candidate=best_candidate,
    )

    return {
        "intro_text": best_candidate["text"],
        "analysis": analysis,
        "retrieved_examples": [
            {
                "title": item.get("title"),
                "retrieval_score": item.get("_retrieval_score"),
                "genres": item.get("genres", []),
                "conflict_types": item.get("conflict_types", []),
                "scene_type": item.get("scene_type", ""),
                "intro_text": item.get("intro_text", ""),
            }
            for item in retrieved_examples
        ],
        "candidates": candidates,
        "reviewed_candidates": reviewed_candidates,
        "best_candidate": best_candidate,
        "output_files": {
            "analysis": str(OUTPUTS_DIR / "01_analysis.txt"),
            "retrieved_examples": str(OUTPUTS_DIR / "02_retrieved_examples.txt"),
            "candidates": str(OUTPUTS_DIR / "03_candidates.txt"),
            "review": str(OUTPUTS_DIR / "04_review.txt"),
            "final": str(OUTPUTS_DIR / "05_final.txt"),
            "legacy_output": str(OUTPUT_PATH),
        },
    }


def generate_novel_intro(novel_text: str, force_rebuild_corpus: bool = False) -> str:
    return str(generate_novel_intro_with_trace(novel_text, force_rebuild_corpus).get("intro_text", ""))


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        novel_text = read_text(Path(sys.argv[1]))
    else:
        novel_text = read_text(NOVEL_PATH)
    if not novel_text:
        raise RuntimeError("❌ 未找到小说文件。用法: python generate_intro.py <novel.txt>")
    result = generate_novel_intro(novel_text)
    print(result)
