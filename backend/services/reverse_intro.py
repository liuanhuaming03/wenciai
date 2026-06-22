from __future__ import annotations

import json
import re
from typing import Any, Callable


ChatCallable = Callable[..., str]
ReferenceRetriever = Callable[..., list[dict[str, Any]]]
FRAMEWORK_FIELD_LABELS = ("剧情", "文章情绪", "读者情绪", "本章节奏")
CHINESE_NUMERALS = {
    "零": 0,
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
    "十": 10,
}


class ReverseIntroService:
    """Generate the parallel reverse-intro planning artifacts.

    This service is intentionally independent from the original four-step
    workflow. The UI can share generated framework text later, but the contract
    and planning prompts remain scoped to reverse-intro mode.
    """

    def __init__(self, chat: ChatCallable, reference_retriever: ReferenceRetriever | None = None):
        self._chat = chat
        self._reference_retriever = reference_retriever

    def analyze_intro(self, intro_text: str, model: str = "volcengine") -> dict[str, Any]:
        intro = str(intro_text or "").strip()
        raw = self._chat(
            model=model,
            system_prompt=(
                "你是文辞AI导语定制模式的策划分析器。只输出合法 JSON。"
                "不要写 markdown，不要改写导语事实。"
            ),
            user_prompt=self._build_analyze_prompt(intro),
            temperature=0.2,
            max_tokens=4096,
        )
        result = self._json_from_model(raw)
        contract = result.get("contract") if isinstance(result.get("contract"), dict) else {}
        normalized = {
            "mode": "reverse_intro",
            "intro_text": intro,
            "contract": {
                "facts": self._list(contract.get("facts")),
                "non_negotiables": self._list(contract.get("non_negotiables")),
                "open_questions": self._list(contract.get("open_questions")),
                "risk_terms": self._list(contract.get("risk_terms")),
            },
            "diagnosis": self._list(result.get("diagnosis")),
            "raw": raw,
        }
        return normalized

    def generate_plan(
        self,
        *,
        intro_text: str,
        contract: dict[str, Any],
        chapter_count: int,
        model: str = "volcengine",
    ) -> dict[str, Any]:
        intro = str(intro_text or "").strip()
        count = 10 if int(chapter_count or 6) == 10 else 6
        references = self._retrieve_references(intro_text=intro, contract=contract)
        raw = self._chat(
            model=model,
            system_prompt=(
                "你是文辞AI导语定制模式的框架生成器。只输出合法 JSON。"
                "必须保持原系统工作流并行，不要把导语定制当成原四步流程。"
            ),
            user_prompt=self._build_plan_prompt(intro, contract, count, references),
            temperature=0.25,
            max_tokens=8192,
        )
        try:
            result = self._json_from_model(raw)
        except json.JSONDecodeError:
            raw = self._chat(
                model=model,
                system_prompt="你是文辞AI导语定制模式的 JSON 修复与压缩器。只输出合法 JSON。",
                user_prompt=self._build_compact_plan_prompt(intro, contract, count, raw, references),
                temperature=0.1,
                max_tokens=8192,
            )
            result = self._json_from_model(raw)
        quality_issues = self._framework_quality_issues(result, count)
        if quality_issues:
            raw = self._chat(
                model=model,
                system_prompt="你是文辞AI导语定制模式的框架质检与重写器。只输出合法 JSON。",
                user_prompt=self._build_quality_repair_prompt(
                    intro_text=intro,
                    contract=contract,
                    chapter_count=count,
                    invalid_result=result,
                    quality_issues=quality_issues,
                    references=references,
                ),
                temperature=0.18,
                max_tokens=8192,
            )
            result = self._json_from_model(raw)
        framework_text = self._normalize_framework_text(result, count)
        return {
            "mode": "reverse_intro",
            "chapter_count": count,
            "tagged_setting": result.get("tagged_setting") if isinstance(result.get("tagged_setting"), dict) else {},
            "creative_fill_options": self._list(result.get("creative_fill_options")),
            "rag_references": references,
            "rag_reference_usage": self._list(result.get("rag_reference_usage")),
            "male_lead_consistency_contract": result.get("male_lead_consistency_contract")
            if isinstance(result.get("male_lead_consistency_contract"), dict)
            else {},
            "chapter_contract_map": self._list(result.get("chapter_contract_map")),
            "chapter_outline": self._list(result.get("chapter_outline")),
            "framework_text": framework_text,
            "generation_brief": result.get("generation_brief") or "",
            "validation_checklist": self._list(result.get("validation_checklist")),
            "raw": raw,
        }

    @staticmethod
    def _build_analyze_prompt(intro_text: str) -> str:
        return f"""
请基于【导语样例】抽取导语定制模式所需的故事契约。

要求：
1. facts 只写导语明确给出的事实。
2. non_negotiables 写正文必须兑现的阅读承诺。
3. open_questions 写导语留下、需要后续设定补全的问题。
4. risk_terms 写敏感词或需要上下文处理的风险点。
5. diagnosis 只诊断导语变正文时的缺口，不要改题材。

输出 JSON：
{{
  "contract": {{
    "facts": [],
    "non_negotiables": [],
    "open_questions": [],
    "risk_terms": []
  }},
  "diagnosis": []
}}

【导语样例】
{intro_text}
""".strip()

    def _build_plan_prompt(
        self,
        intro_text: str,
        contract: dict[str, Any],
        chapter_count: int,
        references: list[dict[str, Any]] | None = None,
    ) -> str:
        return f"""
请基于【导语样例】和【导语契约】，生成导语定制模式的设定和 {chapter_count} 章框架。

重要边界：
1. 这是与原系统四步工作流并行的新模式。
2. 不能改变导语明确事实。
3. creative_fill 只能补导语未说明的前史、职业、动机、因果。
4. 每个设定字段必须标注 source：intro_explicit / intro_inferred / creative_fill。
5. 每章必须写 contract_ids，说明兑现了哪些导语契约。
6. 必须先写 male_lead_consistency_contract，解释男主“毒舌/羞辱”和“依赖/深情”如何来自同一个核心动机。
7. 每章框架都要埋男主一致性种子，禁止从刻薄 PUA 直接跳到深情忠犬。
8. 必须参考【RAG参考片段】，在 rag_reference_usage 里说明借鉴了哪些片段的写法或结构；如果没有片段，则明确写空数组。
9. framework_text 必须严格使用原工作流章节格式，不允许写成“第一章：展现……”这类一句话摘要。
10. 每章必须包含并仅按顺序包含四个字段：剧情： / 文章情绪： / 读者情绪： / 本章节奏：。
11. 10 章框架中，人口普查、童养夫、被拐卖这些最大爆点不得早于第 7 章；第 1-6 章只能埋证件、户籍、过往救助、回避登记等线索。
12. 前 3 章必须先建立“毒舌伤人 + 可见反向补偿动作 + 女主反应升级”，不能直接进入回忆解释。
13. 后半段必须有现实后果、证据、询问、关系选择或代价，不能连续写甜宠升温和关系稳定。
14. 每章 plot 必须写具体场景、人物动作、信息增量和章尾压力，不写“出现一些情况 / 微妙变化 / 面临压力 / 未来方向 / 稳定发展”这类空话。

输出 JSON：
{{
  "tagged_setting": {{}},
  "creative_fill_options": [],
  "male_lead_consistency_contract": {{
    "core_drive": "",
    "behavior_rules": [],
    "transition_beats": [],
    "forbidden_breaks": []
  }},
  "rag_reference_usage": [],
  "chapter_outline": [
    {{"chapter": 1, "plot": "", "article_emotion": "", "reader_emotion": "", "pace": ""}}
  ],
  "chapter_contract_map": [
    {{"chapter": 1, "contract_ids": [], "goal": "", "causal": "", "male_lead_seed": "", "reference_ids": []}}
  ],
  "framework_text": "第1章：\\n剧情：...\\n文章情绪：...\\n读者情绪：...\\n本章节奏：...\\n\\n第2章：\\n剧情：...\\n文章情绪：...\\n读者情绪：...\\n本章节奏：...",
  "generation_brief": "",
  "validation_checklist": []
}}

【导语契约】
{json.dumps(contract, ensure_ascii=False, indent=2)}

【男主行为一致性契约要求】
- 先给男主一个稳定核心动机，例如“怕被抛弃，所以用玩笑/刻薄抢先解除亲密压力”。
- 每次他说伤人话，必须同步出现一个可见的反向证据：停顿、补偿动作、回避眼神、事后修正、保护性行为。
- “不会表达”不能替代“当众羞辱”的动机解释，必须写清他说出口的防御机制和代价。
- 黑户/被解救/童养夫爆点要逐步埋线，不能到人口普查时突然切换人设。

【RAG参考片段】
{self._format_references_for_prompt(references or [])}

【导语样例】
{intro_text}
""".strip()

    def _build_compact_plan_prompt(
        self,
        intro_text: str,
        contract: dict[str, Any],
        chapter_count: int,
        invalid_output: str,
        references: list[dict[str, Any]] | None = None,
    ) -> str:
        return f"""
上一轮输出不是合法 JSON 或内容过长，请改为输出【紧凑 JSON】。

硬性要求：
1. 只输出一个 JSON 对象，不要 markdown，不要解释。
2. framework_text 保持 {chapter_count} 章，且必须使用原工作流标准格式：第N章： + 剧情： + 文章情绪： + 读者情绪： + 本章节奏：。
3. tagged_setting 只保留 6 个以内核心字段，每个字段必须有 value 和 source。
4. male_lead_consistency_contract 必须保留，解决男主前后行为一致性。
5. chapter_contract_map 必须覆盖第 1 章和第 {chapter_count} 章，每项保留 male_lead_seed。
6. rag_reference_usage 必须保留，说明参考片段如何被用来避免 AI 套路感。
7. 不要改动导语明确事实。
8. 不允许输出“第一章：展现……”这种一句话粗摘要。

输出 JSON：
{{
  "tagged_setting": {{}},
  "creative_fill_options": [],
  "male_lead_consistency_contract": {{}},
  "rag_reference_usage": [],
  "chapter_outline": [],
  "chapter_contract_map": [],
  "framework_text": "",
  "generation_brief": "",
  "validation_checklist": []
}}

【导语契约】
{json.dumps(contract, ensure_ascii=False, indent=2)}

【RAG参考片段】
{self._format_references_for_prompt(references or [])}

【导语样例】
{intro_text}

【上一轮无效输出预览】
{str(invalid_output or "")[:1200]}
""".strip()

    def _build_quality_repair_prompt(
        self,
        *,
        intro_text: str,
        contract: dict[str, Any],
        chapter_count: int,
        invalid_result: dict[str, Any],
        quality_issues: list[str],
        references: list[dict[str, Any]] | None = None,
    ) -> str:
        return f"""
上一轮框架质量不达标，请重写为可进入正文生成的标准章节框架。

质量问题：
{chr(10).join(f"- {item}" for item in quality_issues)}

硬性重写规则：
1. 只输出合法 JSON，不要 markdown，不要解释。
2. 必须输出 chapter_outline，数量固定 {chapter_count} 章。
3. 每章 plot 必须是具体可写正文的场景，不写“出现一些情况 / 微妙变化 / 面临压力 / 未来方向 / 稳定发展”这类空话。
4. 10 章框架中，人口普查、童养夫、被拐卖这些最大爆点不得早于第 7 章；第 1-6 章只能埋证件、户籍、过往救助、回避登记等线索。
5. 6 章框架中，人口普查和童养夫爆点不得早于第 4 章。
6. 前 3 章必须先建立“毒舌伤人 + 可见反向补偿动作 + 女主反应升级”，不能直接进入回忆解释。
7. 后半段必须有现实后果、证据、询问、关系选择或代价，不能连续甜宠升温。
8. 男主成长必须表现为具体选择：该闭嘴时闭嘴、该说清时说清；不能只写“更加珍惜/感情稳定”。
9. 每章必须给 article_emotion、reader_emotion、pace，最终 framework_text 会由系统重建为原工作流四字段格式。

输出 JSON：
{{
  "tagged_setting": {{}},
  "creative_fill_options": [],
  "male_lead_consistency_contract": {{
    "core_drive": "",
    "behavior_rules": [],
    "transition_beats": [],
    "forbidden_breaks": []
  }},
  "rag_reference_usage": [],
  "chapter_outline": [
    {{"chapter": 1, "plot": "", "article_emotion": "", "reader_emotion": "", "pace": ""}}
  ],
  "chapter_contract_map": [],
  "framework_text": "",
  "generation_brief": "",
  "validation_checklist": []
}}

【导语契约】
{json.dumps(contract, ensure_ascii=False, indent=2)}

【RAG参考片段】
{self._format_references_for_prompt(references or [])}

【导语样例】
{intro_text}

【上一轮不合格结果】
{json.dumps(invalid_result, ensure_ascii=False)[:2600]}
""".strip()

    def _normalize_framework_text(self, result: dict[str, Any], chapter_count: int) -> str:
        chapters = self._chapters_from_outline(result.get("chapter_outline"))
        if not chapters:
            chapters = self._chapters_from_framework_text(str(result.get("framework_text") or ""))
        if chapters:
            return self._standard_framework_text(chapters[:chapter_count])
        return str(result.get("framework_text") or "").strip()

    def _framework_quality_issues(self, result: dict[str, Any], chapter_count: int) -> list[str]:
        chapters = self._chapters_from_outline(result.get("chapter_outline"))
        if not chapters:
            chapters = self._chapters_from_framework_text(str(result.get("framework_text") or ""))
        issues: list[str] = []
        if len(chapters) < chapter_count:
            issues.append(f"章节数不足：需要 {chapter_count} 章，当前只有 {len(chapters)} 章")

        early_climax_limit = 7 if chapter_count >= 10 else 4
        climax_terms = ("人口普查", "童养夫", "被拐卖")
        for index, item in enumerate(chapters, start=1):
            chapter_no = self._chapter_no(item.get("chapter"), index)
            plot = self._string(item.get("plot"))
            if chapter_no < early_climax_limit and any(term in plot for term in climax_terms):
                issues.append(f"爆点过早：第{chapter_no}章已经交出人口普查/童养夫/被拐卖核心爆点")

        vague_terms = (
            "一些",
            "微妙变化",
            "有所回应",
            "面临一些压力",
            "进一步升温",
            "有了新的方向",
            "面对未来",
            "逐渐改变",
            "稳定发展",
            "更加珍惜",
            "更加理解",
            "更加包容",
            "用行动证明",
            "感情发展",
        )
        for index, item in enumerate(chapters, start=1):
            chapter_no = self._chapter_no(item.get("chapter"), index)
            plot = self._string(item.get("plot"))
            if any(term in plot for term in vague_terms):
                issues.append(f"剧情抽象：第{chapter_no}章缺少具体场景、动作后果或新信息")

        late_chapters = [item for item in chapters if self._chapter_no(item.get("chapter"), 0) > chapter_count // 2]
        conflict_terms = ("民警", "询问", "证据", "记录", "要求", "拒绝", "分开", "调查", "风险", "道歉", "选择", "代价", "核实")
        low_conflict_late = [
            self._chapter_no(item.get("chapter"), 0)
            for item in late_chapters
            if not any(term in self._string(item.get("plot")) for term in conflict_terms)
        ]
        if len(low_conflict_late) >= max(2, len(late_chapters) // 2):
            issues.append(f"后半段空转：第{low_conflict_late}章缺少现实后果、证据、询问、选择或代价")
        return issues[:8]

    def _chapters_from_outline(self, value: Any) -> list[dict[str, Any]]:
        if not isinstance(value, list):
            return []
        chapters: list[dict[str, Any]] = []
        for index, item in enumerate(value, start=1):
            if not isinstance(item, dict):
                continue
            plot = self._string(item.get("plot") or item.get("剧情") or item.get("goal") or item.get("summary"))
            if not plot:
                continue
            chapters.append(
                {
                    "chapter": self._chapter_no(item.get("chapter") or item.get("chapter_no"), index),
                    "plot": plot,
                    "article_emotion": self._string(
                        item.get("article_emotion") or item.get("emotion") or item.get("文章情绪")
                    ),
                    "reader_emotion": self._string(
                        item.get("reader_emotion") or item.get("reader_effect") or item.get("读者情绪")
                    ),
                    "pace": self._string(item.get("pace") or item.get("chapter_pacing") or item.get("本章节奏")),
                }
            )
        return chapters

    def _chapters_from_framework_text(self, text: str) -> list[dict[str, Any]]:
        source = str(text or "").strip()
        if not source:
            return []
        header_re = re.compile(r"(?m)^\s*第\s*([0-9一二三四五六七八九十两]+)\s*章\s*[:：]\s*")
        matches = list(header_re.finditer(source))
        chapters: list[dict[str, Any]] = []
        for index, match in enumerate(matches, start=1):
            next_start = matches[index].start() if index < len(matches) else len(source)
            body = source[match.end() : next_start].strip()
            if not body:
                continue
            plot = self._extract_framework_field(body, "剧情")
            article_emotion = self._extract_framework_field(body, "文章情绪")
            reader_emotion = self._extract_framework_field(body, "读者情绪")
            pace = self._extract_framework_field(body, "本章节奏")
            if not plot:
                plot = self._collapse_text(body)
            chapters.append(
                {
                    "chapter": self._chapter_no(match.group(1), index),
                    "plot": plot,
                    "article_emotion": article_emotion,
                    "reader_emotion": reader_emotion,
                    "pace": pace,
                }
            )
        return chapters

    @staticmethod
    def _extract_framework_field(block: str, label: str) -> str:
        labels = "|".join(re.escape(name) for name in FRAMEWORK_FIELD_LABELS)
        match = re.search(rf"{re.escape(label)}\s*[:：]\s*([\s\S]*?)(?=\n\s*(?:{labels})\s*[:：]|\Z)", block)
        if not match:
            return ""
        return ReverseIntroService._collapse_text(match.group(1))

    @staticmethod
    def _standard_framework_text(chapters: list[dict[str, Any]]) -> str:
        blocks = []
        for index, item in enumerate(chapters, start=1):
            chapter_no = ReverseIntroService._chapter_no(item.get("chapter"), index)
            plot = ReverseIntroService._string(item.get("plot"))
            article_emotion = ReverseIntroService._string(item.get("article_emotion")) or "冲突推进、情绪递进。"
            reader_emotion = (
                ReverseIntroService._string(item.get("reader_emotion"))
                or "关注人物关系变化，期待导语爆点兑现。"
            )
            pace = ReverseIntroService._string(item.get("pace")) or "按导语契约推进，每章保留明确冲突和章尾钩子。"
            blocks.append(
                "\n".join(
                    [
                        f"第{chapter_no}章：",
                        f"剧情：{plot}",
                        f"文章情绪：{article_emotion}",
                        f"读者情绪：{reader_emotion}",
                        f"本章节奏：{pace}",
                    ]
                )
            )
        return "\n\n".join(blocks).strip()

    @staticmethod
    def _chapter_no(value: Any, fallback: int) -> int:
        raw = str(value or "").strip()
        if raw.isdigit():
            return max(1, int(raw))
        if not raw:
            return fallback
        raw = raw.replace("第", "").replace("章", "").strip()
        if raw.isdigit():
            return max(1, int(raw))
        if raw == "十":
            return 10
        if raw.startswith("十") and len(raw) == 2:
            return 10 + CHINESE_NUMERALS.get(raw[1], 0)
        if raw.endswith("十") and len(raw) == 2:
            return CHINESE_NUMERALS.get(raw[0], fallback) * 10
        if "十" in raw and len(raw) == 3:
            return CHINESE_NUMERALS.get(raw[0], 0) * 10 + CHINESE_NUMERALS.get(raw[2], 0)
        return CHINESE_NUMERALS.get(raw, fallback)

    @staticmethod
    def _string(value: Any) -> str:
        if value in (None, ""):
            return ""
        if isinstance(value, str):
            return ReverseIntroService._collapse_text(value)
        return ReverseIntroService._collapse_text(json.dumps(value, ensure_ascii=False))

    @staticmethod
    def _collapse_text(value: Any) -> str:
        return re.sub(r"\s+", " ", str(value or "").strip())

    def _retrieve_references(self, *, intro_text: str, contract: dict[str, Any], limit: int = 6) -> list[dict[str, Any]]:
        if not self._reference_retriever:
            return []
        try:
            refs = self._reference_retriever(intro_text=intro_text, contract=contract, limit=limit)
        except Exception as exc:
            print(f"[Warn] 导语定制 RAG 召回失败: {exc}", flush=True)
            return []
        out: list[dict[str, Any]] = []
        for idx, item in enumerate(refs or [], start=1):
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or item.get("document") or item.get("preview") or "").strip()
            if not text:
                continue
            out.append(
                {
                    "id": str(item.get("id") or f"rag_{idx}"),
                    "title": str(item.get("title") or item.get("source") or "参考片段").strip() or "参考片段",
                    "route": str(item.get("route") or item.get("snippet_route") or item.get("stage_label") or "").strip(),
                    "reason": str(item.get("reason") or "").strip(),
                    "text": text[:500],
                }
            )
            if len(out) >= limit:
                break
        return out

    @staticmethod
    def _format_references_for_prompt(references: list[dict[str, Any]]) -> str:
        if not references:
            return "暂无可用 RAG 参考片段。生成时必须在 validation_checklist 中标注：本次未召回参考片段。"
        blocks = []
        for item in references:
            blocks.append(
                "\n".join(
                    [
                        f"- id: {item.get('id')}",
                        f"  标题: {item.get('title')}",
                        f"  类型: {item.get('route') or '未标注'}",
                        f"  借鉴理由: {item.get('reason') or '用于人物一致性和场景过渡参考'}",
                        f"  片段: {item.get('text')}",
                    ]
                )
            )
        return "\n".join(blocks)

    @staticmethod
    def _list(value: Any) -> list[Any]:
        if isinstance(value, list):
            return value
        if value in (None, ""):
            return []
        return [value]

    @staticmethod
    def _json_from_model(text: str) -> dict[str, Any]:
        raw = str(text or "").strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?", "", raw).strip()
            raw = re.sub(r"```$", "", raw).strip()
        start = raw.find("{")
        end = raw.rfind("}")
        if start >= 0 and end > start:
            raw = raw[start : end + 1]
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            repaired = raw.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'").replace("\u2019", "'")
            return json.loads(repaired)
