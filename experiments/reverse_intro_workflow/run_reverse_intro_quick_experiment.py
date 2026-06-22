#!/usr/bin/env python3
"""Quick version of the reverse intro workflow experiment."""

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
你是文辞AI产品实验员。请基于导语样例，比较三种「导语->设定->框架->正文」逆工作流策略：
A 契约优先：先提取不可违背的导语契约，再反推设定和6章框架。
B 豆包式迭代：先诊断爆款差距，再给3套设定方案，选1套生成6章框架。
C 生产强约束：给设定字段标注来源 intro_explicit/intro_inferred/creative_fill，再生成可控6章框架。

请一次性输出 JSON，不要 markdown。字段：
{
  "intro_contract": {},
  "strategy_outputs": {
    "A": {"setting": {}, "outline6": [], "pros": [], "cons": []},
    "B": {"diagnosis": [], "options": [], "recommended": {}, "outline6": [], "pros": [], "cons": []},
    "C": {"tagged_setting": {}, "outline6": [], "generation_brief": "", "pros": [], "cons": []}
  },
  "scores": {
    "A": {"intro_fidelity": 0, "writeability": 0, "causality": 0, "product_fit": 0},
    "B": {"intro_fidelity": 0, "writeability": 0, "causality": 0, "product_fit": 0},
    "C": {"intro_fidelity": 0, "writeability": 0, "causality": 0, "product_fit": 0}
  },
  "winner": "",
  "implementation_recommendation": [],
  "risks": [],
  "next_experiments": []
}

评分为1-10整数。6章框架每章只写一句，但必须体现因果递进。

【导语样例】
"""


def call_model(user_prompt: str) -> str:
    if not API_KEY:
        raise RuntimeError("VOLCENGINE_API_KEY is not set")
    c = OpenAI(base_url=BASE_URL, api_key=API_KEY, timeout=60)
    response = c.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": "你是务实的中文网文产品实验员，只输出合法 JSON。"},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.25,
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
    lines = [
        "# 导语逆工作流快速实验",
        "",
        f"- 时间：{payload['timestamp']}",
        f"- 模型：{payload['model']}",
        "- 目标：比较 A契约优先 / B豆包式迭代 / C生产强约束 三种逆工作流策略。",
        "",
        "## 结论摘要",
        "",
        f"- 推荐策略：{payload['result'].get('winner', '')}",
        "",
        "## 模型评审 JSON",
        "",
        "```json",
        json.dumps(payload["result"], ensure_ascii=False, indent=2),
        "```",
    ]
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
    json_path = OUTPUT_DIR / f"reverse_intro_quick_{timestamp}.json"
    md_path = OUTPUT_DIR / f"reverse_intro_quick_{timestamp}.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(payload, md_path)
    print(json.dumps({"json_path": str(json_path), "md_path": str(md_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
