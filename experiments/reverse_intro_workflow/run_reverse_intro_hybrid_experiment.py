#!/usr/bin/env python3
"""Validate the hybrid reverse-intro workflow.

The earlier experiments showed a useful split:
- A_contract_first best preserves the intro contract.
- C_production_guarded best fits controlled production.
- B_doubao_iterative is useful only as bounded creative-fill.

This experiment asks the model to instantiate that hybrid chain and then
score it against two failure-prone baselines.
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

INTRO = """我的男友是真性情，说话从不过脑。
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

PROMPT = """
验证文辞AI逆工作流 Hybrid = A契约抽取 + C来源标注/校验 + B有限补全。
对照：contract_only=只抽契约；creative_only=只发散创意。
只输出合法 JSON，不要 markdown。所有数组最多3项，每项少于25字。
字段：
{
 "scores": {
  "hybrid": {"intro_fidelity":0,"writeability":0,"causality":0,"risk_control":0,"product_fit":0},
  "contract_only": {"intro_fidelity":0,"writeability":0,"causality":0,"risk_control":0,"product_fit":0},
  "creative_only": {"intro_fidelity":0,"writeability":0,"causality":0,"risk_control":0,"product_fit":0}
 },
 "winner": "",
 "why": [],
 "hybrid_chain": [],
 "contract": {"facts":[],"non_negotiables":[],"open_questions":[]},
 "fill_policy": [],
 "outline6": [{"chapter":1,"contract_ids":[],"causal":""}],
 "implementation_shape": [],
 "risks": []
}
【导语样例】
"""


def call_model(prompt: str) -> str:
    if not API_KEY:
        raise RuntimeError("VOLCENGINE_API_KEY is not set")
    client = OpenAI(base_url=BASE_URL, api_key=API_KEY, timeout=90)
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": "你是务实的中文网文产品实验负责人，只输出合法 JSON。",
            },
            {"role": "user", "content": prompt},
        ],
        temperature=0.18,
    )
    return response.choices[0].message.content.strip()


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


def write_markdown(payload: dict[str, Any], path: Path) -> None:
    result = payload["result"]
    scores = result.get("scores", {})
    lines = [
        "# 导语逆工作流混合方案实验",
        "",
        f"- 时间：{payload['timestamp']}",
        f"- 模型：{payload['model']}",
        "- 目标：验证 A契约抽取 + C生产强约束 + B有限补全 的混合链路。",
        "",
        "## 结论",
        "",
        f"- verdict：{result.get('verdict', '')}",
        "",
        "## 分数",
        "",
        "```json",
        json.dumps(scores, ensure_ascii=False, indent=2),
        "```",
        "",
        "## 实施形态",
        "",
    ]
    for item in result.get("implementation_shape", []):
        lines.append(f"- {item}")
    lines.extend([
        "",
        "## 完整 JSON",
        "",
        "```json",
        json.dumps(result, ensure_ascii=False, indent=2),
        "```",
    ])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    raw = call_model(PROMPT + INTRO)
    try:
        result = clean_json(raw)
    except Exception:
        result = {"parse_error": True, "raw": raw}
    payload = {
        "timestamp": timestamp,
        "model": MODEL,
        "intro": INTRO,
        "raw": raw,
        "result": result,
    }
    json_path = OUTPUT_DIR / f"reverse_intro_hybrid_{timestamp}.json"
    md_path = OUTPUT_DIR / f"reverse_intro_hybrid_{timestamp}.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(payload, md_path)
    print(json.dumps({"json_path": str(json_path), "md_path": str(md_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
