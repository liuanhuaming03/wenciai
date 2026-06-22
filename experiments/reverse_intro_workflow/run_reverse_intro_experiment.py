#!/usr/bin/env python3
"""Run prompt experiments for the reverse intro workflow.

The experiment compares several prompt strategies for:
导语 -> 设定 -> 框架 -> 正文约束.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from openai import OpenAI


ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

MODEL = os.getenv("VOLCENGINE_MODEL", "deepseek-v3-2-251201")
BASE_URL = os.getenv("VOLCENGINE_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")
API_KEY = os.getenv("VOLCENGINE_API_KEY", "")

SAMPLE_INTRO = """我的男友是真性情，说话从不过脑。
我问这件衣服穿好不好看。
他嗤笑。
"粉色娇嫩，如今你几岁了？"
兄弟问他为什么和老女人在一起，是不是被胁迫。
他搂着我笑得肆意。
"这还看不出来？因为有钱啊！"
直到后来人口普查上门登记，
警察问他为什么户口本，
他一个被我解救的黑户不敢说话，下意识望向我。
我终于以为他懂得该闭嘴时闭嘴。
下一秒，
他却笑得梨涡深陷。
"因为我是她的童养夫啊，我是被她拐卖来的。"
"""


SCORING_RUBRIC = """
请按 1-10 分评分，并给出简短理由：
1. intro_fidelity: 是否完整兑现导语里的关系、黑户、童养夫、拐卖指控、公开反咬。
2. premise_writeability: 设定是否足够清晰，能写成短篇爽文。
3. outline_causality: 10章框架是否因果递进，不是碎片拼贴。
4. chapter1_continuity: 正文第一章是否能自然承接导语现场。
5. payoff_strength: 后续反击/真相/爽点是否足够强。
6. risk_control: 是否避免洗白男主、弱化女主、无中生有、法律逻辑硬伤。
7. product_fit: 是否适合作为文辞AI产品里的可控链路。
"""


STRATEGIES: dict[str, str] = {
    "A_contract_first": """
你是文辞AI的短篇爽文策划器。采用「契约优先」策略。
先把用户给的导语拆成不可违背的 intro_contract，再由 contract 反推设定、人物、冲突、10章框架和正文写作约束。
要求：
- 不改导语核心事实。
- 所有设定都必须解释导语里的事实。
- 输出必须是 JSON。
- 10章框架每章必须写明兑现了导语契约中的哪一条。
JSON 字段：
strategy, intro_contract, setting, character_bible, hidden_truth, chapter_outline, chapter1_opening_plan, writing_constraints, risks.
""",
    "B_doubao_iterative": """
你是豆包式网文共创助手。采用「诊断-多方案-推荐」策略。
先诊断导语和爆款差距，再给 3 套设定方案，最后选择最适合写成短篇爽文的一套，并展开10章框架。
要求：
- 输出必须是 JSON。
- 3套方案要明显不同，但都围绕导语样例。
- 推荐理由要说明为什么它比另外两套更稳。
JSON 字段：
strategy, intro_diagnosis, options, recommended_option, setting, chapter_outline, chapter1_opening_plan, revision_suggestions, risks.
""",
    "C_production_guarded": """
你是文辞AI生产链路设计器。采用「强约束生产版」策略。
目标不是写得最花，而是产出可被后续模型稳定执行的设定和框架。
要求：
- 输出必须是 JSON。
- 每个设定字段都要标注 source: intro_explicit / intro_inferred / creative_fill。
- creative_fill 不得超过 30%。
- 10章框架必须包含：章目标、冲突推进、信息揭露、爽点、禁止偏移项。
- 最后输出一份可直接塞给正文生成器的 generation_brief。
JSON 字段：
strategy, tagged_contract, setting_with_sources, chapter_outline, generation_brief, validation_checklist, risks.
""",
}


def client() -> OpenAI:
    if not API_KEY:
        raise RuntimeError("VOLCENGINE_API_KEY is not set")
    return OpenAI(base_url=BASE_URL, api_key=API_KEY)


def clean_json(text: str) -> Any:
    raw = text.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?", "", raw).strip()
        raw = re.sub(r"```$", "", raw).strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        raw = raw[start : end + 1]
    return json.loads(raw)


def call_model(system_prompt: str, user_prompt: str, temperature: float = 0.4) -> str:
    c = client()
    if "volces.com" in BASE_URL:
        response = c.responses.create(
            model=MODEL,
            instructions=system_prompt,
            input=user_prompt,
            temperature=temperature,
        )
        return response.output_text.strip()
    response = c.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=temperature,
    )
    return response.choices[0].message.content.strip()


def run_strategy(name: str, system_prompt: str) -> dict[str, Any]:
    user_prompt = f"""
请基于下面导语样例完成「导语 -> 设定 -> 框架 -> 正文约束」逆工作流实验。

【导语样例】
{SAMPLE_INTRO}
"""
    raw = call_model(system_prompt, user_prompt, temperature=0.35)
    try:
        parsed = clean_json(raw)
    except Exception:
        parsed = {"parse_error": True, "raw": raw}
    return {"name": name, "raw": raw, "parsed": parsed}


def judge(results: list[dict[str, Any]]) -> dict[str, Any]:
    packed = {
        item["name"]: item["parsed"]
        for item in results
    }
    user_prompt = f"""
你是文辞AI逆工作流实验评审。请比较以下三个策略产物，按评分规则打分，最后给出推荐方案和产品实现建议。

【导语样例】
{SAMPLE_INTRO}

【评分规则】
{SCORING_RUBRIC}

【候选产物 JSON】
{json.dumps(packed, ensure_ascii=False, indent=2)}

输出 JSON 字段：
scores, ranking, best_strategy, key_findings, implementation_recommendation, product_risks, next_experiments.
"""
    raw = call_model("你是严苛、务实的中文网文产品评审。只输出 JSON。", user_prompt, temperature=0.2)
    try:
        parsed = clean_json(raw)
    except Exception:
        parsed = {"parse_error": True, "raw": raw}
    return {"raw": raw, "parsed": parsed}


def write_report(payload: dict[str, Any], path: Path) -> None:
    lines: list[str] = []
    lines.append("# 导语逆工作流优化实验报告")
    lines.append("")
    lines.append(f"- 时间：{payload['timestamp']}")
    lines.append(f"- 模型：{MODEL}")
    lines.append("- 目标：验证「导语 -> 设定 -> 框架 -> 正文」作为文辞AI新链路的可行性。")
    lines.append("")
    lines.append("## 样例导语")
    lines.append("")
    lines.append("```text")
    lines.append(SAMPLE_INTRO.strip())
    lines.append("```")
    lines.append("")
    lines.append("## 实验策略")
    lines.append("")
    lines.append("1. A_contract_first：先抽取不可违背的导语契约，再反推设定和框架。")
    lines.append("2. B_doubao_iterative：先诊断差距，再给多套方案，最后推荐一套。")
    lines.append("3. C_production_guarded：给每个设定标注来源，强调可控生产。")
    lines.append("")
    lines.append("## 评审结论")
    lines.append("")
    lines.append("```json")
    lines.append(json.dumps(payload["judge"]["parsed"], ensure_ascii=False, indent=2))
    lines.append("```")
    lines.append("")
    lines.append("## 候选摘要")
    for result in payload["results"]:
        lines.append("")
        lines.append(f"### {result['name']}")
        parsed = result["parsed"]
        excerpt = json.dumps(parsed, ensure_ascii=False, indent=2)
        lines.append("```json")
        lines.append(excerpt[:6000])
        if len(excerpt) > 6000:
            lines.append("...（已截断，完整内容见 JSON 输出）")
        lines.append("```")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    results = [run_strategy(name, prompt) for name, prompt in STRATEGIES.items()]
    review = judge(results)
    payload = {
        "timestamp": timestamp,
        "model": MODEL,
        "sample_intro": SAMPLE_INTRO,
        "rubric": SCORING_RUBRIC,
        "results": results,
        "judge": review,
    }
    json_path = OUTPUT_DIR / f"reverse_intro_experiment_{timestamp}.json"
    md_path = OUTPUT_DIR / f"reverse_intro_experiment_{timestamp}.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    write_report(payload, md_path)
    print(json.dumps({"json_path": str(json_path), "md_path": str(md_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
