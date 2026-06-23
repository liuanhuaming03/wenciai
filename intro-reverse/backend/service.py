from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any, Callable

from retrieval import retrieve_outline_examples


ChatCallable = Callable[..., str]
HOOK_TAGS_PATH = Path(__file__).resolve().parents[2] / "backend" / "services" / "splitter" / "hook_tags.json"
FEW_SHOT_DIR = Path(__file__).resolve().parents[1] / "few-shot"
ALLOWED_GENRES = (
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
)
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
DISALLOWED_CORE_TAGS = {"单元剧", "单元", "小故事", "独立篇章"}
REQUIRED_MARKERS = (
    "【一、世界观】",
    "【男/女频】",
    "【题材】",
    "【二、核心梗】",
    "核心冲突",
    "核心冲突场景",
    "【三、故事背景】",
    "【四、故事梗概】",
    "开场冲突",
    "主角画像",
    "主线事件",
    "结局",
    "【五、一句话卖点】",
    "【六、人物关系】",
    "关系总述",
    "核心人物",
    "核心关系",
    "【七、人物小传】",
    "【八、小说大纲】",
    "第一阶段（起）：",
    "第二阶段（承）：",
    "第三阶段（转）：",
    "第四阶段（合）：",
)


class ReverseIntroService:
    """Generate a Step-1-compatible split framework from an intro."""

    def __init__(self, chat: ChatCallable):
        self._chat = chat

    def generate_plan(
        self,
        *,
        intro_text: str,
        chapter_count: int,
        model: str = "volcengine",
    ) -> dict[str, Any]:
        intro = str(intro_text or "").strip()
        count = 10
        suggested_tags = self._suggest_hook_tags(intro, top_k=6)
        selected_examples = self._select_few_shots(intro, suggested_tags, top_k=3)
        raw = self._chat(
            model=model,
            system_prompt=(
                "你是一个严格遵守格式的短篇小说拆解助手。"
                "你的输入不是正文，而是一段导语。"
                "你必须把导语扩写成与第一步 AI拆解输出格式完全一致的拆解结果。"
                "章节剧情的写法必须贴近第一步 few-shot 的压缩型梗概风格："
                "只写主干推进，不写解释性补叙，不写多余铺垫，不把单章写成小作文。"
                "必须只输出合法 JSON，不要输出 markdown，不要解释过程。"
                "任何字段都禁止输出“无”“无信息”“未提及”“不明”等空洞占位词。"
            ),
            user_prompt=self._build_single_pass_prompt(intro, suggested_tags, selected_examples),
            temperature=0.25,
            max_tokens=8192,
        )
        result = self._json_from_model(raw)
        framework_text = self._normalize_framework_text(result.get("framework_text"), suggested_tags)
        if not framework_text:
            raise json.JSONDecodeError("缺少 framework_text", str(raw or ""), 0)
        self._validate_framework_text(framework_text)
        return {
            "mode": "reverse_intro",
            "chapter_count": count,
            "framework_text": framework_text,
        }

    def _build_single_pass_prompt(
        self,
        intro_text: str,
        suggested_tags: list[str],
        selected_examples: list[dict[str, str]],
    ) -> str:
        tag_hint = "、".join(suggested_tags) if suggested_tags else "无明显候选标签"
        few_shot_block = self._build_few_shot_block(selected_examples)
        return f"""
请按第一步“AI拆解”的格式，直接把【待拆解导语】扩写成完整拆解结果。

特别说明：
1. 输入是导语，不是正文；你需要基于导语做保守扩写与结构化拆解。
2. 最终输出的字段名、模块顺序、章节结构，必须与第一步 AI拆解保持一致。
3. 你可以参考候选 hook tags 辅助判断【题材】与【核心梗】，但不能脱离导语乱贴标签。
4. 必须一次性完成，不要输出中间分析稿。
5. 当前任务最重要的是“格式一模一样”，格式优先级高于文采。
6. 【八、小说大纲】里的“剧情”要尽量贴近第一步 few-shot 的压缩度与信息密度，宁可写得更利落，也不要写成解释性很强的小段落。

### 【一、世界观】
该模块必须严格写成以下 4 行，不允许改成大段解释性文字：
【一、世界观】
现实世界/古代世界/未来世界/仙侠世界/民国时期 等世界观短语
【男/女频】：女频 或 男频
【题材】：只能是给定 16 个题材之一

世界观短语填写单一名词或短语，例如：
- 现实世界
- 80年代
- 古代世界
- 仙侠世界
- 民国时期
【男/女频】：必须结合导语整体判断，只能二选一输出「男频」或「女频」，不得写解释
【题材】：必须从以下 16 个题材中强制单选 1 个，不得自造题材，不得多选
· {", ".join(ALLOWED_GENRES)}

### 【二、核心梗】
该模块必须按第一步真实格式输出，不允许写成长段口号式文案后再补字段：
【二、核心梗】
3-4 个标签短语，用顿号分隔
核心冲突：……
核心冲突场景：……

首行标签：提炼 3-4 个情节模式/情绪体验的爆款赛道关键词
· 必须是网文赛道具象叙事套路，而非背景设定或抽象主题
· 首行必须是标签短语，不得写成完整宣传句，不得带问号、引号、第一人称口号
核心冲突：按「核心人物 + 核心矛盾行为 + 核心结果/核心诉求」一句话具象表述
核心冲突场景：只概括核心冲突发生的主要场景，优先输出地点/场域类名词短语，不展开事件过程，不写人物动作和结果，控制在10-20字内

### 【三、故事背景】
该模块只写一小段正文，不要拆成散文评论。
按「具体时空/场景 + 场景核心特质」具象描述。

### 【四、故事梗概】
该模块必须保留这 5 行结构，字段名前不要再加【】：
【四、故事梗概】
开场冲突：……
主角画像：……
主线事件：……
结局：……

开场冲突：核心人物 + 具体行为 + 矛盾爆发过程
主角画像：身份 + 核心特质 + 命运走向
主线事件：用「->」串联 4-6 个核心关键事件
结局：核心人物归宿 + 故事整体走向

### 【五、一句话卖点】
该模块只保留标题和一行正文，不要另起解释段。
本质上是对【故事梗概】的高浓度总结，必须能一眼看出这篇文讲了什么。
必须包含：核心人物/处境 + 核心冲突 + 结局结果 + 读者情绪递进爽点。
按「具象场景 + 核心冲突 + 结局结果 + 情绪递进爽点」表述，50字内。

### 【六、人物关系】
该模块必须保留以下显式小标题，且与第一步一致不要加额外【】：
【六、人物关系】
关系总述：……
核心人物
……
核心关系
……

关系总述：用 1-2 句话概括整个人物关系链的核心对立与协作结构
核心人物
- 每行一个人物，格式固定为：人物名｜人物定位｜所属阵营｜3-4个性格/功能标签
- 最多保留 3-6 个关键人物
- 不得写成“苏晚（女主）与林澈（男主）……”这种整段说明
核心关系
- 每行一组关系，格式固定为：人物A × 人物B：关系类型；一句话关系描述
- 不得把“潜在关系”单独写成散文补充

### 【七、人物小传】
该模块必须贴近 few-shot 的人物卡格式，不得写成一大段人物简介汇总，也不要写“苏晚：28岁，都市独立女性……”这种一行长段。
每个角色按以下固定模板逐个展开，至少写 3 个角色：
（角色名）
定位：……
标签：……
形象：……
性格：……
关键经历：……
最终结局：……

补充要求：
- 角色名单独成行
- 每个字段单独一行
- 可额外补充“优点：”“缺点：”“情感变化：”，但上面 6 个字段必须齐全

### 【八、小说大纲】
该模块必须和 few-shot 一样：
- 先写阶段标题
- 再写章节号
- 每章使用 4 行字段：
  - 剧情：
  - 文章情绪：
  - 读者情绪：
  - 本章节奏：

按四阶段输出，且总章数必须固定为 10 章，结构不可更改：
- 第一阶段（起）：1-3章
- 第二阶段（承）：4-6章
- 第三阶段（转）：7-8章
- 第四阶段（合）：9-10章

每一章都必须包含：
- 剧情：用一段完整、细致的中文摘要，约100-200字，按时间顺序讲清楚本章发生了什么，不要使用“->”。写法尽量贴近第一步真实拆解结果：只概括本章主干推进，不展开过多解释，不补太多支线细节，不把单章写成小作文。
- 文章情绪：如压抑、爽感、悬疑、温馨等
- 读者情绪：如心疼、解气、期待、愤怒等
- 本章节奏：如极快、紧凑、跌宕、平缓等

固定结构要求：
1. 必须完整输出八大模块。
2. 必须完整输出第1章到第10章，不得省略、跳章、合并章节。
3. 导语不是正文，因此允许你做保守推断与必要补全，但不得引入与导语气质明显冲突的设定。
4. 故事推进按 10 章整理：前30%铺起势，中间30%做承接与冲突升级，之后20%做反转，最后20%做收束与结局；40%位置必须归在【承】。
5. 最大爆点不得早于第7章。
6. 每章“剧情”不能写成一句笼统概括或几个短词拼接。
7. 不要引用任何外部参考片段、RAG、样例库或额外资料。
8. 严禁出现你刚才那种“先写大段分析性世界观/读者偏好/风格总结，再补字段”的写法；那种格式视为不合格。
9. 如果拿不准内容，也必须优先守住字段名、换行方式、章节结构。
10. 单章剧情只写最关键的主线推进，能合并的过程合并，能省略的过渡省略，不要把同一章展开成细枝末节很多的长段梗概。
11. 如果导语信息不足，允许保守留白，但不要主动补出太多支线、配角小动作或重复解释；整体风格优先向第一步真实拆解结果靠拢。
12. 单章“剧情”超过200字时，优先删除解释句、铺垫句、重复因果句和不改变局势的小动作，只保留主干事件链。

可参考的候选 hook tags：
{tag_hint}

参考样例（只学习字段结构、章节展开方式、情绪与节奏写法；严禁照抄样例内容、人物、设定、桥段）：
{few_shot_block}

输出 JSON 模板：
{{
  "framework_text": "【一、世界观】\\n现实世界\\n【男/女频】：女频\\n【题材】：悬疑推理\\n\\n【二、核心梗】\\n微悬疑、信息差、人设反转\\n核心冲突：...\\n核心冲突场景：...\\n\\n【八、小说大纲】\\n第一阶段（起）：...\\n\\n第1章：\\n- 剧情：...\\n- 文章情绪：...\\n- 读者情绪：...\\n- 本章节奏：..."
}}

【待拆解导语】
{intro_text}
""".strip()

    @staticmethod
    def _normalize_text(text: str) -> str:
        normalized = str(text or "").lower()
        normalized = re.sub(r"\s+", "", normalized)
        normalized = re.sub(r"[^\w\u4e00-\u9fff]+", "", normalized)
        return normalized.strip()

    def _build_tag_lookup(self) -> dict[str, dict[str, Any]]:
        lookup: dict[str, dict[str, Any]] = {}
        for item in self._load_hook_tags():
            tag_name = str(item.get("tag", "")).strip()
            if not tag_name:
                continue
            candidates = [tag_name, *[str(alias).strip() for alias in item.get("aliases", []) or [] if str(alias).strip()]]
            for candidate in candidates:
                normalized_candidate = self._normalize_text(candidate)
                if normalized_candidate and normalized_candidate not in lookup:
                    lookup[normalized_candidate] = item
        return lookup

    def _load_hook_tags(self) -> list[dict[str, Any]]:
        if not HOOK_TAGS_PATH.exists():
            return []
        try:
            data = json.loads(HOOK_TAGS_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        raw_tags = data.get("tags", []) if isinstance(data, dict) else data
        return [item for item in raw_tags if isinstance(item, dict)]

    def _load_few_shots(self) -> list[dict[str, str]]:
        if not FEW_SHOT_DIR.exists():
            return []
        examples: list[dict[str, str]] = []
        for path in sorted(FEW_SHOT_DIR.glob("*.txt")):
            try:
                text = path.read_text(encoding="utf-8").strip()
            except OSError:
                continue
            if not text:
                continue
            examples.append({"name": path.name, "text": text})
        return examples

    def _select_few_shots(self, intro_text: str, suggested_tags: list[str], top_k: int = 3) -> list[dict[str, str]]:
        try:
            retrieved = retrieve_outline_examples(intro_text, top_k=top_k)
        except Exception:
            retrieved = []
        if retrieved:
            return [
                {
                    "name": f"retrieved-{item.get('sample_id') or index}",
                    "text": str(item.get("outline_text") or "").strip(),
                }
                for index, item in enumerate(retrieved, start=1)
                if str(item.get("outline_text") or "").strip()
            ][:top_k]

        normalized_intro = self._normalize_text(intro_text)
        if not normalized_intro:
            return self._load_few_shots()[:top_k]

        scored: list[tuple[float, dict[str, str]]] = []
        for example in self._load_few_shots():
            text = example["text"]
            normalized_text = self._normalize_text(text)
            score = 0.0
            for tag in suggested_tags:
                normalized_tag = self._normalize_text(tag)
                if normalized_tag and normalized_tag in normalized_text:
                    score += 2.0
            intro_tokens = [
                token.strip()
                for token in re.split(r"[，。！？；：、“”‘’（）()、,.!?\s/]+", intro_text)
                if len(token.strip()) >= 2
            ]
            for token in intro_tokens[:16]:
                normalized_token = self._normalize_text(token)
                if normalized_token and normalized_token in normalized_text:
                    score += 0.25
            if "【八、小说大纲】" in text:
                score += 1.0
            scored.append((score, example))

        scored.sort(key=lambda item: (-item[0], item[1]["name"]))
        selected = [example for _, example in scored[:top_k]]
        return selected or self._load_few_shots()[:top_k]

    @staticmethod
    def _build_few_shot_block(selected_examples: list[dict[str, str]]) -> str:
        if not selected_examples:
            return "暂无参考样例。"
        blocks: list[str] = []
        for index, example in enumerate(selected_examples, start=1):
            blocks.append(f"【参考样例{index}｜{example['name']}】")
            blocks.append(example["text"])
        return "\n\n".join(blocks)

    def _suggest_hook_tags(self, intro_text: str, top_k: int = 6) -> list[str]:
        normalized_intro = self._normalize_text(intro_text)
        if not normalized_intro:
            return []

        scored: list[tuple[float, str]] = []
        for item in self._load_hook_tags():
            tag_name = str(item.get("tag", "")).strip()
            if not tag_name:
                continue
            aliases = [str(alias).strip() for alias in item.get("aliases", []) or [] if str(alias).strip()]
            description = str(item.get("description", "")).strip()
            score = 0.0
            for candidate in [tag_name, *aliases]:
                normalized_candidate = self._normalize_text(candidate)
                if normalized_candidate and normalized_candidate in normalized_intro:
                    score += 3.0 if candidate == tag_name else 2.0
            if description:
                for token in re.split(r"[，、；。,.!！?？\s/]+", description):
                    normalized_token = self._normalize_text(token)
                    if len(normalized_token) >= 2 and normalized_token in normalized_intro:
                        score += 0.25
            if score > 0:
                scored.append((score, tag_name))

        scored.sort(key=lambda item: (-item[0], item[1]))
        selected: list[str] = []
        for _, tag_name in scored:
            if tag_name in selected:
                continue
            selected.append(tag_name)
            if len(selected) >= top_k:
                break
        return selected

    def _normalize_framework_text(self, value: Any, suggested_tags: list[str]) -> str:
        text = str(value or "").strip()
        if not text:
            return ""
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        return self._apply_ai_first_core_tag_calibration(text, suggested_tags)

    def _apply_ai_first_core_tag_calibration(self, text: str, suggested_tags: list[str]) -> str:
        if not text:
            return text

        ai_raw_tags = self._extract_core_tag_line_tags(text)
        final_tags = self._choose_final_core_tags(ai_raw_tags, suggested_tags)
        if not final_tags:
            return text

        ai_names = [tag for tag in ai_raw_tags if tag]
        if ai_names == final_tags:
            return text

        joined_tags = "、".join(final_tags).strip()
        updated_text, replaced = re.subn(
            r"(【二、核心梗】\s*\n)(?:\s*\n)?([^\n]*)",
            rf"\1{joined_tags}",
            text,
            count=1,
        )
        return updated_text if replaced else text

    def _extract_core_tag_line_tags(self, text: str) -> list[str]:
        match = re.search(r"【二、核心梗】\n([^\n]*)", text)
        if not match:
            return []
        raw_value = match.group(1).strip()
        if not raw_value:
            return []
        return [part.strip() for part in re.split(r"[、,，/；;|]+", raw_value) if part.strip()]

    def _canonicalize_ai_core_tags(self, ai_core_tags: list[str]) -> list[str]:
        if not ai_core_tags:
            return []

        tag_lookup = self._build_tag_lookup()
        normalized_seen: set[str] = set()
        final_tags: list[str] = []

        for raw_tag in ai_core_tags:
            raw_name = str(raw_tag).strip()
            if not raw_name:
                continue
            normalized_raw = self._normalize_text(raw_name)
            if not normalized_raw:
                continue

            matched = tag_lookup.get(normalized_raw)
            if matched is None:
                mapped_name = AI_TAG_PHRASE_MAP.get(raw_name)
                if mapped_name:
                    matched = tag_lookup.get(self._normalize_text(mapped_name))

            candidate_name = str(matched.get("tag", "")).strip() if matched else raw_name
            normalized_name = self._normalize_text(candidate_name)
            if not normalized_name or normalized_name in normalized_seen:
                continue
            if self._is_disallowed_core_tag(candidate_name):
                continue

            final_tags.append(candidate_name)
            normalized_seen.add(normalized_name)

        return final_tags

    def _choose_final_core_tags(self, ai_core_tags: list[str], suggested_tags: list[str], top_k: int = 4) -> list[str]:
        ai_tags = self._canonicalize_ai_core_tags(ai_core_tags)
        if ai_tags:
            return ai_tags[:top_k]

        fallback: list[str] = []
        seen: set[str] = set()
        for tag_name in suggested_tags:
            normalized_name = self._normalize_text(tag_name)
            if not normalized_name or normalized_name in seen:
                continue
            if self._is_disallowed_core_tag(tag_name):
                continue
            fallback.append(str(tag_name).strip())
            seen.add(normalized_name)
            if len(fallback) >= top_k:
                break
        return fallback

    def _is_disallowed_core_tag(self, tag_name: str) -> bool:
        name = str(tag_name).strip()
        normalized_name = self._normalize_text(name)
        if not normalized_name:
            return True
        if normalized_name in {self._normalize_text(item) for item in BACKGROUND_ONLY_TAGS | DISALLOWED_CORE_TAGS}:
            return True
        return False

    def _validate_framework_text(self, text: str) -> None:
        missing = [marker for marker in REQUIRED_MARKERS if marker not in text]
        if missing:
            raise json.JSONDecodeError(f"拆解格式缺少关键标记: {'、'.join(missing[:6])}", text, 0)

        worldview_match = re.search(
            r"【一、世界观】\n([^\n]+)\n【男/女频】[:：]\s*(男频|女频)\n【题材】[:：]\s*([^\n]+)",
            text,
        )
        if not worldview_match:
            raise json.JSONDecodeError("【一、世界观】格式必须是 世界观 + 【男/女频】 + 【题材】 四行", text, 0)

        required_line_patterns = [
            r"(?m)^核心冲突[:：]\s*(.+)\s*$",
            r"(?m)^核心冲突场景[:：]\s*(.+)\s*$",
            r"(?m)^开场冲突[:：]\s*(.+)\s*$",
            r"(?m)^主角画像[:：]\s*(.+)\s*$",
            r"(?m)^主线事件[:：]\s*(.+)\s*$",
            r"(?m)^结局[:：]\s*(.+)\s*$",
            r"(?m)^关系总述[:：]\s*(.+)\s*$",
            r"(?m)^核心人物(?:[:：]\s*)?$",
            r"(?m)^核心关系(?:[:：]\s*)?$",
        ]
        for pattern in required_line_patterns:
            if not re.search(pattern, text):
                raise json.JSONDecodeError(f"拆解格式不符合要求: {pattern}", text, 0)

        core_wit_match = re.search(r"【二、核心梗】\n([^\n]+)\n核心冲突[:：]", text)
        if not core_wit_match:
            raise json.JSONDecodeError("【二、核心梗】首行必须直接输出标签短语", text, 0)
        core_tag_line = core_wit_match.group(1).strip()
        if any(token in core_tag_line for token in ["？", "?", "“", "”", "\"", "我", "你", "他", "她"]):
            raise json.JSONDecodeError("【二、核心梗】首行必须是标签短语，不能写成宣传句或人物口吻", text, 0)
        if len(core_tag_line) > 40:
            raise json.JSONDecodeError("【二、核心梗】首行过长，不像 few-shot 标签格式", text, 0)

        relation_section_match = re.search(
            r"【六、人物关系】\n([\s\S]*?)\n【七、人物小传】",
            text,
        )
        if not relation_section_match:
            raise json.JSONDecodeError("缺少【六、人物关系】模块内容", text, 0)
        relation_section = relation_section_match.group(1).strip()
        relation_person_lines = re.findall(r"(?m)^[^\n｜]+｜[^\n｜]+｜[^\n｜]+｜[^\n]+$", relation_section)
        relation_link_lines = re.findall(r"(?m)^[^\n]+ × [^\n]+[:：][^\n]+$", relation_section)
        if len(relation_person_lines) < 3:
            raise json.JSONDecodeError("【六、人物关系】中的核心人物格式必须与 few-shot 一致", text, 0)
        if len(relation_link_lines) < 2:
            raise json.JSONDecodeError("【六、人物关系】中的核心关系格式必须与 few-shot 一致", text, 0)

        bio_section_match = re.search(
            r"【七、人物小传】\n([\s\S]*?)\n【八、小说大纲】",
            text,
        )
        if not bio_section_match:
            raise json.JSONDecodeError("缺少【七、人物小传】模块内容", text, 0)
        bio_section = bio_section_match.group(1).strip()
        if "：" in bio_section.splitlines()[0]:
            raise json.JSONDecodeError("【七、人物小传】首个角色名必须单独成行，不能写成一整段人物简介", text, 0)
        bio_required_labels = ["定位：", "标签：", "形象：", "性格：", "关键经历：", "最终结局："]
        for label in bio_required_labels:
            if bio_section.count(label) < 3:
                raise json.JSONDecodeError(f"【七、人物小传】缺少足够的 `{label}` 字段块", text, 0)

        chapter_numbers = re.findall(r"(?m)^第(\d+)章[:：]?\s*$", text)
        if chapter_numbers != [str(i) for i in range(1, 11)]:
            raise json.JSONDecodeError("拆解大纲不是完整连续的第1章到第10章", text, 0)

        chapter_header_re = re.compile(r"(?m)^第(\d+)章[:：]?\s*$")
        matches = list(chapter_header_re.finditer(text))
        chapter_blocks: dict[int, str] = {}
        for index, match in enumerate(matches):
            chapter_no = int(match.group(1))
            next_start = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            chapter_blocks[chapter_no] = text[match.start():next_start].strip()

        for chapter_no in range(1, 11):
            block = chapter_blocks.get(chapter_no, "")
            field_patterns = [
                r"(?m)^(?:-\s*)?剧情[:：]\s*.+$",
                r"(?m)^(?:-\s*)?文章情绪[:：]\s*.+$",
                r"(?m)^(?:-\s*)?读者情绪[:：]\s*.+$",
                r"(?m)^(?:-\s*)?本章节奏[:：]\s*.+$",
            ]
            if not block:
                raise json.JSONDecodeError(f"缺少第{chapter_no}章内容", text, 0)
            for field_pattern in field_patterns:
                if not re.search(field_pattern, block):
                    raise json.JSONDecodeError(f"第{chapter_no}章格式不符合 few-shot 结构", text, 0)

            plot_match = re.search(r"(?m)^(?:-\s*)?剧情[:：]\s*(.+)$", block)
            if plot_match:
                plot_text = plot_match.group(1).strip()
                if len(plot_text) > 200:
                    raise json.JSONDecodeError(f"第{chapter_no}章剧情超过200字，风格偏离第一步拆解梗概", text, 0)

    @staticmethod
    def _json_from_model(raw: str) -> dict[str, Any]:
        text = str(raw or "").strip()
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            raise json.JSONDecodeError("未找到 JSON 对象", text, 0)
        data = json.loads(match.group(0))
        if not isinstance(data, dict):
            raise json.JSONDecodeError("模型输出不是 JSON 对象", text, 0)
        return data
