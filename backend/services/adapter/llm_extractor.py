import json
import os
import re
from openai import OpenAI
from services.adapter.hook_matcher import HookMatcher

# 火山引擎 ARK 配置（默认）
VOLCENGINE_API_KEY = os.getenv("VOLCENGINE_API_KEY", "")
VOLCENGINE_BASE_URL = os.getenv("VOLCENGINE_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")
VOLCENGINE_MODEL = os.getenv("VOLCENGINE_MODEL", "deepseek-v3-2-251201")


# 内置世界观生成 Prompt 模板
BUILTIN_WORLDVIEW_PROMPT = """你是一个顶级的奇幻/科幻世界观架构师，擅长构建宏大、离奇、充满想象力的世界设定。请根据用户提供的信息，生成一个完整、详细、极具创意的世界观设定文档。

请严格按照以下框架输出（使用 Markdown 格式），每个章节都要内容丰富、细节充实：

# 一、世界设定
## 1. 世界概况
世界名称、整体形态与大小格局、核心概念描述。

## 2. 地理版图
自然地理分区（各大洲/区域/大陆）的描述，包含地形地貌、自然资源分布。

## 3. 重要地标
列举4-6个标志性地标/城市/遗迹，描述其特点与意义。

## 4. 气候与环境
各区域气候类型、环境变化规律、特殊天象/自然灾害。

## 5. 宇宙观/位面设定
世界所处的宇宙/位面结构，是否存在其他维度/平行世界，物理法则的特殊之处。

# 二、历史纪元
## 1. 世界起源
创世神话或世界诞生的方式。

## 2. 历史时期
列举3-5个重要历史纪元（如神话时代→蛮荒时代→黑暗时代→复兴时代→当前时代），每个时期的核心事件和特征。

## 3. 重大历史事件
列举3-5个改变世界格局的关键历史事件/转折点。

## 4. 重要历史人物
列举3-5个传奇人物、英雄或反派及其事迹。

# 三、种族与文明
为每个种族详细描述以下内容：
- 种族名称与起源
- 生理特点（外貌、寿命、体质）
- 文化特点（性格倾向、艺术、风格）
- 社会结构（政体、阶层、组织方式）
- 价值观与信仰
- 擅长领域（魔法/战斗/技术/手工等）
- 与其他种族的关系
（至少设计3个独特种族）

# 四、力量体系
## 1. 力量来源
世界中超自然力量的本质和来源。

## 2. 修炼/升级体系
力量的获取方式、等级划分、进阶条件。

## 3. 力量类型与分支
不同类型的力量（如元素、精神、科技等）及其特点。

## 4. 限制与代价
使用力量的限制条件、副作用、禁忌。

## 5. 神器/特殊物品
列举3-5件传说级物品/武器及其能力。

# 五、社会与政治
## 1. 主要势力/国家
列举3-5个主要势力/国家/组织，描述其特点和目标。

## 2. 政治格局
各势力之间的关系（联盟、对立、中立等）。

## 3. 重要组织
列举2-3个秘密组织/行会/教团及其目的。

## 4. 法律与道德
世界通行的法律框架和道德准则。

# 六、文化与风俗
## 1. 语言文字
世界中使用的语言和文字体系。

## 2. 宗教信仰
主要宗教/信仰体系及其影响。

## 3. 节日庆典
列举2-3个重要节日及其由来和庆祝方式。

## 4. 艺术与娱乐
音乐、绘画、文学、竞技等文化活动。

## 5. 饮食与服饰
特色饮食文化和服饰风格。

# 七、经济与交通
## 1. 货币体系
货币种类和价值体系。

## 2. 经济形态
主要经济活动和贸易方式。

## 3. 交通方式
陆路、水路、空中等交通方式。

## 4. 通讯方式
信息传递的方式和技术。

# 八、生物与怪物
列举5-8种独特的生物/怪物，描述其外貌、习性、能力和分布区域。

# 九、核心冲突与悬念
## 1. 当前主要冲突
世界当前面临的主要矛盾和冲突。

## 2. 潜在危机
即将爆发或隐藏的重大危机。

## 3. 未解之谜
世界中尚未揭开的谜团和悬念。

---

要求：
1. 内容要**丰富、离奇、充满想象力**，避免套路化
2. 各部分之间要有**逻辑关联**，构成一个自洽的世界体系
3. 适当加入**独创概念和术语**，增加世界的独特性
4. 每个章节的描述要**具体详实**，不要空泛笼统
5. 整体风格要**引人入胜**，让人想在这个世界中冒险
6. 输出使用中文，Markdown 格式"""


# 内置人设生成 Prompt 模板
BUILTIN_CHARACTER_GEN_PROMPT = """你是一个顶级的小说角色设定师，擅长构建立体、鲜活、有深度的人物设定。请根据用户提供的题材类型和相关信息，生成多个完整、详细、极具个性的人物设定。

请严格按照以下框架为**每个角色**输出完整设定（使用 Markdown 格式）：

---

# 角色N：[姓名]

## A. 基础信息
- **姓名**：（含字/号，如有）
- **种族**：（人类/精灵/妖族等，视题材而定）
- **年龄**：
- **性别**：
- **职业/身份**：（主业 + 副业/兼职，如有）
- **爱好**：
- **厌恶**：
- **优点**：
- **缺点**：
- **外貌特征**：（详细描写面容、身材、标志性特征、穿着风格等，至少3-4句）

## B. 性格与态度
- **主要性格**：（用2-3个关键词概括，并详细解释）
- **表面性格**：（外人眼中的印象）
- **内在性格**：（真实的内心世界）
- **态度矛盾**：（内心深处的矛盾与挣扎）
- **行为模式**：（在压力/冲突/日常中的典型反应）

## C. 经历故事
- **出生与成长背景**：（家庭环境、童年经历、成长轨迹）
- **重要经历**：（2-3个塑造人物性格的关键事件，每个事件详细描述）
- **世界观关联**：（个人经历如何与世界大事件/大背景产生交集）

## D. 目标与动机
- **价值观**：（人生信条、处世哲学）
- **第一层目标**：（表面目标，众人皆知的追求）
- **第二层目标**：（深层目标，真正驱动行动的动机）
- **第三层目标**：（隐藏目标，连自己可能都未意识到的渴望）

## E. 能力与特质
- **核心能力**：（最擅长的能力/技术/武功/魔法等，详细描述）
- **特殊技能**：（独特的天赋或后天习得的特殊能力）
- **弱点/短板**：（能力上的明显不足）

## F. 人际关系
- **与主角的关系**：（如果不是主角的话）
- **与其他角色的互动模式**：（如何与其他设定角色产生联系）
- **社交风格**：（在群体中的位置和角色）

## G. 成长弧线
- **初始状态**：（故事开始时的状态）
- **关键转折点**：（预设的1-2个可能改变角色的重大转折）
- **潜在成长方向**：（角色可能的发展走向）

## H. 隐藏秘密
- **秘密内容**：（角色不为人知的秘密）
- **秘密的潜在后果**：（如果秘密被揭露会怎样）

## I. 语言风格
- **说话风格**：（口头禅、语气特点、用词习惯、说话方式的具体示例）
- **内心独白风格**：（思考问题时的语言风格）

---

要求：
1. 每个角色都要**独特鲜明**，避免千人一面，性格要有反差和层次
2. 角色之间要有**互动关系和化学反应**，形成有趣的人物群像
3. 背景故事要**具体生动**，有画面感，不要空泛描述
4. 第一个角色默认为**主角**，需要额外丰富和立体
5. 适当加入**有趣的细节和小癖好**，让角色更加真实可爱
6. 角色设定要与**题材类型**高度契合
7. 如果提供了世界观，角色设定要与世界观**紧密融合**
8. 输出使用中文，Markdown 格式"""


class LLMExtractor:
    """使用大模型提取人物关系、生成创作内容，并驱动线性工作流。"""

    def __init__(self, api_key: str = VOLCENGINE_API_KEY, base_url: str = VOLCENGINE_BASE_URL):
        self.client = OpenAI(api_key=api_key, base_url=base_url)
        self.use_responses_api = "volces.com" in base_url  # 火山引擎 ARK 使用 /responses 接口
        # 存储火山引擎 ARK 的模型 ID
        self.volcengine_model = VOLCENGINE_MODEL
        # 初始化核心梗匹配器
        try:
            self.hook_matcher = HookMatcher()
        except Exception as e:
            try:
                print(f"  [HookMatcher] 初始化失败，核心梗匹配功能不可用: {e}", flush=True)
            except OSError:
                pass
            self.hook_matcher = None

    # ==============================
    # 通用工具
    # ==============================
    def _get_effective_model(self, model: str) -> str:
        """获取实际使用的模型 ID，统一走火山引擎 ARK。"""
        if self.use_responses_api:
            return self.volcengine_model
        return model

    def _chat(self, model: str, system_prompt: str, user_prompt: str, temperature: float = 0.7, max_tokens: int = 8192) -> str:
        effective_model = self._get_effective_model(model)
        print(f"  -> [API 调用] 正在发送请求给大模型 ({effective_model})...", flush=True)
        try:
            if self.use_responses_api:
                # 火山引擎 ARK 使用 /responses 接口
                response = self.client.responses.create(
                    model=effective_model,
                    instructions=system_prompt,
                    input=user_prompt,
                    temperature=temperature,
                    max_output_tokens=max_tokens,
                )
                content = response.output_text or ""
            else:
                # 标准 OpenAI /chat/completions 接口
                response = self.client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                content = response.choices[0].message.content or ""
            print("  <- [API 调用] 已收到模型响应", flush=True)
            return content.strip()
        except Exception as e:
            print(f"  <- [API 报错] 模型调用异常: {str(e)}", flush=True)
            raise e

    def _extract_json(self, text: str) -> dict:
        cleaned = text.strip()

        if "```json" in cleaned:
            cleaned = cleaned.split("```json", 1)[1].split("```", 1)[0].strip()
        elif "```" in cleaned:
            cleaned = cleaned.split("```", 1)[1].split("```", 1)[0].strip()

        # 统一常见全角/智能引号，降低 LLM 输出导致的 JSON 解析失败概率
        replacements = {
            "\u201c": '"',
            "\u201d": '"',
            "\u2018": "'",
            "\u2019": "'",
            "\uff08": "(",
            "\uff09": ")",
        }
        for old, new in replacements.items():
            cleaned = cleaned.replace(old, new)

        # 去除不可见控制字符（保留 \n \r \t）
        cleaned = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', cleaned)

        # 如果模型在 JSON 前后加了解释文字，则提取第一个完整 JSON 块
        if cleaned and cleaned[0] not in "{[":
            start_obj = cleaned.find("{")
            start_arr = cleaned.find("[")
            starts = [idx for idx in [start_obj, start_arr] if idx != -1]
            if starts:
                cleaned = cleaned[min(starts):].strip()

        decoder = json.JSONDecoder()

        # ---- 第 1 轮：直接解析 ----
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass

        # ---- 第 2 轮：去除尾部多余逗号（trailing comma）后重试 ----
        try:
            fixed = re.sub(r',\s*([}\]])', r'\1', cleaned)
            return json.loads(fixed)
        except json.JSONDecodeError:
            pass

        # ---- 第 3 轮：用 raw_decode 截取首个完整 JSON 块 ----
        try:
            obj, _ = decoder.raw_decode(cleaned)
            return obj
        except json.JSONDecodeError:
            pass

        # ---- 第 4 轮：尝试修复 JSON 值中的未转义双引号 ----
        try:
            fixed = self._fix_json_quotes(cleaned)
            return json.loads(fixed)
        except (json.JSONDecodeError, Exception):
            pass

        # ---- 第 5 轮：逐行修复后拼接再试 ----
        try:
            fixed = self._fix_json_line_by_line(cleaned)
            return json.loads(fixed)
        except (json.JSONDecodeError, Exception):
            pass

        # ---- 全部失败 ----
        print(f"  [JSON 解析失败] 所有修复尝试均失败", flush=True)
        print(f"  [大模型原始输出内容]:\n{text[:800]}...\n(已截断)", flush=True)
        raise ValueError(f"无法解析 JSON 格式，已尝试多种修复方式")

    def _fix_json_quotes(self, text: str) -> str:
        """
        尝试修复 JSON 字符串值中未转义的双引号。
        策略：找到 "key": "value" 模式，对 value 内部的裸双引号进行转义。
        """
        result = []
        i = 0
        in_string = False
        escape_next = False

        while i < len(text):
            ch = text[i]

            if escape_next:
                result.append(ch)
                escape_next = False
                i += 1
                continue

            if ch == '\\':
                result.append(ch)
                escape_next = True
                i += 1
                continue

            if ch == '"':
                if not in_string:
                    in_string = True
                    result.append(ch)
                else:
                    # 判断这个引号是否是字符串结束符
                    # 向后看：跳过空白后如果是 , : } ] 或字符串结尾，则认为是结束符
                    rest = text[i + 1:].lstrip()
                    if not rest or rest[0] in ',}]:':
                        in_string = False
                        result.append(ch)
                    else:
                        # 值内部的裸双引号，转义它
                        result.append('\\"')
                i += 1
                continue

            result.append(ch)
            i += 1

        return ''.join(result)

    def _llm_fix_json(self, broken_json: str, error_msg: str, model: str = "volcengine") -> dict:
        """
        将解析失败的 JSON 文本发回给 LLM，让它修复格式问题后重新返回合法 JSON。
        最多尝试 1 次。
        """
        # 截断过长的原始文本，避免超出 token 限制
        truncated = broken_json[:6000] if len(broken_json) > 6000 else broken_json

        fix_prompt = f"""下面是一段有格式错误的 JSON 文本，解析时报错：
{error_msg}

请你修复这段 JSON，使其成为合法的 JSON 格式。只修复格式问题（如未转义的引号、多余逗号、缺少逗号等），不要改变内容含义。

⚠️ 注意事项：
1. JSON 字符串值中如果包含双引号，必须用 \\" 转义
2. 不要在最后一个元素后面加逗号
3. 确保所有括号正确配对
4. 只输出修复后的 JSON，不要有任何解释文字

有问题的 JSON：
{truncated}"""

        try:
            print("  -> [LLM 自修复] 正在请求 LLM 修复 JSON...", flush=True)
            fixed_text = self._chat(
                model=model,
                system_prompt="你是一个 JSON 格式修复专家。你只输出合法的 JSON，不输出任何解释。",
                user_prompt=fix_prompt,
                temperature=0.1,
                max_tokens=4096,
            )
            result = self._extract_json(fixed_text)
            print("  <- [LLM 自修复] JSON 修复成功", flush=True)
            return result
        except Exception as e2:
            print(f"  <- [LLM 自修复] 修复仍然失败: {str(e2)}", flush=True)
            raise ValueError(f"LLM 自修复 JSON 也失败: {str(e2)}")

    def _fix_json_line_by_line(self, text: str) -> str:
        """
        逐行检查，尝试修复常见的 JSON 格式问题：
        - 值中包含未转义的引号
        - 缺少逗号
        """
        lines = text.split('\n')
        fixed_lines = []
        for line in lines:
            # 将中文冒号替换为英文冒号（仅在 key 位置）
            line = re.sub(r'("[\w\u4e00-\u9fff]+")\s*：', r'\1:', line)
            fixed_lines.append(line)
        return '\n'.join(fixed_lines)

    def _safe_parse_outline_text(self, text: str) -> dict:
        """
        尝试用正则从半结构化文本中提取 7 大模块。
        如果提取不全，也会保留 raw_text 供后续流程继续使用。
        """
        normalized = text.replace("\r\n", "\n").strip()

        patterns = {
            "worldview": r"(?:1️⃣|1\.|一、)\s*原始小说的世界观[:：]?\s*\n?([\s\S]*?)(?=\n\s*(?:2️⃣|2\.|二、)\s*爆款小说的原始核心梗|$)",
            "core_hooks": r"(?:2️⃣|2\.|二、)\s*爆款小说的原始核心梗[:：]?\s*\n?([\s\S]*?)(?=\n\s*(?:3️⃣|3\.|三、)\s*故事环境|$)",
            "environment": r"(?:3️⃣|3\.|三、)\s*故事环境[:：]?\s*\n?([\s\S]*?)(?=\n\s*(?:4️⃣|4\.|四、)\s*故事梗概|$)",
            "story_summary": r"(?:4️⃣|4\.|四、)\s*故事梗概[:：]?\s*\n?([\s\S]*?)(?=\n\s*(?:5️⃣|5\.|五、)\s*爆款小说的一句话卖点|$)",
            "selling_point": r"(?:5️⃣|5\.|五、)\s*爆款小说的一句话卖点[:：]?\s*\n?([\s\S]*?)(?=\n\s*(?:6️⃣|6\.|六、)\s*人设传记|$)",
            "character_biographies": r"(?:6️⃣|6\.|六、)\s*人设传记[:：]?\s*\n?([\s\S]*?)(?=\n\s*(?:7️⃣|7\.|七、)\s*小说大纲|$)",
            "outline": r"(?:7️⃣|7\.|七、)\s*小说大纲[:：]?\s*\n?([\s\S]*?)$",
        }

        result = {}
        for key, pattern in patterns.items():
            match = re.search(pattern, normalized, flags=re.MULTILINE)
            result[key] = match.group(1).strip() if match else ""

        core_hook_lines = []
        if result.get("core_hooks"):
            for line in result["core_hooks"].splitlines():
                line = line.strip().lstrip("-").lstrip("•").strip()
                if line:
                    core_hook_lines.append(line)

        result["core_hooks_list"] = core_hook_lines
        result["raw_text"] = normalized
        return result

    # ==============================
    # 原有功能：人物关系抽取
    # ==============================
    def extract_characters(self, text: str) -> dict:
        """
        从小说文本中提取人物及其关系
        返回格式:
        {
            "characters": [
                {"id": "1", "name": "人物名", "description": "角色描述", "group": "阵营/分组"}
            ],
            "relationships": [
                {"source": "人物A", "target": "人物B", "relation": "关系类型", "description": "关系描述"}
            ]
        }
        """
        max_length = 15000
        if len(text) > max_length:
            text = text[:max_length] + "\n...(文本已截断)"

        prompt = f"""你是一个专业的文学分析专家。请仔细阅读以下小说文本，提取其中所有的人物角色及他们之间的关系。

请按照以下 JSON 格式严格输出，不要输出任何其他内容：

{{
    "characters": [
        {{
            "id": "1",
            "name": "人物姓名",
            "description": "简短的角色描述（身份、性格特点等）",
            "group": "所属阵营或分组（如：主角团、反派、配角等）"
        }}
    ],
    "relationships": [
        {{
            "source": "人物A的姓名",
            "target": "人物B的姓名",
            "relation": "关系类型（如：夫妻、师徒、朋友、敌对、父子等）",
            "description": "关系的具体描述"
        }}
    ]
}}

要求：
1. 提取所有出现的有名字的人物
2. 分析人物之间的所有关系（包括直接和间接关系）
3. group 字段用于区分不同阵营，相同阵营的人物会用相同颜色显示
4. 确保 source 和 target 中的姓名与 characters 中的 name 完全一致
5. 只输出 JSON，不要有任何其他文字说明

小说文本：
{text}"""

        try:
            result_text = self._chat(
                model="volcengine",
                system_prompt="你是一个专业的文学分析AI助手，擅长从小说文本中提取人物关系。你只输出JSON格式的结果。",
                user_prompt=prompt,
                temperature=0.3,
                max_tokens=4096,
            )
            result = self._extract_json(result_text)

            if "characters" not in result:
                result["characters"] = []
            if "relationships" not in result:
                result["relationships"] = []

            for i, char in enumerate(result["characters"]):
                if "id" not in char:
                    char["id"] = str(i + 1)

            return result

        except json.JSONDecodeError as e:
            return {
                "error": f"JSON 解析失败: {str(e)}",
                "raw_response": result_text if "result_text" in dir() else "",
                "characters": [],
                "relationships": [],
            }
        except Exception as e:
            return {
                "error": f"API 调用失败: {str(e)}",
                "characters": [],
                "relationships": [],
            }

    # ==============================
    # 新工作流能力
    # ==============================
    def parse_bestseller_outline(self, text: str, model: str = "volcengine") -> dict:
        """
        解析爆款小说拆解文本，输出统一结构。
        优先使用正则做兜底，同时调用模型补全与规范化。
        """
        base = self._safe_parse_outline_text(text)

        prompt = f"""你是一个小说策划编辑。请把用户提供的"爆款小说拆解文本"整理成统一 JSON 结构。

要求：
1. 必须尽量保留原文信息，不得随意臆造
2. 如果某些字段原文没有明确写出，可留空字符串
3. `core_hooks_list` 必须是数组
4. `story_summary` 必须拆成以下字段：
   - background
   - opening_conflict
   - protagonist_profile
   - main_events
   - ending
5. `outline_chapters` 必须是数组；如果原文能分出十章则拆成十项，否则尽量按已有章节拆分
6. 只输出 JSON，不要输出任何解释

JSON 格式如下：
{{
  "worldview": "",
  "core_hooks_list": [],
  "environment": "",
  "story_summary": {{
    "background": "",
    "opening_conflict": "",
    "protagonist_profile": "",
    "main_events": "",
    "ending": ""
  }},
  "selling_point": "",
  "character_biographies": "",
  "outline": "",
  "outline_chapters": [],
  "raw_text": ""
}}

用户原始文本：
{text}"""

        try:
            result_text = self._chat(
                model=model,
                system_prompt="你是一个严谨的中文内容结构化助手。你只输出 JSON。",
                user_prompt=prompt,
                temperature=0.2,
                max_tokens=4096,
            )
            parsed = self._extract_json(result_text)

            merged = {
                "worldview": parsed.get("worldview") or base.get("worldview", ""),
                "core_hooks_list": parsed.get("core_hooks_list") or base.get("core_hooks_list", []),
                "environment": parsed.get("environment") or base.get("environment", ""),
                "story_summary": parsed.get("story_summary") or {
                    "background": "",
                    "opening_conflict": "",
                    "protagonist_profile": "",
                    "main_events": "",
                    "ending": "",
                },
                "selling_point": parsed.get("selling_point") or base.get("selling_point", ""),
                "character_biographies": parsed.get("character_biographies") or base.get("character_biographies", ""),
                "outline": parsed.get("outline") or base.get("outline", ""),
                "outline_chapters": parsed.get("outline_chapters") or [],
                "raw_text": text.strip(),
            }
            return merged
        except Exception:
            return {
                "worldview": base.get("worldview", ""),
                "core_hooks_list": base.get("core_hooks_list", []),
                "environment": base.get("environment", ""),
                "story_summary": {
                    "background": "",
                    "opening_conflict": "",
                    "protagonist_profile": "",
                    "main_events": "",
                    "ending": "",
                },
                "selling_point": base.get("selling_point", ""),
                "character_biographies": base.get("character_biographies", ""),
                "outline": base.get("outline", ""),
                "outline_chapters": [],
                "raw_text": text.strip(),
                "fallback": True,
            }

    def analyze_outline_metadata(self, text: str, model: str = "volcengine") -> dict:
        """
        一次请求同时完成：
        1. 爆款小说拆解文本结构化（parsed_outline）
        2. 人物关系抽取（relationship_data）
        3. 大纲元信息分析（outline_analysis）：世界观、频道、题材、核心场景

        返回 { "parsed_outline": {...}, "relationship_data": {...}, "outline_analysis": {...} }
        """
        # 题材库约束
        genre_constraint = """题材库（LLM 只能从以下列表中选择，先判断世界观再选对应题材）：
  - 现代：恋爱婚姻、职场奋斗、悬疑推理、豪门恩怨、女性成长、都市爽文、校园生活、复仇翻案、仙侠玄幻、穿越重生、市井生活、赘婿逆袭、娱乐圈、军旅热血、竞技体育、养生励志
  - 年代：恋爱婚姻、悬疑推理、女性成长、年代故事、豪门恩怨、市井生活、穿越重生、复仇翻案、职场奋斗、校园生活、军旅热血、都市爽文
  - 古代：历史权谋、穿越重生、复仇翻案、恋爱婚姻、悬疑推理、豪门恩怨、市井生活、职场奋斗、军旅热血、赘婿逆袭、女性成长、仙侠玄幻
  - 未来：悬疑推理、末世末日、复仇翻案、仙侠玄幻
  - 玄幻：仙侠玄幻、悬疑推理、穿越重生、职场奋斗、都市爽文、恋爱婚姻、养成游戏、竞技体育"""

        max_length = 18000
        truncated_text = text[:max_length] + "\n...(文本已截断)" if len(text) > max_length else text

        prompt = f"""你是一个专业的爆款小说拆解分析师。请完成以下三件事，合并输出为一个 JSON。

## 任务一：结构化解析
把用户提供的"爆款小说拆解文本"整理为 `parsed_outline` 字段。

## 任务二：人物阵营与关系抽取
从拆解文本中提取人物关系，输出到 `relationship_data` 字段。

## 任务三：大纲元信息分析
分析拆解文本的元信息，输出到 `outline_analysis` 字段。

⚠️ 人物关系抽取的核心规则：
1. 只划分主要阵营，阵营总数 2-4 个，用具体的与故事内容相关的阵营名称
2. 每个阵营列出核心人物（只保留有名字的关键人物）
3. 关系只保留关键关系，最多 8-10 条
4. function_slots 只标注 3-5 个核心功能位
5. 每个人物只需要简短的一句话描述

⚠️ 大纲元信息分析规则：
1. original_worldview 只能是以下五个之一：现代、年代、古代、未来、玄幻
2. original_audience 只能是：男频 或 女频
3. original_genre 必须从题材库中选择（先判断世界观再从对应列表选）
4. original_core_scene 是故事/冲突发生的核心场景，简短描述

{genre_constraint}

请严格输出以下 JSON（只输出 JSON，不要任何解释）：
{{
  "parsed_outline": {{
    "worldview": "",
    "core_hooks_list": [],
    "environment": "",
    "story_summary": {{
      "background": "",
      "opening_conflict": "",
      "protagonist_profile": "",
      "main_events": "",
      "ending": ""
    }},
    "selling_point": "",
    "character_biographies": "",
    "outline": "",
    "outline_chapters": []
  }},
  "relationship_data": {{
    "characters": [
      {{
        "id": "1",
        "name": "人物姓名",
        "description": "一句话描述（身份+立场）",
        "group": "所属阵营名称",
        "role_function": "功能位"
      }}
    ],
    "relationships": [
      {{
        "source": "人物A",
        "target": "人物B",
        "relation": "关系类型",
        "description": "一句话关系描述"
      }}
    ],
    "relationship_summary": "用 2-3 句话总结整个人物关系链的核心对立结构",
    "factions": [
      {{
        "name": "阵营名称",
        "core_interest": "该阵营的核心利益/目标",
        "members": ["人物A", "人物B"]
      }}
    ],
    "function_slots": [
      {{
        "slot": "主角",
        "character_name": "姓名",
        "responsibility": "该人物在剧情中的核心作用"
      }}
    ]
  }},
  "outline_analysis": {{
    "original_worldview": "现代",
    "original_audience": "女频",
    "original_genre": "恋爱婚姻",
    "original_core_scene": "除夕年夜饭现场"
  }}
}}

⚠️ 重要约束：
- parsed_outline 中的 core_hooks_list 必须是字符串数组
- relationship_data 中 source/target 必须与 characters.name 完全一致
- outline_analysis 中的 original_genre 必须是题材库中的标准题材名
- 只输出 JSON

用户提供的爆款小说拆解文本：
{truncated_text}"""

        base = self._safe_parse_outline_text(text)

        try:
            result_text = self._chat(
                model=model,
                system_prompt="你是一个严谨的爆款小说拆解分析师。你只输出 JSON。",
                user_prompt=prompt,
                temperature=0.25,
                max_tokens=6000,
            )

            try:
                result = self._extract_json(result_text)
            except (ValueError, json.JSONDecodeError) as parse_err:
                print(f"  [合并解析] 首次 JSON 解析失败，尝试 LLM 自修复: {str(parse_err)}", flush=True)
                result = self._llm_fix_json(result_text, str(parse_err), model=model)

            # 提取并合并 parsed_outline
            po = result.get("parsed_outline", {})
            parsed_outline = {
                "worldview": po.get("worldview") or base.get("worldview", ""),
                "core_hooks_list": po.get("core_hooks_list") or base.get("core_hooks_list", []),
                "environment": po.get("environment") or base.get("environment", ""),
                "story_summary": po.get("story_summary") or {
                    "background": "", "opening_conflict": "", "protagonist_profile": "",
                    "main_events": "", "ending": "",
                },
                "selling_point": po.get("selling_point") or base.get("selling_point", ""),
                "character_biographies": po.get("character_biographies") or base.get("character_biographies", ""),
                "outline": po.get("outline") or base.get("outline", ""),
                "outline_chapters": po.get("outline_chapters") or [],
                "raw_text": text.strip(),
            }

            # 提取 relationship_data
            rd = result.get("relationship_data", {})
            characters = rd.get("characters", [])
            for i, char in enumerate(characters):
                if "id" not in char:
                    char["id"] = str(i + 1)

            relationship_data = {
                "characters": characters,
                "relationships": rd.get("relationships", []),
                "relationship_summary": rd.get("relationship_summary", ""),
                "factions": rd.get("factions", []),
                "function_slots": rd.get("function_slots", []),
            }

            # 提取 outline_analysis
            oa = result.get("outline_analysis", {})
            outline_analysis = {
                "original_worldview": oa.get("original_worldview", "现代"),
                "original_audience": oa.get("original_audience", "女频"),
                "original_genre": oa.get("original_genre", ""),
                "original_core_scene": oa.get("original_core_scene", ""),
            }

            return {
                "parsed_outline": parsed_outline,
                "relationship_data": relationship_data,
                "outline_analysis": outline_analysis,
            }

        except Exception as e:
            return {
                "parsed_outline": {
                    "worldview": base.get("worldview", ""),
                    "core_hooks_list": base.get("core_hooks_list", []),
                    "environment": base.get("environment", ""),
                    "story_summary": {
                        "background": "", "opening_conflict": "", "protagonist_profile": "",
                        "main_events": "", "ending": "",
                    },
                    "selling_point": base.get("selling_point", ""),
                    "character_biographies": base.get("character_biographies", ""),
                    "outline": base.get("outline", ""),
                    "outline_chapters": [],
                    "raw_text": text.strip(),
                    "fallback": True,
                },
                "relationship_data": {
                    "characters": [],
                    "relationships": [],
                    "relationship_summary": "",
                    "factions": [],
                    "function_slots": [],
                    "error": f"合并解析失败: {str(e)}",
                },
                "outline_analysis": {
                    "original_worldview": "现代",
                    "original_audience": "女频",
                    "original_genre": "",
                    "original_core_scene": "",
                    "error": f"元信息分析失败: {str(e)}",
                },
            }

    @staticmethod
    def _stringify_text(value) -> str:
        if value is None:
            return ""
        if isinstance(value, str):
            return value.strip()
        return json.dumps(value, ensure_ascii=False, indent=2).strip()

    @staticmethod
    def _normalize_chapter_item(item, index: int) -> dict:
        item = item if isinstance(item, dict) else {}
        return {
            "chapter": item.get("chapter") or item.get("chapter_no") or index,
            "section": item.get("section") or "",
            "section_theme": item.get("section_theme") or item.get("stage_theme") or "",
            "plot": item.get("plot") or item.get("剧情") or "",
            "article_emotion": item.get("article_emotion") or item.get("emotion") or item.get("文章情绪") or "",
            "reader_emotion": item.get("reader_emotion") or item.get("reader_effect") or item.get("读者情绪") or "",
            "pace": item.get("pace") or item.get("chapter_pacing") or item.get("pacing") or item.get("本章节奏") or "",
        }

    def _build_standard_outline_text(self, result: dict, *, selected_worldview: str = "", selected_genre: str = "", target_audience: str = "") -> str:
        """Rebuild step-2 output into the same seven-section text schema used by step 1."""
        story = result.get("story_summary") if isinstance(result.get("story_summary"), dict) else {}
        chapter_outline = result.get("chapter_outline") or result.get("outline_chapters") or []
        if not isinstance(chapter_outline, list):
            chapter_outline = []
        normalized = [self._normalize_chapter_item(item, i + 1) for i, item in enumerate(chapter_outline)]

        def pick(*keys, default=""):
            for key in keys:
                value = result.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
                if value and not isinstance(value, (dict, list)):
                    return str(value).strip()
            return default

        worldview = pick("worldview", default=selected_worldview)
        core_hooks = result.get("core_hooks") or result.get("core_hooks_list") or ""
        if isinstance(core_hooks, list):
            core_hooks = "、".join(str(x).strip() for x in core_hooks if str(x).strip())
        core_conflict = pick("core_conflict")
        environment = pick("environment", "story_background")
        selling_point = pick("selling_point")
        character_biographies = self._stringify_text(result.get("character_biographies") or result.get("characters") or "")

        opening_conflict = self._stringify_text(story.get("opening_conflict") or result.get("opening_conflict") or "")
        protagonist_profile = self._stringify_text(story.get("protagonist_profile") or result.get("protagonist_profile") or "")
        main_events = self._stringify_text(story.get("main_events") or result.get("main_events") or "")
        ending = self._stringify_text(story.get("ending") or result.get("ending") or "")

        if not normalized:
            # Keep the model text if it refused structured chapters; this still
            # preserves user data instead of fabricating chapter cards.
            fallback = self._stringify_text(result.get("final_text") or result.get("outline") or "")
            return fallback

        sections = [
            ("起", "第一阶段"),
            ("承", "第二阶段"),
            ("转", "第三阶段"),
            ("合", "第四阶段"),
        ]
        grouped = {key: [] for key, _ in sections}
        for index, chapter in enumerate(normalized, start=1):
            section = chapter["section"] or ("起" if index <= 3 else "承" if index <= 6 else "转" if index <= 8 else "合")
            if section not in grouped:
                section = "起" if index <= 3 else "承" if index <= 6 else "转" if index <= 8 else "合"
            grouped[section].append(chapter)

        chapter_parts = []
        for section_key, section_label in sections:
            items = grouped.get(section_key) or []
            if not items:
                continue
            theme = next((item.get("section_theme") for item in items if item.get("section_theme")), "")
            chapter_parts.append(f"{section_label}（{section_key}）：{theme or '剧情推进'}")
            for item in items:
                chapter_parts.extend([
                    "",
                    f"第{item['chapter']}章：",
                    f"- 剧情：{self._stringify_text(item.get('plot'))}",
                    f"- 文章情绪：{self._stringify_text(item.get('article_emotion'))}",
                    f"- 读者情绪：{self._stringify_text(item.get('reader_emotion'))}",
                    f"- 本章节奏：{self._stringify_text(item.get('pace'))}",
                ])
            chapter_parts.append("")

        return "\n".join([
            "【一、世界观】",
            worldview,
            "",
            "【二、核心梗】",
            f"【核心梗】：{self._stringify_text(core_hooks)}",
            f"【核心冲突】：{core_conflict}",
            "",
            "【三、故事背景】",
            environment,
            "",
            "【四、故事梗概】",
            f"【开场冲突】：{opening_conflict}",
            f"【主角画像】：{protagonist_profile}",
            f"【主线事件】：{main_events}",
            f"【结局】：{ending}",
            "",
            "【五、一句话卖点】",
            selling_point,
            "",
            "【六、人物小传】",
            character_biographies,
            "",
            "【七、小说大纲】",
            "\n".join(chapter_parts).strip(),
        ]).strip()

    def _normalize_new_outline_result(self, result: dict, *, selected_worldview: str = "", selected_genre: str = "", target_audience: str = "") -> dict:
        if not isinstance(result, dict):
            return {"final_text": self._stringify_text(result)}
        result.setdefault("worldview", selected_worldview)
        result.setdefault("genre", selected_genre)
        result.setdefault("audience", target_audience)
        result["final_text"] = self._build_standard_outline_text(
            result,
            selected_worldview=selected_worldview,
            selected_genre=selected_genre,
            target_audience=target_audience,
        )
        return result

    def generate_new_outline(
        self,
        original_outline_text: str,
        parsed_outline: dict,
        relationship_data: dict,
        selected_worldview: str = "",
        selected_genre: str = "",
        target_audience: str = "",
        selected_scene: str = "",
        character_result: dict = None,
        all_kept_original: bool = False,
        model: str = "volcengine",
    ) -> dict:
        """
        基于用户选择的世界观/题材/频道/场景/人物，结合原始大纲生成新大纲。
        如果 all_kept_original == True，直接返回原始大纲文本，不调用 LLM。
        """
        if all_kept_original:
            # 全部保持原样，直接返回原始大纲
            return {
                "final_text": original_outline_text,
                "all_kept_original": True,
                "message": "所有选项均保持原样，直接输出原始大纲",
            }

        character_result = character_result or ""

        audience_constraint = ""
        if target_audience == "男频":
            audience_constraint = """
⚠️【目标读者：男频】强制约束：
- 主角必须为男性，故事以男性视角展开
- 冲突类型偏向：权谋争霸、升级打怪、商战对决、兄弟义气、复仇逆袭
- 整体基调：热血、爽感、逆袭、征服"""
        elif target_audience == "女频":
            audience_constraint = """
⚠️【目标读者：女频】强制约束：
- 主角必须为女性，故事以女性视角展开
- 冲突类型偏向：情感拉扯、宫斗宅斗、职场逆袭、复仇虐恋、甜宠反转
- 整体基调：虐恋、反转、独立成长、情感共鸣"""

        char_info = ""
        if isinstance(character_result, str):
            char_info = f"\n新人物小传：\n{character_result}" if character_result.strip() else ""
        elif isinstance(character_result, dict) and character_result.get("characters"):
            char_info = f"\n新人物信息：\n{json.dumps(character_result, ensure_ascii=False, indent=2)}"

        prompt = f"""你是一个小说策划总编。请基于以下信息生成一份新的小说框架。
{audience_constraint}

## 核心要求
1. 不是凭空原创，必须保留原爆款的冲突逻辑、推进节奏、爽点机制、关系拉扯结构
2. 使用用户选定的世界观：{selected_worldview}
3. 使用用户选定的题材：{selected_genre}
4. 使用用户选定的核心场景：{selected_scene}
5. 章节数固定十章，按起（1-3）承（4-6）转（7-8）合（9-10）
6. 第二部分生成后的梗概格式必须和第一部分拆解结果完全一致，否则会影响第三部分小说生成器读取
7. 只输出 JSON

请严格输出 JSON：
{{
  "worldview": "{selected_worldview}",
  "core_hooks": "2-4字短标签，顿号分隔",
  "core_hooks_list": ["短标签1", "短标签2", "短标签3"],
  "core_conflict": "一句话描述核心冲突",
  "genre": "{selected_genre}",
  "audience": "{target_audience}",
  "environment": "故事背景",
  "story_summary": {{
    "opening_conflict": "开场冲突",
    "protagonist_profile": "主角画像：身份+核心特质+成长弧线",
    "main_events": "事件1 -> 事件2 -> 事件3 -> ...",
    "ending": "结局描述"
  }},
  "selling_point": "第一人称视角的一句话卖点",
  "character_biographies": "完整人物小传文本",
  "chapter_outline": [
    {{
      "chapter": 1,
      "section": "起",
      "section_theme": "阶段主题名",
      "plot": "本章剧情描述",
      "article_emotion": "文章情绪",
      "reader_emotion": "读者情绪",
      "pace": "本章节奏"
    }}
  ],
  "final_text": "必须按下方七段式模板完整输出"
}}

⚠️ final_text 必须严格按照以下模板格式输出：

【一、世界观】
{{新故事的世界观描述}}

【二、核心梗】
【核心梗】：{{2-4字短标签，逗号分隔}}
【核心冲突】：{{一句话描述核心冲突}}

【三、故事背景】
{{故事环境描述}}

【四、故事梗概】
【开场冲突】：{{开场冲突描述}}
【主角画像】：{{身份+核心特质+成长弧线}}
【主线事件】：{{事件1 -> 事件2 -> 事件3 -> ...}}
【结局】：{{结局描述}}

【五、一句话卖点】
{{第一人称视角的卖点描述}}

【六、人物小传】
{{完整人物小传}}

【七、小说大纲】
第一阶段（起）：{{阶段主题名}}

第1章：
- 剧情：{{剧情描述}}
- 文章情绪：{{文章情绪}}
- 读者情绪：{{读者情绪}}
- 本章节奏：{{节奏描述}}

第2章：
- 剧情：{{剧情描述}}
- 文章情绪：{{文章情绪}}
- 读者情绪：{{读者情绪}}
- 本章节奏：{{节奏描述}}

第3章：
- 剧情：{{剧情描述}}
- 文章情绪：{{文章情绪}}
- 读者情绪：{{读者情绪}}
- 本章节奏：{{节奏描述}}

第二阶段（承）：{{阶段主题名}}

第4章：
- 剧情：{{剧情描述}}
- 文章情绪：{{文章情绪}}
- 读者情绪：{{读者情绪}}
- 本章节奏：{{节奏描述}}

（依次到第10章）

⚠️ 格式硬性规则：
1. 一级标题只能使用【一、世界观】到【七、小说大纲】，不得改成 Markdown 标题、JSON 说明或自由摘要。
2. 每章必须保留四个字段：- 剧情： / - 文章情绪： / - 读者情绪： / - 本章节奏：。
3. 不允许新增【导语】、【章节计划】、【分集大纲】、【商业卖点分析】等额外一级模块。
4. 人物姓名、性别、身份以本次改编后的人物小传和目标读者为准，不得被原始拆解文本带回旧设定。

原始拆解文本：
{original_outline_text[:6000]}

原始解析结构：
{json.dumps(parsed_outline, ensure_ascii=False, indent=2)}

人物关系结构：
{json.dumps(relationship_data, ensure_ascii=False, indent=2)}
{char_info}
"""

        try:
            result_text = self._chat(
                model=model,
                system_prompt="你是一个严谨的中文小说框架生成助手。你只输出 JSON。",
                user_prompt=prompt,
                temperature=0.78,
                max_tokens=7000,
            )

            try:
                result = self._extract_json(result_text)
            except (ValueError, json.JSONDecodeError) as parse_err:
                print(f"  [新大纲生成] 首次 JSON 解析失败，尝试 LLM 自修复: {str(parse_err)}", flush=True)
                result = self._llm_fix_json(result_text, str(parse_err), model=model)

            result["all_kept_original"] = False
            result = self._normalize_new_outline_result(
                result,
                selected_worldview=selected_worldview,
                selected_genre=selected_genre,
                target_audience=target_audience,
            )
            return result

        except Exception as e:
            return {"error": f"新大纲生成失败: {str(e)}"}

    def parse_and_extract(self, text: str, model: str = "volcengine") -> dict:
        """
        一次请求同时完成：
        1. 爆款小说拆解文本结构化（parsed_outline）
        2. 人物关系抽取（relationship_data）——只划分主要阵营，不做琐碎抽取

        返回 { "parsed_outline": {...}, "relationship_data": {...} }
        """
        max_length = 18000
        truncated_text = text[:max_length] + "\n...(文本已截断)" if len(text) > max_length else text

        prompt = f"""你是一个专业的爆款小说拆解分析师。请完成以下两件事，合并输出为一个 JSON。

## 任务一：结构化解析
把用户提供的"爆款小说拆解文本"整理为 `parsed_outline` 字段。

## 任务二：人物阵营与关系抽取
从拆解文本中提取人物关系，输出到 `relationship_data` 字段。

⚠️ 人物关系抽取的核心规则（非常重要）：
1. **只划分主要阵营**，阵营总数 2-4 个，用具体的、与故事内容相关的阵营名称（如"温静阵营""秦振邦公司""腐败势力"），禁止用笼统的"正义方/反派/中立方"
2. **每个阵营**列出该阵营的核心人物（只保留有名字的关键人物，配角和工具人可以忽略）
3. **关系只保留关键关系**，最多 8-10 条，聚焦阵营间对立、核心人物间的情感/利益/血缘关系，不要穷举所有人物两两关系
4. **function_slots 只标注 3-5 个核心功能位**：主角、核心对手、情感对象、关键盟友、关键背叛者（并非所有人物都要有功能位）
5. 每个人物只需要简短的一句话描述（身份+立场），不需要详细性格分析

请严格输出以下 JSON（只输出 JSON，不要任何解释）：
{{
  "parsed_outline": {{
    "worldview": "",
    "core_hooks_list": [],
    "environment": "",
    "story_summary": {{
      "background": "",
      "opening_conflict": "",
      "protagonist_profile": "",
      "main_events": "",
      "ending": ""
    }},
    "selling_point": "",
    "character_biographies": "",
    "outline": "",
    "outline_chapters": []
  }},
  "relationship_data": {{
    "characters": [
      {{
        "id": "1",
        "name": "人物姓名",
        "description": "一句话描述（身份+立场）",
        "group": "所属阵营名称"
      }}
    ],
    "relationships": [
      {{
        "source": "人物A",
        "target": "人物B",
        "relation": "关系类型",
        "description": "一句话关系描述"
      }}
    ],
    "relationship_summary": "用 2-3 句话总结整个人物关系链的核心对立结构",
    "factions": [
      {{
        "name": "阵营名称",
        "core_interest": "该阵营的核心利益/目标",
        "members": ["人物A", "人物B"]
      }}
    ],
    "function_slots": [
      {{
        "slot": "主角",
        "character_name": "姓名",
        "responsibility": "该人物在剧情中的核心作用"
      }}
    ]
  }}
}}

⚠️ 重要约束：
- parsed_outline 中的 `core_hooks_list` 必须是字符串数组
- parsed_outline 中如果某些字段原文没有明确写出，可留空字符串
- relationship_data 中 source/target 必须与 characters.name 完全一致
- 只输出 JSON

用户提供的爆款小说拆解文本：
{truncated_text}"""

        base = self._safe_parse_outline_text(text)

        try:
            result_text = self._chat(
                model=model,
                system_prompt="你是一个严谨的爆款小说拆解分析师。你只输出 JSON。",
                user_prompt=prompt,
                temperature=0.25,
                max_tokens=6000,
            )

            try:
                result = self._extract_json(result_text)
            except (ValueError, json.JSONDecodeError) as parse_err:
                print(f"  [合并解析] 首次 JSON 解析失败，尝试 LLM 自修复: {str(parse_err)}", flush=True)
                result = self._llm_fix_json(result_text, str(parse_err), model=model)

            # 提取并合并 parsed_outline
            po = result.get("parsed_outline", {})
            parsed_outline = {
                "worldview": po.get("worldview") or base.get("worldview", ""),
                "core_hooks_list": po.get("core_hooks_list") or base.get("core_hooks_list", []),
                "environment": po.get("environment") or base.get("environment", ""),
                "story_summary": po.get("story_summary") or {
                    "background": "", "opening_conflict": "", "protagonist_profile": "",
                    "main_events": "", "ending": "",
                },
                "selling_point": po.get("selling_point") or base.get("selling_point", ""),
                "character_biographies": po.get("character_biographies") or base.get("character_biographies", ""),
                "outline": po.get("outline") or base.get("outline", ""),
                "outline_chapters": po.get("outline_chapters") or [],
                "raw_text": text.strip(),
            }

            # 提取 relationship_data
            rd = result.get("relationship_data", {})
            characters = rd.get("characters", [])
            for i, char in enumerate(characters):
                if "id" not in char:
                    char["id"] = str(i + 1)

            relationship_data = {
                "characters": characters,
                "relationships": rd.get("relationships", []),
                "relationship_summary": rd.get("relationship_summary", ""),
                "factions": rd.get("factions", []),
                "function_slots": rd.get("function_slots", []),
            }

            return {
                "parsed_outline": parsed_outline,
                "relationship_data": relationship_data,
            }

        except Exception as e:
            # 降级：返回正则兜底的解析结果，关系数据为空
            return {
                "parsed_outline": {
                    "worldview": base.get("worldview", ""),
                    "core_hooks_list": base.get("core_hooks_list", []),
                    "environment": base.get("environment", ""),
                    "story_summary": {
                        "background": "", "opening_conflict": "", "protagonist_profile": "",
                        "main_events": "", "ending": "",
                    },
                    "selling_point": base.get("selling_point", ""),
                    "character_biographies": base.get("character_biographies", ""),
                    "outline": base.get("outline", ""),
                    "outline_chapters": [],
                    "raw_text": text.strip(),
                    "fallback": True,
                },
                "relationship_data": {
                    "characters": [],
                    "relationships": [],
                    "relationship_summary": "",
                    "factions": [],
                    "function_slots": [],
                    "error": f"合并解析失败: {str(e)}",
                },
            }

    def extract_relationships_from_outline(self, outline_text: str, model: str = "volcengine") -> dict:
        """
        基于爆款小说拆解文本提取人物关系，同时生成人物功能位摘要，
        供后续环境替换与人物替换使用。
        """
        max_length = 18000
        if len(outline_text) > max_length:
            outline_text = outline_text[:max_length] + "\n...(文本已截断)"

        prompt = f"""你是一个小说拆解分析师。请基于下面这份“爆款小说拆解结果”，提取人物关系网络，并总结人物功能位。

请严格输出 JSON，格式如下：
{{
  "characters": [
    {{
      "id": "1",
      "name": "人物姓名",
      "description": "人物身份、性格、剧情作用",
      "group": "所属阵营分组（根据故事内容自行分析命名，如：主角阵营、管理层、对手公司等）",
      "role_function": "人物功能位，如主角/核心对手/盟友/导师/情感对象/家人/工具人"
    }}
  ],
  "relationships": [
    {{
      "source": "人物A",
      "target": "人物B",
      "relation": "关系类型",
      "description": "关系描述"
    }}
  ],
  "relationship_summary": "用一段中文总结整个人物关系链结构",
  "function_slots": [
    {{
      "slot": "主角",
      "character_name": "姓名",
      "responsibility": "该人物在剧情中的作用"
    }}
  ]
}}

要求：
1. 重点从"人设传记、故事梗概、小说大纲"中提取人物
2. 除了表层关系，还要概括剧情功能关系
3. function_slots 要尽量覆盖关键人物功能位
4. source/target 必须与 characters.name 完全一致
5. ⚠️【关键】group 字段请根据故事内容自行分析和命名阵营（如"温静阵营""秦振邦公司""腐败势力"等有意义的分组名），阵营总数不超过 4 个。不要使用笼统的"正义方/反派/中立方/工具人"，要用具体的、与故事内容相关的阵营名称。
6. 只输出 JSON

爆款小说拆解文本：
{outline_text}"""

        try:
            result_text = self._chat(
                model=model,
                system_prompt="你是一个严谨的小说关系结构化助手。你只输出 JSON。",
                user_prompt=prompt,
                temperature=0.3,
                max_tokens=4096,
            )

            # 尝试解析，如果失败则让 LLM 自修复一次
            try:
                result = self._extract_json(result_text)
            except (ValueError, json.JSONDecodeError) as parse_err:
                print(f"  [关系抽取] 首次 JSON 解析失败，尝试让 LLM 自修复: {str(parse_err)}", flush=True)
                result = self._llm_fix_json(result_text, str(parse_err), model=model)

            if "characters" not in result:
                result["characters"] = []
            if "relationships" not in result:
                result["relationships"] = []
            if "function_slots" not in result:
                result["function_slots"] = []
            if "relationship_summary" not in result:
                result["relationship_summary"] = ""

            for i, char in enumerate(result["characters"]):
                if "id" not in char:
                    char["id"] = str(i + 1)

            return result
        except Exception as e:
            return {
                "error": f"人物关系抽取失败: {str(e)}",
                "characters": [],
                "relationships": [],
                "relationship_summary": "",
                "function_slots": [],
            }

    def replace_environment(
        self,
        original_outline_text: str,
        parsed_outline: dict,
        relationship_data: dict,
        target_environment: str = "",
        selected_worldview: str = "",
        selected_genres: list | None = None,
        target_audience: str = "",
        model: str = "volcengine",
    ) -> dict:
        """
        基于选定世界观和题材，生成 1 个最优候选小说方向。
        虽保留方法名，但语义已从"环境替换"升级为"候选方向生成"。
        target_audience: "男频" 或 "女频"，影响候选方向的主角性别和冲突倾向。
        """
        selected_genres = selected_genres or []
        genre_text = "、".join(selected_genres) if selected_genres else "未指定"
        user_hint = target_environment.strip()

        # 构建目标读者约束
        audience_constraint = ""
        if target_audience == "男频":
            audience_constraint = """
6. ⚠️【目标读者：男频】强制约束：
   - 候选方向必须以男性为绝对主角，故事围绕男性主角展开
   - 冲突类型偏向：权谋争霸、升级打怪、商战对决、兄弟义气、复仇逆袭
   - 情感走向偏向：热血、果断、有野心、逆袭型
   - 即使原爆款是女性主角的故事，也必须将主角转换为男性，重新设计冲突驱动"""
        elif target_audience == "女频":
            audience_constraint = """
6. ⚠️【目标读者：女频】强制约束：
   - 候选方向必须以女性为绝对主角，故事围绕女性主角展开
   - 冲突类型偏向：情感拉扯、宫斗宅斗、职场逆袭、复仇虐恋、甜宠反转
   - 情感走向偏向：聪慧、坚韧、独立自主、情感细腻
   - 即使原爆款是男性主角的故事，也必须将主角转换为女性，重新设计冲突驱动"""

        prompt = f"""你是一个"爆款小说改编策划师"。
你的任务不是凭空重写故事，而是基于已经验证有效的爆款逻辑，在用户选定的【世界观】与【题材】约束下，生成 1 个最优的候选小说方向。

【强制要求】
1. 候选方向必须属于这个世界观：{selected_worldview or "未指定"}
2. 候选方向必须紧扣这些题材：{genre_text}
3. 必须保留原爆款的关系拉扯、推进节奏、冲突机制
4. 不允许脱离所选题材自由发散
5. 如果用户有补充要求，必须吸收进方案：{user_hint or "无"}{audience_constraint}

请严格输出 JSON：
{{
  "candidates": [
    {{
      "id": "1",
      "target_environment": "候选小说方向名称（简短有辨识度）",
      "environment_concept": "一句话概括这个方向的核心卖点",
      "environment_description": "这个候选方向的故事背景/题材落点/主打氛围（3-5句）",
      "mapping_rules": [
        {{
          "original_element": "原故事要素",
          "new_element": "新故事对应要素",
          "logic": "为什么这样迁移后仍然成立"
        }}
      ],
      "conflict_mechanism": "该方向下最核心的冲突驱动机制",
      "character_environment_fit": "人物关系链在该方向中的落位方式",
      "adaptation_notes": "该方向适合打什么情绪点、爽点或反转点"
    }}
  ]
}}

关键信息如下：
用户选定世界观：
{selected_worldview}

用户选定题材：
{genre_text}

原始世界观：
{parsed_outline.get("worldview", "")}

原始故事环境：
{parsed_outline.get("environment", "")}

原始故事梗概：
{json.dumps(parsed_outline.get("story_summary", {}), ensure_ascii=False, indent=2)}

人物关系结构：
{json.dumps(relationship_data, ensure_ascii=False, indent=2)}

原始拆解全文（摘要）：
{original_outline_text[:4000]}
"""

        try:
            result_text = self._chat(
                model=model,
                system_prompt="你是一个擅长在既定世界观和题材约束下生成候选小说方向的策划专家。你只输出 JSON。",
                user_prompt=prompt,
                temperature=0.72,
                max_tokens=6000,
            )
            result = self._extract_json(result_text)
            if "candidates" not in result:
                result = {"candidates": [result]}
            result["original_environment"] = parsed_outline.get("environment", "")
            result["selected_worldview"] = selected_worldview
            result["selected_genres"] = selected_genres
            return result
        except Exception as e:
            return {"error": f"候选小说方向生成失败: {str(e)}"}

    def recommend_story_scenes(
        self,
        selected_worldview: str,
        selected_genres: list,
        selected_candidate: dict,
        scene_pool: list,
        model: str = "volcengine",
    ) -> dict:
        """
        从给定场景库中推荐最适合当前世界观 + 题材 + 候选方向的场景。
        """
        cleaned_scene_pool = []
        seen = set()
        for item in scene_pool:
            scene = str(item).strip()
            if scene and scene not in seen:
                seen.add(scene)
                cleaned_scene_pool.append(scene)

        if not cleaned_scene_pool:
            return {"error": "场景池为空，无法推荐场景"}

        prompt = f"""你是一个小说场景策划师。
请根据用户已经选定的【世界观】【题材】【候选小说方向】，从给定的场景库（约460个场景）中筛选并推荐最适合承载主要矛盾的故事场景。

【强制规则】
1. 优先从给定场景池中选择最匹配的 2-3 个场景
2. 如果场景池中的场景都不太适合当前故事方向，可以额外建议 1-2 个自创新场景（标记 from_pool 为 false）
3. 优先推荐最能承载"主要矛盾爆发、关系拉扯、冲突升级、情绪反转"的场景
4. 要特别考虑题材适配性和候选方向的具体背景
5. 每个推荐场景都要给出明确的推荐理由
6. 只输出 JSON

请输出：
{{
  "guidance": "给用户的简短提示语，说明为什么推荐这些场景",
  "recommended_scenes": [
    {{
      "name": "场景名",
      "reason": "该场景为什么适合当前故事（具体到候选方向的哪个冲突环节）",
      "from_pool": true
    }}
  ]
}}

注意：
- recommended_scenes 数组中推荐 2-3 个最合适的场景
- from_pool 为 true 表示来自给定场景池，为 false 表示是 AI 建议的新场景
- 场景名如果来自场景池，必须与池中名称完全一致

用户选定世界观：
{selected_worldview}

用户选定题材：
{json.dumps(selected_genres, ensure_ascii=False)}

用户选定候选小说方向：
{json.dumps(selected_candidate, ensure_ascii=False, indent=2)}

可选场景池：
{json.dumps(cleaned_scene_pool[:80], ensure_ascii=False, indent=2)}
"""

        try:
            result_text = self._chat(
                model=model,
                system_prompt="你是一个擅长为小说冲突设计主场景的策划助手。你只输出 JSON。",
                user_prompt=prompt,
                temperature=0.45,
                max_tokens=2500,
            )
            result = self._extract_json(result_text)
            recommended = result.get("recommended_scenes", [])
            if not isinstance(recommended, list):
                recommended = []

            cleaned_recommended = []
            for item in recommended:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name", "")).strip()
                reason = str(item.get("reason", "")).strip()
                from_pool = item.get("from_pool", True)
                if name:
                    # 来自场景池的场景必须在池中存在；AI 新建议的场景直接保留
                    if from_pool and name not in seen:
                        # 场景池中不存在，跳过
                        continue
                    tag = "（场景库）" if name in seen else "（AI 建议新场景）"
                    cleaned_recommended.append({
                        "name": name,
                        "reason": reason,
                        "from_pool": name in seen,
                        "tag": tag,
                    })

            return {
                "guidance": result.get("guidance") or "建议优先选择矛盾发生的主场景，再补充其他辅助场景。",
                "recommended_scenes": cleaned_recommended[:5],
            }
        except Exception as e:
            return {"error": f"场景推荐失败: {str(e)}"}

    def replace_characters_with_constraints(
        self,
        parsed_outline: dict,
        relationship_data: dict,
        environment_result: dict,
        user_instruction: str = "",
        target_audience: str = "",
        model: str = "volcengine",
    ) -> dict:
        """
        在新环境下替换人物信息，但保持人数和关系逻辑高度相似。
        target_audience: "男频" 或 "女频"，影响主角性别和角色特质倾向。
        """
        # 构建目标读者约束
        audience_constraint = ""
        if target_audience == "男频":
            audience_constraint = """
⚠️【目标读者：男频】强制约束：
- 主角必须为男性
- 角色特质偏向：热血、果断、有野心、有能力、逆袭型
- 冲突类型偏向：权谋争霸、升级打怪、商战对决、兄弟义气、复仇逆袭
- 女性角色作为辅助/情感线，但不能喧宾夺主
- 整体人设风格要让男性读者有代入感和爽感"""
        elif target_audience == "女频":
            audience_constraint = """
⚠️【目标读者：女频】强制约束：
- 主角必须为女性
- 角色特质偏向：聪慧、坚韧、有手段、情感细腻、独立自主
- 冲突类型偏向：情感拉扯、宫斗宅斗、职场逆袭、复仇虐恋、甜宠反转
- 男性角色作为情感对象/对手，要有魅力和层次感
- 整体人设风格要让女性读者有代入感和情感共鸣"""

        prompt = f"""你是一个爆款小说角色重构师。你的任务不是自由创作全新人设，而是：
1. 保留原爆款小说的人物数量级、人物功能位、关系链结构
2. 让人物身份与新的环境高度匹配
3. 让角色动力、冲突结构、情感拉扯方式保持强相似
4. 输出完整、可直接用于后续剧情生成的人设信息
{audience_constraint}

⚠️【长度控制】每个角色的 biography 不超过 150 字，description 不超过 80 字，motivation 不超过 60 字。确保 JSON 完整输出，不要被截断。

请严格输出 JSON，格式如下：
{{
  "character_count_target": 0,
  "role_mapping_summary": "",
  "characters": [
    {{
      "id": "1",
      "name": "",
      "original_role_slot": "",
      "new_identity": "",
      "group": "",
      "description": "",
      "biography": "",
      "motivation": "",
      "relationship_logic": ""
    }}
  ],
  "relationships": [
    {{
      "source": "",
      "target": "",
      "relation": "",
      "description": ""
    }}
  ],
  "character_biographies_markdown": ""
}}

要求：
1. 人物数量与原关系数据尽量一致
2. relationships 的结构逻辑必须与原始关系链高度相似
3. 人物身份必须和新环境匹配
4. 角色功能位必须尽量对应原始 function_slots
5. character_biographies_markdown 请输出适合前端展示和人工编辑的 Markdown 人设文档
6. 只输出 JSON
7. ⚠️ 【强制改名要求】所有人物的姓名必须全部更换为与新环境文化背景相符的全新姓名。严禁沿用原爆款小说中的任何人名（包括姓、名、字、号、外号、代号等），即使只改一个字也不允许。新名字必须是完全陌生的、适合新环境背景的名字。relationships 中的 source/target 也必须使用全新名字，并与 characters 中的 name 完全一致。

原始人物关系：
{json.dumps(relationship_data, ensure_ascii=False, indent=2)}

新环境信息：
{json.dumps(environment_result, ensure_ascii=False, indent=2)}

原故事梗概：
{json.dumps(parsed_outline.get("story_summary", {}), ensure_ascii=False, indent=2)}

用户补充要求：
{user_instruction}
"""

        try:
            result_text = self._chat(
                model=model,
                system_prompt="你是一个擅长约束式角色改写的小说策划师。你只输出紧凑的 JSON，控制总长度。",
                user_prompt=prompt,
                temperature=0.75,
                max_tokens=8192,
            )

            try:
                result = self._extract_json(result_text)
            except (ValueError, json.JSONDecodeError) as parse_err:
                print(f"  [人物替换] 首次 JSON 解析失败，尝试 LLM 自修复: {str(parse_err)}", flush=True)
                result = self._llm_fix_json(result_text, str(parse_err), model=model)

            if "characters" not in result:
                result["characters"] = []
            if "relationships" not in result:
                result["relationships"] = []

            for i, char in enumerate(result["characters"]):
                if "id" not in char:
                    char["id"] = str(i + 1)

            return result
        except Exception as e:
            return {"error": f"人物替换失败: {str(e)}"}

    def generate_new_storyline(
        self,
        parsed_outline: dict,
        environment_result: dict,
        character_result: dict,
        user_instruction: str = "",
        target_audience: str = "",
        model: str = "volcengine",
    ) -> dict:
        """
        生成新的故事梗概，输出格式与原始故事梗概一致。
        target_audience: "男频" 或 "女频"，影响故事节奏和情感走向。
        """
        audience_storyline = ""
        if target_audience == "男频":
            audience_storyline = """
⚠️【目标读者：男频】故事主线约束：
- 故事节奏偏向快节奏、强冲突、高密度爽点
- 主角（男性）的成长路线：逆袭崛起、实力碾压、步步高升
- 情感线为辅，事业线/权谋线/战斗线为主
- 核心爽点：打脸、复仇、升级、征服、兄弟情义
- 让男性读者读起来有代入感、有爽感"""
        elif target_audience == "女频":
            audience_storyline = """
⚠️【目标读者：女频】故事主线约束：
- 故事节奏偏向情感细腻、关系拉扯、虐恋交织
- 主角（女性）的成长路线：隐忍蛰伏、绝地反击、独立自强
- 情感线为主线或强并行线，不能弱化
- 核心爽点：打脸渣男/渣女、逆袭翻盘、甜宠撒糖、虐后重逢
- 让女性读者读起来有代入感、有情感共鸣"""

        prompt = f"""你是一个爆款小说主线改写师。请基于以下信息，生成新的故事主线。
{audience_storyline}

关键要求：
1. 不是凭空原创一个完全无关的新故事
2. 必须保留原爆款小说的冲突逻辑、推进节奏、爽点机制、关系拉扯结构
3. 但候选小说方向、场景和人物都必须替换成当前的新版本
4. 必须优先吸收 environment_result 中已经确定的世界观、题材、候选方向和已选场景
5. 输出格式必须与原始“故事梗概”一致

请严格输出 JSON：
{{
  "background": "",
  "opening_conflict": "",
  "protagonist_profile": "",
  "main_events": "",
  "ending": "",
  "storyline_summary": ""
}}

原始故事梗概：
{json.dumps(parsed_outline.get("story_summary", {}), ensure_ascii=False, indent=2)}

新环境：
{json.dumps(environment_result, ensure_ascii=False, indent=2)}

新人物：
{json.dumps(character_result, ensure_ascii=False, indent=2)}

用户补充要求：
{user_instruction}
"""

        try:
            result_text = self._chat(
                model=model,
                system_prompt="你是一个擅长在保留爆款逻辑的前提下进行故事主线迁移的小说改编专家。你只输出 JSON。",
                user_prompt=prompt,
                temperature=0.72,
                max_tokens=4096,
            )
            return self._extract_json(result_text)
        except Exception as e:
            return {"error": f"故事主线生成失败: {str(e)}"}

    def generate_environment_characters_bundle(
        self,
        original_outline_text: str,
        parsed_outline: dict,
        relationship_data: dict,
        target_environment: str = "",
        selected_worldview: str = "",
        selected_genres: list | None = None,
        target_audience: str = "",
        scene_pool: list | None = None,
        user_instruction: str = "",
        model: str = "volcengine",
    ) -> dict:
        """
        合并生成：
        1. 候选小说方向（1个）
        2. 推荐场景（2-3个）
        3. 人物替换结果
        目标：把原 Step 5 + Step 6 合并为一次 LLM 调用。
        """
        selected_genres = selected_genres or []
        scene_pool = scene_pool or []
        genre_text = "、".join(selected_genres) if selected_genres else "未指定"
        cleaned_scene_pool = []
        seen = set()
        for item in scene_pool:
            scene = str(item).strip()
            if scene and scene not in seen:
                seen.add(scene)
                cleaned_scene_pool.append(scene)

        audience_constraint = ""
        if target_audience == "男频":
            audience_constraint = """
⚠️【目标读者：男频】强制约束：
- 候选方向必须以男性为绝对主角
- 新人物中的主角必须为男性
- 冲突类型偏向：权谋争霸、升级打怪、商战对决、兄弟义气、复仇逆袭
- 角色特质偏向：热血、果断、有野心、有能力
- 女性角色可作为情感线或辅助线，但不能喧宾夺主"""
        elif target_audience == "女频":
            audience_constraint = """
⚠️【目标读者：女频】强制约束：
- 候选方向必须以女性为绝对主角
- 新人物中的主角必须为女性
- 冲突类型偏向：情感拉扯、宫斗宅斗、职场逆袭、复仇虐恋、甜宠反转
- 角色特质偏向：聪慧、坚韧、有手段、情感细腻、独立自主
- 男性角色作为情感对象/对手，要有魅力和层次感"""

        prompt = f"""你是一个爆款小说改编总策划。请在一次输出中完成以下三件事：

## 任务一：生成 1 个最优候选小说方向
要求：
1. 必须属于这个世界观：{selected_worldview or "未指定"}
2. 必须紧扣这些题材：{genre_text}
3. 保留原爆款的关系拉扯、推进节奏、冲突机制
4. 吸收用户补充要求：{target_environment or "无"}

## 任务二：从场景池中推荐 2-3 个最适合的场景
要求：
1. 优先从给定场景池里选
2. 场景必须服务于候选方向中的核心冲突和关系拉扯
3. 如果场景池都不合适，可额外建议 1 个新场景，from_pool=false

## 任务三：直接完成人物替换
要求：
1. 角色数量、关系结构、功能位尽量与原关系数据一致
2. 人物身份必须适配新环境和推荐场景
3. 所有人物必须改成全新姓名，不能沿用原名
4. biography 不超过150字，description 不超过80字，motivation 不超过60字
{audience_constraint}

请严格输出 JSON：
{{
  "candidate": {{
    "id": "1",
    "target_environment": "候选小说方向名称",
    "environment_concept": "一句话概括核心卖点",
    "environment_description": "故事背景/题材落点/主打氛围（3-5句）",
    "mapping_rules": [
      {{
        "original_element": "原故事要素",
        "new_element": "新故事要素",
        "logic": "迁移逻辑"
      }}
    ],
    "conflict_mechanism": "核心冲突驱动机制",
    "character_environment_fit": "人物关系链在该方向中的落位方式",
    "adaptation_notes": "该方向适合打什么情绪点、爽点或反转点"
  }},
  "recommended_scenes": [
    {{
      "name": "场景名",
      "reason": "推荐理由",
      "from_pool": true
    }}
  ],
  "scene_guidance": "简短提示语",
  "character_result": {{
    "character_count_target": 0,
    "role_mapping_summary": "",
    "characters": [
      {{
        "id": "1",
        "name": "",
        "original_role_slot": "",
        "new_identity": "",
        "group": "",
        "description": "",
        "biography": "",
        "motivation": "",
        "relationship_logic": ""
      }}
    ],
    "relationships": [
      {{
        "source": "",
        "target": "",
        "relation": "",
        "description": ""
      }}
    ],
    "character_biographies_markdown": ""
  }}
}}

原始世界观：
{parsed_outline.get("worldview", "")}

原始故事环境：
{parsed_outline.get("environment", "")}

原始故事梗概：
{json.dumps(parsed_outline.get("story_summary", {}), ensure_ascii=False, indent=2)}

原始人物关系：
{json.dumps(relationship_data, ensure_ascii=False, indent=2)}

原始拆解全文（摘要）：
{original_outline_text[:4000]}

可选场景池：
{json.dumps(cleaned_scene_pool[:120], ensure_ascii=False, indent=2)}

用户补充要求：
{user_instruction}
"""

        prompt += """

补充硬性约束：
1. 必须控制总输出长度，避免 JSON 被截断
2. mapping_rules 最多输出 4 条
3. recommended_scenes 最多输出 3 条
4. characters 最多输出 8 人，只保留关键人物
5. character_biographies_markdown 控制在 1200 字以内
6. 只输出一个完整 JSON，不要输出额外解释
"""

        try:
            result_text = self._chat(
                model=model,
                system_prompt="你是一个擅长爆款小说迁移改编的总策划。你只输出 JSON。",
                user_prompt=prompt,
                temperature=0.72,
                max_tokens=6500,
            )
            try:
                result = self._extract_json(result_text)
            except (ValueError, json.JSONDecodeError) as parse_err:
                print(f"  [合并生成] 首次 JSON 解析失败，尝试 LLM 自修复: {str(parse_err)}", flush=True)
                result = self._llm_fix_json(result_text, str(parse_err), model=model)

            candidate = result.get("candidate") or {}
            recommended = result.get("recommended_scenes") or []
            character_result = result.get("character_result") or {}

            for i, char in enumerate(character_result.get("characters", [])):
                if "id" not in char:
                    char["id"] = str(i + 1)

            normalized_recommended = []
            for item in recommended:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name", "")).strip()
                reason = str(item.get("reason", "")).strip()
                from_pool = bool(item.get("from_pool", True))
                if not name:
                    continue
                if from_pool and cleaned_scene_pool and name not in seen:
                    continue
                normalized_recommended.append({
                    "name": name,
                    "reason": reason,
                    "from_pool": name in seen if cleaned_scene_pool else from_pool,
                    "tag": "（场景库）" if name in seen else "（AI 建议新场景）",
                })

            return {
                "candidate": candidate,
                "recommended_scenes": normalized_recommended[:5],
                "scene_guidance": result.get("scene_guidance") or "建议优先选择矛盾爆发的主场景。",
                "character_result": character_result,
                "selected_worldview": selected_worldview,
                "selected_genres": selected_genres,
            }
        except Exception as e:
            return {"error": f"候选方向+场景+人物合并生成失败: {str(e)}"}

    def generate_full_framework_bundle(
        self,
        original_outline_text: str,
        parsed_outline: dict,
        relationship_data: dict,
        environment_result: dict,
        character_result: dict,
        user_instruction: str = "",
        target_audience: str = "",
        model: str = "volcengine",
    ) -> dict:
        """
        合并生成：
        1. 新故事主线
        2. 新的完整小说框架
        目标：把原 Step 7 + Step 8 合并为一次 LLM 调用。
        """
        audience_framework = ""
        if target_audience == "男频":
            audience_framework = """
⚠️【目标读者：男频】整体框架约束：
- 主角必须为男性，故事以男性视角展开
- 整体基调：热血、爽感、逆袭、征服
- 章节节奏：前3章快速建立矛盾+展示主角实力，中段持续升级打怪，后段高潮爆发+大逆转
- 一句话卖点必须打到男性读者的爽点
- 情感线可有但不能占主导，事业线/战斗线为核心驱动"""
        elif target_audience == "女频":
            audience_framework = """
⚠️【目标读者：女频】整体框架约束：
- 主角必须为女性，故事以女性视角展开
- 整体基调：虐恋、反转、独立成长、情感共鸣
- 章节节奏：前3章制造情感困境+引发共鸣，中段情感拉扯+身份逆转，后段绝地反击+感情升华
- 一句话卖点必须打到女性读者的情绪点
- 情感线必须是核心驱动之一，不能弱化"""

        prompt = f"""你是一个小说策划总编。请直接一次性生成：
1. 新故事主线（storyline_result）
2. 新的完整小说框架（framework_result）
{audience_framework}

## 核心要求
1. 不是凭空原创，必须保留原爆款的冲突逻辑、推进节奏、爽点机制、关系拉扯结构
2. 必须吸收 environment_result 中已经确定的世界观、题材、候选方向和已选场景
3. 必须吸收 character_result 中已经生成的新人物
4. 最终框架章节数固定十章，按起（1-3）承（4-6）转（7-8）合（9-10）
5. `core_hooks_list` 中每一项必须是2-4个字短标签
6. 只输出 JSON

请严格输出 JSON：
{{
  "storyline_result": {{
    "background": "",
    "opening_conflict": "",
    "protagonist_profile": "",
    "main_events": "",
    "ending": "",
    "storyline_summary": ""
  }},
  "framework_result": {{
    "worldview": "",
    "core_hooks": "",
    "core_conflict": "",
    "core_hooks_list": ["逆袭", "复仇"],
    "environment": "",
    "story_summary": {{
      "opening_conflict": "",
      "protagonist_profile": "",
      "main_events": "",
      "ending": ""
    }},
    "selling_point": "",
    "character_biographies": "",
    "chapter_outline": [
      {{
        "chapter": 1,
        "section": "起",
        "section_theme": "",
        "plot": "",
        "article_emotion": "",
        "reader_emotion": "",
        "pace": ""
      }}
    ],
    "final_text": ""
  }}
}}

⚠️ framework_result.final_text 必须严格遵循原 generate_new_framework 方法中的输出结构：
- 必须包含【一、世界观】到【七、小说大纲】
- 阶段标题格式必须是：第X阶段（起/承/转/合）：阶段主题名
- 章节标题格式必须是：第N章：
- 每章包含：- 剧情： / - 文章情绪： / - 读者情绪： / - 本章节奏：

原始拆解文本：
{original_outline_text}

原始解析结构：
{json.dumps(parsed_outline, ensure_ascii=False, indent=2)}

人物关系结构：
{json.dumps(relationship_data, ensure_ascii=False, indent=2)}

环境结果：
{json.dumps(environment_result, ensure_ascii=False, indent=2)}

人物结果：
{json.dumps(character_result, ensure_ascii=False, indent=2)}

用户补充要求：
{user_instruction}
"""

        prompt += """

补充硬性约束：
1. 必须控制总输出长度，避免 JSON 被截断
2. storyline_result 每个字段尽量控制在 120-220 字以内
3. framework_result.chapter_outline 固定 10 章，但每章 plot 控制精炼
4. framework_result.final_text 必须完整，但整体尽量压缩表达
5. 只输出一个完整 JSON，不要输出额外解释
"""

        try:
            result_text = self._chat(
                model=model,
                system_prompt="你是一个严谨的中文小说框架生成助手。你只输出 JSON。",
                user_prompt=prompt,
                temperature=0.78,
                max_tokens=7000,
            )
            try:
                result = self._extract_json(result_text)
            except (ValueError, json.JSONDecodeError) as parse_err:
                print(f"  [合并框架] 首次 JSON 解析失败，尝试 LLM 自修复: {str(parse_err)}", flush=True)
                result = self._llm_fix_json(result_text, str(parse_err), model=model)
            storyline_result = result.get("storyline_result") or {}
            framework_result = result.get("framework_result") or {}

            framework_result = self._post_process_hooks(
                framework_result,
                environment_result,
                storyline_result,
                model,
            )

            return {
                "storyline_result": storyline_result,
                "framework_result": framework_result,
            }
        except Exception as e:
            return {"error": f"主线+最终框架合并生成失败: {str(e)}"}

    def generate_new_framework(
        self,
        original_outline_text: str,
        parsed_outline: dict,
        relationship_data: dict,
        environment_result: dict,
        character_result: dict,
        storyline_result: dict,
        user_instruction: str = "",
        target_audience: str = "",
        model: str = "volcengine",
    ) -> dict:
        """
        生成最终新的小说拆解框架，输出格式与输入结构相同。
        target_audience: "男频" 或 "女频"，影响整体框架风格。
        """
        audience_framework = ""
        if target_audience == "男频":
            audience_framework = """
⚠️【目标读者：男频】整体框架约束：
- 主角必须为男性，故事以男性视角展开
- 整体基调：热血、爽感、逆袭、征服
- 章节节奏：前3章快速建立矛盾+展示主角实力，中段持续升级打怪，后段高潮爆发+大逆转
- 一句话卖点必须打到男性读者的爽点（如：权谋、复仇、实力碾压）
- 情感线可有但不能占主导，事业线/战斗线为核心驱动"""
        elif target_audience == "女频":
            audience_framework = """
⚠️【目标读者：女频】整体框架约束：
- 主角必须为女性，故事以女性视角展开
- 整体基调：虐恋、反转、独立成长、情感共鸣
- 章节节奏：前3章制造情感困境+引发同情共鸣，中段情感拉扯+身份逆转，后段绝地反击+感情升华
- 一句话卖点必须打到女性读者的情绪点（如：虐后重逢、打脸渣男、逆袭翻盘）
- 情感线必须是核心驱动之一，不能弱化"""

        prompt = f"""你是一个小说策划总编。现在请你根据已有的中间成果，生成一份"新的小说框架"。
{audience_framework}

要求：
1. 输出结构必须包含以下 7 个一级模块
2. 最终结果必须是"基于原爆款逻辑改造出的新框架"，不是脱离原逻辑的全新内容
3. 章节数固定十章，按"起承转合"分组：起（第1-3章）、承（第4-6章）、转（第7-8章）、合（第9-10章）
4. `core_hooks_list` 中每一项必须是2-4个字的短标签
5. `chapter_outline` 中每一章都必须包含 `section` 字段，只能填：起 / 承 / 转 / 合
6. 只输出 JSON，不要输出解释

JSON 格式：
{{
  "worldview": "⚠️【必须是新故事的世界观】根据新环境和新故事设定重新构建的世界观描述。严禁照搬原爆款小说的世界观。",
  "core_hooks": "核心梗的逗号分隔字符串，如：职场霸凌、逆袭打脸、天才崛起",
  "core_conflict": "核心冲突的一句话描述",
  "core_hooks_list": ["逆袭", "复仇", "夺权"],
  "environment": "故事背景环境描述",
  "story_summary": {{
    "opening_conflict": "开场冲突",
    "protagonist_profile": "主角画像：身份 + 核心特质 + 成长弧线",
    "main_events": "主线事件：事件1 -> 事件2 -> 事件3 -> ...",
    "ending": "结局描述"
  }},
  "selling_point": "一句话卖点，第一人称视角，有画面感和爽感",
  "character_biographies": "完整的人物小传文本（见下方格式要求）",
  "chapter_outline": [
    {{
      "chapter": 1,
      "section": "起",
      "section_theme": "该阶段的主题名称，如：奖金疑云与决裂",
      "plot": "本章剧情描述",
      "article_emotion": "文章情绪",
      "reader_emotion": "读者情绪",
      "pace": "本章节奏"
    }}
  ],
  "final_text": "（见下方 final_text 格式模板，必须严格遵守）"
}}

⚠️⚠️⚠️ final_text 必须严格按照以下模板格式输出，不允许任何格式偏差 ⚠️⚠️⚠️

```
【一、世界观】
{{新故事的世界观描述，严禁使用原爆款的世界观}}

【二、核心梗】
【核心梗】：{{2-4字短标签，逗号分隔，如：职场霸凌、逆袭打脸、天才崛起、商战复仇}}
【核心冲突】：{{一句话描述核心冲突}}

【三、故事背景】
{{故事环境描述}}

【四、故事梗概】
【开场冲突】：{{开场冲突描述}}
【主角画像】：{{身份 + 核心特质 + 成长弧线}}
【主线事件】：{{事件1 -> 事件2 -> 事件3 -> ...用箭头连接}}
【结局】：{{结局描述}}

【五、一句话卖点】
{{第一人称视角的卖点描述，有画面感和爽感}}

【六、人物小传】
1. 核心主角
（角色名）
（定位）{{角色定位描述}}
标签：{{性格标签}}
形象：{{外貌形象描述}}
性格：{{性格描述；动因说明}}
关键经历：{{经历1 -> 经历2 -> 经历3 -> ...}}
【优点】：{{优点}}
【缺点】：{{缺点}}

2. 核心反派/对立角色
（角色名）
（定位）{{角色定位描述}}
标签：{{性格标签}}
形象：{{外貌形象描述}}
性格：{{性格描述；动因说明}}
关键经历：{{经历描述}}
【情感变化】：{{情感变化弧线}}

3. 关键女配/男配
（角色名）
（定位）{{角色定位描述}}
标签：{{性格标签}}
形象：{{外貌形象描述}}
性格：{{性格描述；动因说明}}
关键经历：{{经历描述}}
【最终结局】：{{结局}}

（如有多个配角，继续用相同格式列出）

4. 正面配角/守护者
（角色名）
（定位）{{角色定位描述}}
标签：{{性格标签}}
形象：{{外貌形象描述}}
性格：{{性格描述；动因说明}}
关键经历：{{经历描述}}
【最终结局】：{{结局}}

【七、小说大纲】
第一阶段（起）：{{阶段主题名}}

第1章：
- 剧情：{{剧情描述}}
- 文章情绪：{{文章情绪}}
- 读者情绪：{{读者情绪}}
- 本章节奏：{{节奏描述}}

第2章：
- 剧情：{{剧情描述}}
- 文章情绪：{{文章情绪}}
- 读者情绪：{{读者情绪}}
- 本章节奏：{{节奏描述}}

第3章：
- 剧情：{{剧情描述}}
- 文章情绪：{{文章情绪}}
- 读者情绪：{{读者情绪}}
- 本章节奏：{{节奏描述}}

第二阶段（承）：{{阶段主题名}}

第4章：
- 剧情：{{剧情描述}}
- 文章情绪：{{文章情绪}}
- 读者情绪：{{读者情绪}}
- 本章节奏：{{节奏描述}}

第5章：
- 剧情：{{剧情描述}}
- 文章情绪：{{文章情绪}}
- 读者情绪：{{读者情绪}}
- 本章节奏：{{节奏描述}}

第6章：
- 剧情：{{剧情描述}}
- 文章情绪：{{文章情绪}}
- 读者情绪：{{读者情绪}}
- 本章节奏：{{节奏描述}}

第三阶段（转）：{{阶段主题名}}

第7章：
- 剧情：{{剧情描述}}
- 文章情绪：{{文章情绪}}
- 读者情绪：{{读者情绪}}
- 本章节奏：{{节奏描述}}

第8章：
- 剧情：{{剧情描述}}
- 文章情绪：{{文章情绪}}
- 读者情绪：{{读者情绪}}
- 本章节奏：{{节奏描述}}

第四阶段（合）：{{阶段主题名}}

第9章：
- 剧情：{{剧情描述}}
- 文章情绪：{{文章情绪}}
- 读者情绪：{{读者情绪}}
- 本章节奏：{{节奏描述}}

第10章：
- 剧情：{{剧情描述}}
- 文章情绪：{{文章情绪}}
- 读者情绪：{{读者情绪}}
- 本章节奏：{{节奏描述}}
```

⚠️ final_text 格式强制规则（逐条检查，缺一不可）：
1. 不允许出现【导语】
2. 阶段标题格式必须是：`第X阶段（起/承/转/合）：阶段主题名`，不带方括号，不标注章节范围
3. 章节标题格式必须是：`第N章：`（用阿拉伯数字1-10，带冒号）
4. 每章的4个字段必须用 `- ` 短横线前缀，格式为：`- 剧情：xxx`、`- 文章情绪：xxx`、`- 读者情绪：xxx`、`- 本章节奏：xxx`
5. 章节分配固定：起=第1-3章，承=第4-6章，转=第7-8章，合=第9-10章
6. 人物小传中主角用【优点】【缺点】，反派用【情感变化】，配角用【最终结局】
7. 故事梗概中【主线事件】用 `->` 箭头连接各事件

原始拆解文本：
{original_outline_text}

原始解析结构：
{json.dumps(parsed_outline, ensure_ascii=False, indent=2)}

人物关系结构：
{json.dumps(relationship_data, ensure_ascii=False, indent=2)}

环境替换结果：
{json.dumps(environment_result, ensure_ascii=False, indent=2)}

人物替换结果：
{json.dumps(character_result, ensure_ascii=False, indent=2)}

新故事主线：
{json.dumps(storyline_result, ensure_ascii=False, indent=2)}

用户补充要求：
{user_instruction}
"""

        try:
            result_text = self._chat(
                model=model,
                system_prompt="你是一个严谨的中文小说框架生成助手。你只输出 JSON。",
                user_prompt=prompt,
                temperature=0.78,
                max_tokens=8192,
            )
            result = self._extract_json(result_text)

            # ---- 核心梗匹配后处理 ----
            result = self._post_process_hooks(result, environment_result, storyline_result, model)

            return result
        except Exception as e:
            return {"error": f"最终框架生成失败: {str(e)}"}

    def _post_process_hooks(self, result, environment_result=None, storyline_result=None, model="volcengine"):
        """
        对 generate_new_framework 输出进行核心梗标签标准化后处理。
        策略：直接用 LLM 从标签库中语义匹配 3-5 个最合适的标签。
        """
        if not self.hook_matcher or not self.hook_matcher.entries:
            print("  [核心梗匹配] HookMatcher 不可用，跳过后处理", flush=True)
            return result

        print("\n  ====== [核心梗匹配] 开始后处理 ======", flush=True)
        llm_hooks = result.get("core_hooks_list", [])
        if isinstance(llm_hooks, str):
            llm_hooks = [h.strip() for h in llm_hooks.split("、") if h.strip()]
        print(f"  [核心梗匹配] LLM 原始输出: {llm_hooks}", flush=True)

        # 构建故事上下文
        story_summary = storyline_result or result.get("story_summary", {})
        worldview = (environment_result or {}).get("selected_worldview", "")
        genres = (environment_result or {}).get("selected_genres", [])
        genre = "、".join(genres) if genres else ""
        env_desc = ""
        candidates_list = (environment_result or {}).get("candidates", [])
        if candidates_list:
            env_desc = candidates_list[0].get("environment_description", "")

        # 构建标签库文本（按分类分组）
        tag_groups = {}
        for entry in self.hook_matcher.entries:
            cat = entry.get("category", "未分类")
            if cat not in tag_groups:
                tag_groups[cat] = []
            tag_groups[cat].append(f"{entry['tag']}（{entry.get('description', '')[:20]}）")

        tag_list_text = ""
        for cat, tags in tag_groups.items():
            tag_list_text += f"\n【{cat}】：\n" + "\n".join(f"  - {t}" for t in tags)

        # 构建故事摘要
        if isinstance(story_summary, dict):
            summary_text = json.dumps(story_summary, ensure_ascii=False, indent=2)
        else:
            summary_text = str(story_summary)

        # 人物小传摘要
        char_bio = result.get("character_biographies", "")
        if isinstance(char_bio, str) and len(char_bio) > 500:
            char_bio = char_bio[:500]

        llm_prompt = f"""你是一个爆款小说核心梗标签匹配专家。

请根据以下新故事的完整信息，从标签库中精准选出 3-5 个与这个故事最匹配的核心梗标签。

## 匹配标准（非常重要）
1. 标签必须准确反映故事的**核心冲突机制**、**情感拉扯方式**、**爽点/虐点类型**
2. 不要选"看起来沾边但实际不是故事核心"的标签
3. 优先选择能概括故事**最大卖点**和**最强情绪钩子**的标签
4. 每个标签都要有明确的故事依据，不能凑数

## 故事信息
【世界观】：{worldview}
【题材】：{genre}
【故事环境】：{env_desc}
【LLM 生成的候选核心梗】：{', '.join(llm_hooks)}
【故事梗概】：
{summary_text}
【人物小传摘要】：
{char_bio}
【核心冲突】：{result.get('core_conflict', '')}
【一句话卖点】：{result.get('selling_point', '')}

## 可选标签库
{tag_list_text}

## 输出要求
请输出一个 JSON 对象，格式如下：
{{
  "selected_tags": ["标签1", "标签2", "标签3"],
  "reasons": {{
    "标签1": "选择理由（一句话说明与故事的对应关系）",
    "标签2": "选择理由",
    "标签3": "选择理由"
  }}
}}

⚠️ 严格要求：
- selected_tags 必须是 3-5 个标签
- 每个标签必须来自上面的标签库（完全一致）
- 只输出 JSON，不要解释"""

        final_tags = []
        try:
            print(f"  [核心梗匹配] 正在用 LLM 语义匹配...", flush=True)
            llm_text = self._chat(
                model=model,
                system_prompt="你是一个爆款小说核心梗标签匹配专家。你只输出 JSON。",
                user_prompt=llm_prompt,
                temperature=0.3,
                max_tokens=1024,
            )
            llm_result = self._extract_json(llm_text)

            if isinstance(llm_result, dict):
                selected = llm_result.get("selected_tags", [])
                reasons = llm_result.get("reasons", {})
            elif isinstance(llm_result, list):
                selected = llm_result
                reasons = {}
            else:
                selected = []
                reasons = {}

            # 验证标签有效性
            valid, invalid = self.hook_matcher.validate_tags(selected)
            print(f"  [核心梗匹配] LLM 选择: 有效{valid}, 无效{invalid}", flush=True)
            for tag in valid:
                print(f"    ✓ {tag}: {reasons.get(tag, '—')}", flush=True)

            final_tags = valid[:5]  # 最多5个

        except Exception as e:
            print(f"  [核心梗匹配] LLM 语义匹配失败: {e}", flush=True)

        # 如果 LLM 匹配失败或结果太少，用精确匹配兜底
        if len(final_tags) < 3:
            print(f"  [核心梗匹配] LLM 结果不足3个，用精确匹配兜底...", flush=True)
            for keyword in llm_hooks:
                if keyword in self.hook_matcher.tag_index and keyword not in final_tags:
                    final_tags.append(keyword)
                elif keyword in self.hook_matcher.alias_index:
                    tag = self.hook_matcher.alias_index[keyword]["tag"]
                    if tag not in final_tags:
                        final_tags.append(tag)
                if len(final_tags) >= 5:
                    break

        final_tags = final_tags[:5]  # 严格限制最多5个

        if final_tags:
            print(f"  [核心梗匹配] 最终标签 ({len(final_tags)}): {final_tags}", flush=True)
            result["core_hooks_list"] = final_tags
            result["core_hooks"] = "、".join(final_tags)
            final_text = result.get("final_text", "")
            if final_text and "【核心梗】" in final_text:
                new_line = f"【核心梗】：{', '.join(final_tags)}"
                result["final_text"] = re.sub(r"【核心梗】[：:]\s*[^\n]+", new_line, final_text, count=1)
            result["_hook_match_details"] = {
                "llm_original": llm_hooks,
                "final_tags": final_tags,
            }
        else:
            print(f"  [核心梗匹配] 未匹配到标准化标签，保留 LLM 原始输出", flush=True)

        print("  ====== [核心梗匹配] 后处理完成 ======\n", flush=True)
        return result

    def match_hooks_standalone(self, candidate_keywords=None, story_summary=None,
                               environment="", genre="", worldview="", model="volcengine"):
        """独立核心梗匹配接口，可单独调用测试"""
        if not self.hook_matcher or not self.hook_matcher.entries:
            return {"error": "HookMatcher 不可用"}
        result = {"local_matches": [], "llm_matches": [], "final_tags": []}
        seen = set()
        if candidate_keywords:
            matches = self.hook_matcher.match_keywords(candidate_keywords, top_k=8)
            result["local_matches"] = [{"tag": m["tag"], "category": m["category"],
                "match_type": m["_match_type"], "matched_by": m["_matched_by"]} for m in matches]
            for m in matches:
                seen.add(m["tag"])
                result["final_tags"].append(m["tag"])
        if story_summary:
            try:
                llm_prompt = self.hook_matcher.match_by_context(
                    story_summary=story_summary, environment=environment,
                    genre=genre, worldview=worldview, existing_hooks=candidate_keywords or [], top_k=8)
                llm_text = self._chat(model=model,
                    system_prompt="你是一个爆款小说核心梗标签匹配专家。你只输出 JSON 数组。",
                    user_prompt=llm_prompt, temperature=0.3, max_tokens=1024)
                llm_selected = self._extract_json(llm_text)
                if isinstance(llm_selected, list):
                    valid, _ = self.hook_matcher.validate_tags(llm_selected)
                    result["llm_matches"] = valid
                    for t in valid:
                        if t not in seen:
                            result["final_tags"].append(t)
                            seen.add(t)
            except Exception as e:
                result["llm_error"] = str(e)
        result["final_tags"] = result["final_tags"][:8]
        return result

    # ==============================
    # 原有功能：世界观生成
    # ==============================
    def generate_worldview(
        self,
        model: str = "volcengine",
        prompt_mode: str = "builtin",
        custom_prompt: str = "",
        core_instruction: str = "",
        mythology: str = "",
        extra_info: str = "",
    ) -> dict:
        if prompt_mode == "custom" and custom_prompt.strip():
            system_prompt = custom_prompt.strip()
        else:
            system_prompt = BUILTIN_WORLDVIEW_PROMPT

        user_parts = []
        has_user_input = bool(core_instruction.strip() or mythology.strip() or extra_info.strip())

        if has_user_input:
            user_parts.append("请严格根据以下用户提供的信息生成一个完整的世界观设定。生成的世界观必须紧密围绕用户指定的内容展开，所有设定都要与用户的要求高度契合，不要偏离用户的核心需求：\n")

            if core_instruction.strip():
                user_parts.append(f"【核心指令/类型】（这是最重要的要求，世界观的整体风格、主题、类型都必须围绕此展开）\n{core_instruction.strip()}\n")

            if mythology.strip():
                user_parts.append(f"【神话体系参考】（世界观中的神话、起源、信仰体系必须融入或参考此内容）\n{mythology.strip()}\n")

            if extra_info.strip():
                user_parts.append(f"【补充信息】（请将以下补充信息融入世界观设定中）\n{extra_info.strip()}\n")

            user_parts.append("重要提醒：生成的世界观必须充分体现以上用户提供的所有信息，确保每一项用户输入都在最终结果中有所体现和展开。请开始生成完整的世界观设定文档：")
        else:
            user_parts.append("用户未提供具体要求，请自由发挥，创造一个独特、离奇、引人入胜的世界观。\n")
            user_parts.append("请开始生成完整的世界观设定文档：")

        user_prompt = "\n".join(user_parts)

        try:
            content = self._chat(
                model=model,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=0.8,
                max_tokens=8192,
            )
            return {"content": content}
        except Exception as e:
            return {"error": f"API 调用失败: {str(e)}"}

    # ==============================
    # 原有功能：人设生成
    # ==============================
    def generate_characters(
        self,
        model: str = "volcengine",
        prompt_mode: str = "builtin",
        custom_prompt: str = "",
        genre: str = "",
        char_count: str = "",
        worldview: str = "",
        extra_info: str = "",
    ) -> dict:
        if prompt_mode == "custom" and custom_prompt.strip():
            system_prompt = custom_prompt.strip()
        else:
            system_prompt = BUILTIN_CHARACTER_GEN_PROMPT

        count = 2
        if char_count.strip():
            try:
                parsed = int(char_count.strip())
                if 1 <= parsed <= 20:
                    count = parsed
            except ValueError:
                pass

        user_parts = []
        user_parts.append(f"请根据以下信息生成 **{count}个** 完整的人物设定：\n")
        user_parts.append(f"【题材类型】\n{genre.strip()}\n")

        if worldview.strip():
            user_parts.append(f"【世界观设定】\n{worldview.strip()}\n")

        if extra_info.strip():
            user_parts.append(f"【补充信息】\n{extra_info.strip()}\n")

        user_parts.append(f"请生成 {count} 个角色的完整人设，第一个角色为主角。请开始：")
        user_prompt = "\n".join(user_parts)

        try:
            content = self._chat(
                model=model,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=0.85,
                max_tokens=8192,
            )
            return {"content": content}
        except Exception as e:
            return {"error": f"API 调用失败: {str(e)}"}
