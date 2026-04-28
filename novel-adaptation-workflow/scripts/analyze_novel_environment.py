"""
爆款小说三层分析脚本
===========================
对 /Users/yiye/Desktop/fanqie/下载小说存储库 中的所有小说进行三层维度分析：
  L1 - 世界观（固定5类：现代、年代、古代、未来、玄幻）
  L2 - 题材（自由生成后聚类，≤20种）
  L3 - 场景（直接收集，不聚类，构建场景库）

输出：
  - novel_analysis_raw.json          每篇小说的原始分析结果
  - novel_analysis_merged.json       聚类后的完整结果 + 交叉分布
  - novel_analysis_report.html       可视化报告（世界观/题材/场景/交叉热力图）
"""

import json
import os
import re
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from openai import OpenAI
from tqdm import tqdm

# ========================================
# 配置
# ========================================
NOVEL_DIR = Path("/Users/yiye/Desktop/fanqie/下载小说存储库")
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "novel_environment_output"

# 模型选择：'deepseek'、'kimi' 或 'volcengine'
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "volcengine")

# DeepSeek 配置（原有）
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "sk-8e7e4dc397124f259a6d42578da7dde3")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

# Kimi (Moonshot) 配置（原有）
KIMI_API_KEY = os.getenv("KIMI_API_KEY", "sk-saNsevUptju96ODQOZeFfVPrK20lrmrL3Jv4JV1kNWj1b95T")
KIMI_BASE_URL = os.getenv("KIMI_BASE_URL", "https://api.moonshot.cn/v1")
KIMI_MODEL = os.getenv("KIMI_MODEL", "kimi-k2.5")

# 火山引擎 ARK 配置
VOLCENGINE_API_KEY = os.getenv("VOLCENGINE_API_KEY", "b925bea7-c62a-4577-891f-8ae834aa0fb7")
VOLCENGINE_BASE_URL = os.getenv("VOLCENGINE_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")
VOLCENGINE_MODEL = os.getenv("VOLCENGINE_MODEL", "deepseek-v3-2-251201")

MAX_SAMPLE_CHARS = 4000          # 每篇小说最多读取的字符数
MAX_NOVELS = 1000                # 最多分析的小说数量（0 表示不限制）
GENRE_CATEGORY_LIMIT = 20       # 题材聚类上限
REQUEST_SLEEP_SECONDS = 1.2     # API 调用间隔
MAX_RETRIES = 3                 # API 重试次数

# 固定五类世界观
WORLDVIEW_OPTIONS = ["现代", "年代", "古代", "未来", "玄幻"]


class NovelThreeLevelAnalyzer:
    """爆款小说三层分析器：世界观 / 题材 / 场景"""

    def __init__(self) -> None:
        # 根据 LLM_PROVIDER 选择模型配置
        if LLM_PROVIDER == "volcengine":
            self.client = OpenAI(api_key=VOLCENGINE_API_KEY, base_url=VOLCENGINE_BASE_URL)
            self.model = VOLCENGINE_MODEL
            self.provider_name = "火山引擎 ARK"
        elif LLM_PROVIDER == "kimi":
            self.client = OpenAI(api_key=KIMI_API_KEY, base_url=KIMI_BASE_URL)
            self.model = KIMI_MODEL
            self.provider_name = "Kimi (Moonshot)"
        else:
            self.client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=DEEPSEEK_BASE_URL)
            self.model = DEEPSEEK_MODEL
            self.provider_name = "DeepSeek"

        print(f"🤖 使用模型：{self.provider_name} ({self.model})")

        self.output_dir = OUTPUT_DIR
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.raw_result_path = self.output_dir / "novel_analysis_raw.json"
        self.final_result_path = self.output_dir / "novel_analysis_merged.json"
        self.report_path = self.output_dir / "novel_analysis_report.html"

    # ==============================
    # 通用工具
    # ==============================
    def chat_json(self, system_prompt: str, user_prompt: str, temperature: float = 0.2) -> Dict[str, Any]:
        last_error = None
        for attempt in range(MAX_RETRIES):
            try:
                # 火山引擎 ARK 使用 /responses 接口
                if LLM_PROVIDER == "volcengine":
                    response = self.client.responses.create(
                        model=self.model,
                        instructions=system_prompt,
                        input=user_prompt,
                        temperature=temperature,
                        # ARK API 不支持 response_format，需要通过 prompt 要求输出 JSON
                    )
                    content = response.output_text or "{}"
                else:
                    # 构建请求参数（Kimi kimi-k2.5 只允许 temperature=1）
                    actual_temperature = 1.0 if LLM_PROVIDER == "kimi" else temperature
                    kwargs: Dict[str, Any] = {
                        "model": self.model,
                        "temperature": actual_temperature,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    }
                    # DeepSeek 支持 response_format，Kimi 可能不支持，做兼容处理
                    if LLM_PROVIDER != "kimi":
                        kwargs["response_format"] = {"type": "json_object"}

                    response = self.client.chat.completions.create(**kwargs)
                    content = response.choices[0].message.content or "{}"

                # 从返回内容中提取 JSON（兼容模型返回 markdown 代码块的情况）
                content = content.strip()
                if content.startswith("```"):
                    # 去除 ```json ... ``` 包裹
                    lines = content.split("\n")
                    lines = [l for l in lines if not l.strip().startswith("```")]
                    content = "\n".join(lines).strip()
                return json.loads(content)
            except Exception as exc:
                last_error = exc
                if attempt < MAX_RETRIES - 1:
                    time.sleep(2 + attempt)
                else:
                    raise last_error
        raise last_error  # type: ignore

    @staticmethod
    def clean_text(text: str) -> str:
        text = text.replace("\ufeff", "").replace("\u3000", " ")
        text = re.sub(r"\r\n?", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()

    @staticmethod
    def get_first_third_sample(text: str, max_chars: int = MAX_SAMPLE_CHARS) -> str:
        """取小说前 1/3 文本，上限 max_chars 字"""
        if not text:
            return ""
        third_len = max(1, len(text) // 3)
        first_third = text[:third_len]
        return first_third[:max_chars]

    @staticmethod
    def list_novels(novel_dir: Path) -> List[Path]:
        return sorted(
            [
                p for p in novel_dir.iterdir()
                if p.is_file() and p.suffix.lower() == ".txt" and not p.name.startswith(".")
            ],
            key=lambda x: x.name,
        )

    # ==============================
    # 断点续传
    # ==============================
    def load_existing_raw_results(self) -> List[Dict[str, Any]]:
        if self.raw_result_path.exists():
            with open(self.raw_result_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data.get("novels", [])
        return []

    def save_raw_results(self, novels: List[Dict[str, Any]]) -> None:
        payload = {
            "generated_at": datetime.now().isoformat(),
            "novel_dir": str(NOVEL_DIR),
            "model": self.model,
            "novels": novels,
        }
        with open(self.raw_result_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

    def save_final_results(self, payload: Dict[str, Any]) -> None:
        with open(self.final_result_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

    # ==============================
    # 单篇分析
    # ==============================
    def analyze_single_novel(
        self,
        file_path: Path,
        existing_genres: List[str],
        existing_scenes: List[str],
    ) -> Dict[str, Any]:
        with open(file_path, "r", encoding="utf-8") as f:
            full_text = self.clean_text(f.read())

        sample_text = self.get_first_third_sample(full_text)

        system_prompt = """你是一个小说分析助手，擅长从小说文本中识别故事的世界观、题材和场景。

你需要分析三个维度：

【世界观】只能从以下5类中选一个：
- 现代：当代社会（2000年后的现实世界）
- 年代：近现代历史时期（民国、建国初期、改革开放、80/90年代等）
- 古代：古代王朝、封建社会、历史架空
- 未来：未来科技、末世、星际、赛博朋克
- 玄幻：仙侠修真、异世大陆、魔法奇幻、神话传说、非现实世界

【题材】指故事的类型/风格方向（≤6字），例如：
- 豪门复仇、职场逆袭、甜宠恋爱、宫斗权谋、悬疑推理、民俗灵异、修仙升级、校园青春、军旅热血、乡村生活……
- 注意：题材不是世界观，"现代都市"是世界观不是题材
- 题材也不是剧情机制，"重生""穿越""系统"不是题材

【场景】指故事发生的具体场所/场域（每个≤4字），例如：
- 公司、校园、医院、皇宫、宗门、战场、农村、监狱、赌场、酒吧……
- 提供1~3个最核心的场景

输出必须是JSON格式。"""

        genres_text = "、".join(existing_genres) if existing_genres else "（暂无）"
        scenes_text = "、".join(existing_scenes[:50]) if existing_scenes else "（暂无）"

        user_prompt = f"""请阅读下面这篇小说的前1/3内容，分析其世界观、题材和场景。

小说文件名：{file_path.name}

已有题材池（如能归入请优先复用）：
{genres_text}

已有场景池（如能归入请优先复用）：
{scenes_text}

请输出 JSON：
{{
  "worldview": "现代/年代/古代/未来/玄幻（五选一）",
  "worldview_reason": "一句话解释判断依据",
  "genre": "题材标签（≤6字）",
  "genre_type": "existing 或 new",
  "genre_reason": "一句话解释",
  "scenes": ["场景1", "场景2"],
  "scenes_reason": "一句话解释"
}}

小说内容：
{sample_text}"""

        result = self.chat_json(system_prompt, user_prompt, temperature=0.1)

        # 校验和清理
        worldview = str(result.get("worldview", "")).strip()
        if worldview not in WORLDVIEW_OPTIONS:
            # 尝试模糊匹配
            for opt in WORLDVIEW_OPTIONS:
                if opt in worldview:
                    worldview = opt
                    break
            else:
                worldview = "现代"  # 兜底

        genre = str(result.get("genre", "")).strip()
        if len(genre) > 6:
            genre = genre[:6]
        genre_type = str(result.get("genre_type", "new")).strip().lower()
        if genre_type not in {"existing", "new"}:
            genre_type = "new"

        scenes = result.get("scenes", [])
        if not isinstance(scenes, list):
            scenes = []
        scenes = [str(s).strip()[:4] for s in scenes if str(s).strip()][:3]

        return {
            "file_name": file_path.name,
            "file_path": str(file_path),
            "char_count": len(full_text),
            "sample_char_count": len(sample_text),
            "worldview": worldview,
            "worldview_reason": str(result.get("worldview_reason", "")).strip(),
            "genre": genre or "未分类",
            "genre_type": genre_type,
            "genre_reason": str(result.get("genre_reason", "")).strip(),
            "scenes": scenes,
            "scenes_reason": str(result.get("scenes_reason", "")).strip(),
            "sample_preview": sample_text[:400],
        }

    # ==============================
    # 题材聚类
    # ==============================
    def merge_genres(self, genres: List[str]) -> Dict[str, Any]:
        unique_genres = sorted({g.strip() for g in genres if g.strip()})
        if not unique_genres or len(unique_genres) <= GENRE_CATEGORY_LIMIT:
            # 无需聚类
            return {
                "merged_map": {g: g for g in unique_genres},
                "merged_categories": [{"category": g, "members": [g]} for g in unique_genres],
            }

        system_prompt = """你是一个小说题材标签归并助手。
你的任务是把多个相近的题材标签合并成标准题材类别。

规则：
1. 目标是把类别总数控制在 ≤20 个
2. 标准类别名称不超过6个汉字
3. 语义相近的标签应合并（如"豪门虐恋"和"豪门复仇"可以合并为"豪门恩怨"）
4. 不能把差异过大的题材硬合并
5. 输出必须是JSON"""

        user_prompt = f"""下面是从多篇小说中初步抽取出的题材标签，请归并成不超过 {GENRE_CATEGORY_LIMIT} 个标准题材类别。

原始题材标签列表：
{json.dumps(unique_genres, ensure_ascii=False, indent=2)}

请输出 JSON：
{{
  "merged_categories": [
    {{
      "category": "标准题材名",
      "members": ["原标签1", "原标签2"]
    }}
  ]
}}"""

        result = self.chat_json(system_prompt, user_prompt, temperature=0.1)
        merged_categories = result.get("merged_categories", [])

        if not isinstance(merged_categories, list):
            merged_categories = []

        merged_map = {}
        cleaned_categories = []

        for item in merged_categories:
            if not isinstance(item, dict):
                continue
            category = str(item.get("category", "")).strip()
            members = item.get("members", [])
            if not category:
                continue
            if len(category) > 6:
                category = category[:6]
            if not isinstance(members, list):
                members = []

            member_list = []
            for member in members:
                ms = str(member).strip()
                if ms:
                    merged_map[ms] = category
                    member_list.append(ms)

            cleaned_categories.append({"category": category, "members": member_list})

        # 兜底：未被映射的标签保持原样
        for g in unique_genres:
            merged_map.setdefault(g, g)

        return {
            "merged_map": merged_map,
            "merged_categories": cleaned_categories,
        }

    # ==============================
    # 统计汇总
    # ==============================
    @staticmethod
    def build_summary(
        novels: List[Dict[str, Any]],
        genre_merged_map: Dict[str, str],
    ) -> Dict[str, Any]:
        # 世界观分布
        worldview_counter = Counter()
        # 题材分布（聚类后）
        genre_raw_counter = Counter()
        genre_merged_counter = Counter()
        # 场景库
        scene_counter = Counter()
        # 世界观 × 题材 交叉分布
        worldview_genre_cross: Dict[str, Counter] = defaultdict(Counter)
        # 世界观 → 场景
        worldview_scene_cross: Dict[str, Counter] = defaultdict(Counter)
        # 详细分类
        worldview_novels: Dict[str, List] = defaultdict(list)
        genre_novels: Dict[str, List] = defaultdict(list)

        for novel in novels:
            wv = novel.get("worldview", "现代")
            raw_genre = novel.get("genre", "未分类")
            merged_genre = genre_merged_map.get(raw_genre, raw_genre)
            novel["merged_genre"] = merged_genre
            scenes = novel.get("scenes", [])

            worldview_counter[wv] += 1
            genre_raw_counter[raw_genre] += 1
            genre_merged_counter[merged_genre] += 1
            worldview_genre_cross[wv][merged_genre] += 1

            for scene in scenes:
                scene_counter[scene] += 1
                worldview_scene_cross[wv][scene] += 1

            novel_brief = {
                "file_name": novel["file_name"],
                "worldview": wv,
                "genre": raw_genre,
                "merged_genre": merged_genre,
                "scenes": scenes,
            }
            worldview_novels[wv].append(novel_brief)
            genre_novels[merged_genre].append(novel_brief)

        # 世界观 → 题材映射表
        worldview_genre_mapping = {}
        for wv in WORLDVIEW_OPTIONS:
            genre_counts = worldview_genre_cross.get(wv, Counter())
            # 按数量降序排列
            sorted_genres = [g for g, _ in genre_counts.most_common()]
            worldview_genre_mapping[wv] = sorted_genres

        # 世界观 → 场景映射表
        worldview_scene_mapping = {}
        for wv in WORLDVIEW_OPTIONS:
            scene_counts = worldview_scene_cross.get(wv, Counter())
            sorted_scenes = [s for s, _ in scene_counts.most_common()]
            worldview_scene_mapping[wv] = sorted_scenes

        return {
            "worldview_distribution": dict(worldview_counter.most_common()),
            "genre_raw_distribution": dict(genre_raw_counter.most_common()),
            "genre_merged_distribution": dict(genre_merged_counter.most_common()),
            "scene_distribution": dict(scene_counter.most_common()),
            "worldview_genre_cross": {
                wv: dict(counts.most_common())
                for wv, counts in worldview_genre_cross.items()
            },
            "worldview_genre_mapping": worldview_genre_mapping,
            "worldview_scene_mapping": worldview_scene_mapping,
            "worldview_details": {
                wv: sorted(novels_list, key=lambda x: x["file_name"])
                for wv, novels_list in worldview_novels.items()
            },
            "genre_details": {
                g: sorted(novels_list, key=lambda x: x["file_name"])
                for g, novels_list in genre_novels.items()
            },
            "scene_library": [s for s, _ in scene_counter.most_common()],
        }

    # ==============================
    # HTML 可视化报告
    # ==============================
    def generate_html_report(self, payload: Dict[str, Any]) -> None:
        summary = payload["summary"]
        wv_dist = summary["worldview_distribution"]
        genre_dist = summary["genre_merged_distribution"]
        scene_dist = summary["scene_distribution"]
        wv_genre_cross = summary["worldview_genre_cross"]
        wv_genre_mapping = summary["worldview_genre_mapping"]
        scene_library = summary["scene_library"]
        worldview_details = summary.get("worldview_details", {})
        genre_details = summary.get("genre_details", {})

        # 图表数据
        wv_pie_data = [{"name": k, "value": v} for k, v in wv_dist.items()]
        genre_bar_cats = list(genre_dist.keys())
        genre_bar_vals = list(genre_dist.values())
        scene_bar_cats = [s for s, _ in list(scene_dist.items())[:30]]
        scene_bar_vals = [scene_dist[s] for s in scene_bar_cats]

        # 桑基图数据（世界观 → 题材）
        sankey_nodes = []
        sankey_links = []
        seen_nodes = set()
        for wv in WORLDVIEW_OPTIONS:
            if wv not in seen_nodes:
                sankey_nodes.append({"name": wv})
                seen_nodes.add(wv)
        for wv, genres in wv_genre_cross.items():
            for genre, count in genres.items():
                genre_label = f"{genre}"
                if genre_label not in seen_nodes:
                    sankey_nodes.append({"name": genre_label})
                    seen_nodes.add(genre_label)
                sankey_links.append({"source": wv, "target": genre_label, "value": count})

        # 热力图数据（世界观 × 题材）
        all_genres_sorted = genre_bar_cats
        heatmap_data = []
        for gi, genre in enumerate(all_genres_sorted):
            for wi, wv in enumerate(WORLDVIEW_OPTIONS):
                count = wv_genre_cross.get(wv, {}).get(genre, 0)
                if count > 0:
                    heatmap_data.append([wi, gi, count])

        # 世界观详情卡片
        wv_cards_html = []
        for wv in WORLDVIEW_OPTIONS:
            genres_in_wv = wv_genre_mapping.get(wv, [])
            novels_in_wv = worldview_details.get(wv, [])
            genre_tags = "".join(
                f'<span class="tag">{g}</span>' for g in genres_in_wv[:10]
            )
            novel_items = "".join(
                f'<li><span class="novel-name">{n["file_name"]}</span>'
                f'<span class="novel-meta">{n["merged_genre"]} · {", ".join(n["scenes"])}</span></li>'
                for n in novels_in_wv[:15]
            )
            more_text = f'<li class="more-hint">...共 {len(novels_in_wv)} 篇</li>' if len(novels_in_wv) > 15 else ""
            wv_cards_html.append(f"""
            <section class="category-card">
                <div class="category-head">
                    <h3>{wv}</h3>
                    <span>{len(novels_in_wv)} 篇</span>
                </div>
                <div class="tag-area">{genre_tags}</div>
                <ul class="novel-list">{novel_items}{more_text}</ul>
            </section>
            """)

        # 题材详情卡片
        genre_cards_html = []
        for genre in genre_bar_cats[:20]:
            novels_in_genre = genre_details.get(genre, [])
            novel_items = "".join(
                f'<li><span class="novel-name">{n["file_name"]}</span>'
                f'<span class="novel-meta">{n["worldview"]} · {", ".join(n["scenes"])}</span></li>'
                for n in novels_in_genre[:10]
            )
            more_text = f'<li class="more-hint">...共 {len(novels_in_genre)} 篇</li>' if len(novels_in_genre) > 10 else ""
            genre_cards_html.append(f"""
            <section class="category-card">
                <div class="category-head">
                    <h3>{genre}</h3>
                    <span>{len(novels_in_genre)} 篇</span>
                </div>
                <ul class="novel-list">{novel_items}{more_text}</ul>
            </section>
            """)

        # 世界观→题材映射表 HTML
        mapping_rows = []
        for wv in WORLDVIEW_OPTIONS:
            genres = wv_genre_mapping.get(wv, [])
            tags = "".join(f'<span class="tag">{g}</span>' for g in genres)
            mapping_rows.append(f'<tr><td class="wv-cell">{wv}</td><td>{tags if tags else "—"}</td></tr>')
        mapping_table_html = f"""
        <table class="mapping-table">
            <thead><tr><th>世界观</th><th>可用题材</th></tr></thead>
            <tbody>{"".join(mapping_rows)}</tbody>
        </table>
        """

        html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>爆款小说三层分析报告</title>
  <script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Segoe UI", sans-serif;
      background: linear-gradient(135deg, #081120 0%, #0d1b2a 55%, #101d33 100%);
      color: #eef4ff;
    }}
    .container {{ max-width: 1500px; margin: 0 auto; padding: 32px 24px 60px; }}
    .hero {{
      padding: 28px 32px;
      border: 1px solid rgba(255,255,255,0.12);
      background: rgba(255,255,255,0.06);
      backdrop-filter: blur(12px);
      border-radius: 24px;
      box-shadow: 0 20px 50px rgba(0,0,0,0.28);
    }}
    .hero h1 {{ margin: 0 0 12px; font-size: 32px; }}
    .hero p {{ margin: 8px 0; color: #bfd3ff; line-height: 1.7; }}
    .stats {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
      gap: 14px;
      margin-top: 20px;
    }}
    .stat-card {{
      background: rgba(16, 34, 61, 0.88);
      border: 1px solid rgba(136, 181, 255, 0.18);
      border-radius: 16px;
      padding: 16px 18px;
    }}
    .stat-card .label {{ font-size: 13px; color: #94b7ff; margin-bottom: 8px; }}
    .stat-card .value {{ font-size: 26px; font-weight: 700; color: #fff; }}
    .charts {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(420px, 1fr));
      gap: 18px;
      margin-top: 22px;
    }}
    .panel {{
      margin-top: 22px;
      border: 1px solid rgba(255,255,255,0.12);
      background: rgba(255,255,255,0.05);
      backdrop-filter: blur(10px);
      border-radius: 24px;
      padding: 20px;
      box-shadow: 0 14px 40px rgba(0,0,0,0.25);
    }}
    .chart-box {{ height: 420px; }}
    .chart-box-tall {{ height: 520px; }}
    .chart-box-wide {{ height: 480px; }}
    .section-title {{ margin: 8px 8px 16px; font-size: 20px; color: #fff; }}
    .category-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
      gap: 16px;
    }}
    .category-card {{
      background: rgba(11, 24, 46, 0.88);
      border: 1px solid rgba(130, 176, 255, 0.16);
      border-radius: 16px;
      padding: 16px;
    }}
    .category-head {{
      display: flex; align-items: center; justify-content: space-between;
      border-bottom: 1px solid rgba(255,255,255,0.08);
      padding-bottom: 12px; margin-bottom: 10px;
    }}
    .category-head h3 {{ margin: 0; font-size: 18px; color: #fff; }}
    .category-head span {{ color: #8fdcff; font-weight: 700; }}
    .tag-area {{ margin-bottom: 10px; display: flex; flex-wrap: wrap; gap: 6px; }}
    .tag {{
      display: inline-block; padding: 3px 10px; border-radius: 20px;
      background: rgba(0,212,255,0.15); color: #7cd4ff; font-size: 12px;
      border: 1px solid rgba(0,212,255,0.3);
    }}
    .novel-list {{ list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 8px; }}
    .novel-list li {{ padding: 8px 10px; border-radius: 10px; background: rgba(255,255,255,0.04); }}
    .novel-name {{ font-size: 13px; color: #fff; display: block; margin-bottom: 3px; word-break: break-all; }}
    .novel-meta {{ font-size: 11px; color: #9bb8e8; }}
    .more-hint {{ font-size: 12px; color: #6a8cc0; font-style: italic; padding: 4px 10px !important; }}
    .mapping-table {{
      width: 100%; border-collapse: collapse; margin-top: 10px;
    }}
    .mapping-table th, .mapping-table td {{
      padding: 12px 14px; text-align: left;
      border-bottom: 1px solid rgba(255,255,255,0.08);
    }}
    .mapping-table th {{ color: #94b7ff; font-size: 13px; font-weight: 600; }}
    .mapping-table td {{ font-size: 13px; }}
    .wv-cell {{ font-weight: 700; color: #8fdcff; min-width: 60px; }}
    .footer-note {{ margin-top: 20px; color: #97aedf; font-size: 13px; line-height: 1.8; }}
  </style>
</head>
<body>
  <div class="container">
    <section class="hero">
      <h1>📚 爆款小说三层分析报告</h1>
      <p>基于每篇小说前1/3文本抽样，由 DeepSeek 自动分析世界观、题材和场景三个维度。</p>
      <p>报告生成时间：{payload["generated_at"]} &nbsp;|&nbsp; 模型：{payload["model"]}</p>
      <div class="stats">
        <div class="stat-card">
          <div class="label">小说总数</div>
          <div class="value">{payload["novel_count"]}</div>
        </div>
        <div class="stat-card">
          <div class="label">世界观类别</div>
          <div class="value">{len(wv_dist)}</div>
        </div>
        <div class="stat-card">
          <div class="label">题材类别</div>
          <div class="value">{len(genre_dist)}</div>
        </div>
        <div class="stat-card">
          <div class="label">场景种类</div>
          <div class="value">{len(scene_library)}</div>
        </div>
      </div>
    </section>

    <!-- 图表区域 -->
    <section class="charts">
      <div class="panel">
        <h2 class="section-title">🌍 世界观分布</h2>
        <div id="wvPieChart" class="chart-box"></div>
      </div>
      <div class="panel">
        <h2 class="section-title">📊 题材分布（聚类后）</h2>
        <div id="genreBarChart" class="chart-box"></div>
      </div>
    </section>

    <section class="charts">
      <div class="panel">
        <h2 class="section-title">🏠 场景库 TOP30</h2>
        <div id="sceneBarChart" class="chart-box"></div>
      </div>
      <div class="panel">
        <h2 class="section-title">🔗 世界观 → 题材 桑基图</h2>
        <div id="sankeyChart" class="chart-box-tall"></div>
      </div>
    </section>

    <section class="panel">
      <h2 class="section-title">🗺️ 世界观 × 题材 热力图</h2>
      <div id="heatmapChart" class="chart-box-wide"></div>
    </section>

    <!-- 世界观→题材映射表 -->
    <section class="panel">
      <h2 class="section-title">📋 世界观 → 可用题材映射表</h2>
      {mapping_table_html}
      <div class="footer-note">此映射表基于实际小说数据统计，可直接用于前端「世界观→题材」联动过滤。</div>
    </section>

    <!-- 世界观详情卡片 -->
    <section class="panel">
      <h2 class="section-title">🌐 世界观分类详情</h2>
      <div class="category-grid">{''.join(wv_cards_html)}</div>
    </section>

    <!-- 题材详情卡片 -->
    <section class="panel">
      <h2 class="section-title">🎭 题材分类详情</h2>
      <div class="category-grid">{''.join(genre_cards_html)}</div>
    </section>
  </div>

  <script>
    const wvPieData = {json.dumps(wv_pie_data, ensure_ascii=False)};
    const genreBarCats = {json.dumps(genre_bar_cats, ensure_ascii=False)};
    const genreBarVals = {json.dumps(genre_bar_vals, ensure_ascii=False)};
    const sceneBarCats = {json.dumps(scene_bar_cats, ensure_ascii=False)};
    const sceneBarVals = {json.dumps(scene_bar_vals, ensure_ascii=False)};
    const sankeyNodes = {json.dumps(sankey_nodes, ensure_ascii=False)};
    const sankeyLinks = {json.dumps(sankey_links, ensure_ascii=False)};
    const heatmapData = {json.dumps(heatmap_data, ensure_ascii=False)};
    const worldviewOptions = {json.dumps(WORLDVIEW_OPTIONS, ensure_ascii=False)};
    const allGenresSorted = {json.dumps(all_genres_sorted, ensure_ascii=False)};

    // 世界观饼图
    const wvPie = echarts.init(document.getElementById('wvPieChart'));
    wvPie.setOption({{
      backgroundColor: 'transparent',
      tooltip: {{ trigger: 'item' }},
      legend: {{ bottom: 0, textStyle: {{ color: '#dbe7ff' }} }},
      series: [{{
        name: '世界观', type: 'pie', radius: ['42%', '70%'], center: ['50%', '45%'],
        label: {{ color: '#fff', formatter: '{{b}}\\n{{d}}%' }},
        labelLine: {{ lineStyle: {{ color: 'rgba(255,255,255,0.45)' }} }},
        data: wvPieData
      }}]
    }});

    // 题材柱状图
    const genreBar = echarts.init(document.getElementById('genreBarChart'));
    genreBar.setOption({{
      backgroundColor: 'transparent',
      tooltip: {{ trigger: 'axis', axisPointer: {{ type: 'shadow' }} }},
      grid: {{ left: 100, right: 30, top: 20, bottom: 30 }},
      xAxis: {{ type: 'value', axisLabel: {{ color: '#dbe7ff' }}, splitLine: {{ lineStyle: {{ color: 'rgba(255,255,255,0.08)' }} }} }},
      yAxis: {{ type: 'category', data: genreBarCats.slice().reverse(), axisLabel: {{ color: '#dbe7ff', fontSize: 11 }} }},
      series: [{{
        type: 'bar', data: genreBarVals.slice().reverse(), barWidth: 18,
        itemStyle: {{ borderRadius: [0,6,6,0], color: new echarts.graphic.LinearGradient(1,0,0,0,[{{offset:0,color:'#7c5cff'}},{{offset:1,color:'#37c8ff'}}]) }},
        label: {{ show: true, position: 'right', color: '#fff', fontSize: 11 }}
      }}]
    }});

    // 场景柱状图
    const sceneBar = echarts.init(document.getElementById('sceneBarChart'));
    sceneBar.setOption({{
      backgroundColor: 'transparent',
      tooltip: {{ trigger: 'axis', axisPointer: {{ type: 'shadow' }} }},
      grid: {{ left: 80, right: 30, top: 20, bottom: 30 }},
      xAxis: {{ type: 'value', axisLabel: {{ color: '#dbe7ff' }}, splitLine: {{ lineStyle: {{ color: 'rgba(255,255,255,0.08)' }} }} }},
      yAxis: {{ type: 'category', data: sceneBarCats.slice().reverse(), axisLabel: {{ color: '#dbe7ff', fontSize: 11 }} }},
      series: [{{
        type: 'bar', data: sceneBarVals.slice().reverse(), barWidth: 16,
        itemStyle: {{ borderRadius: [0,6,6,0], color: new echarts.graphic.LinearGradient(1,0,0,0,[{{offset:0,color:'#ff6e7f'}},{{offset:1,color:'#bfe9ff'}}]) }},
        label: {{ show: true, position: 'right', color: '#fff', fontSize: 11 }}
      }}]
    }});

    // 桑基图
    const sankey = echarts.init(document.getElementById('sankeyChart'));
    sankey.setOption({{
      backgroundColor: 'transparent',
      tooltip: {{ trigger: 'item' }},
      series: [{{
        type: 'sankey', layout: 'none', emphasis: {{ focus: 'adjacency' }},
        nodeAlign: 'left', nodeGap: 14, nodeWidth: 20,
        data: sankeyNodes, links: sankeyLinks,
        label: {{ color: '#fff', fontSize: 12 }},
        lineStyle: {{ color: 'gradient', opacity: 0.35, curveness: 0.5 }},
        itemStyle: {{ borderWidth: 1, borderColor: '#333' }}
      }}]
    }});

    // 热力图
    const heatmap = echarts.init(document.getElementById('heatmapChart'));
    const hmMax = Math.max(...heatmapData.map(d => d[2]), 1);
    heatmap.setOption({{
      backgroundColor: 'transparent',
      tooltip: {{ position: 'top', formatter: p => worldviewOptions[p.data[0]] + ' × ' + allGenresSorted[p.data[1]] + ': ' + p.data[2] + '篇' }},
      grid: {{ left: 100, right: 40, top: 20, bottom: 60 }},
      xAxis: {{ type: 'category', data: worldviewOptions, axisLabel: {{ color: '#dbe7ff' }}, splitArea: {{ show: true, areaStyle: {{ color: ['rgba(255,255,255,0.02)','rgba(255,255,255,0.04)'] }} }} }},
      yAxis: {{ type: 'category', data: allGenresSorted, axisLabel: {{ color: '#dbe7ff', fontSize: 11 }}, splitArea: {{ show: true }} }},
      visualMap: {{ min: 0, max: hmMax, calculable: true, orient: 'horizontal', left: 'center', bottom: 0, textStyle: {{ color: '#dbe7ff' }}, inRange: {{ color: ['#0d1b2a','#1a4a7a','#37c8ff','#7c5cff','#ff006e'] }} }},
      series: [{{
        type: 'heatmap', data: heatmapData,
        label: {{ show: true, color: '#fff', fontSize: 11 }},
        itemStyle: {{ borderColor: '#0d1b2a', borderWidth: 2 }}
      }}]
    }});

    window.addEventListener('resize', () => {{
      wvPie.resize(); genreBar.resize(); sceneBar.resize(); sankey.resize(); heatmap.resize();
    }});
  </script>
</body>
</html>"""

        with open(self.report_path, "w", encoding="utf-8") as f:
            f.write(html)

    # ==============================
    # 主流程
    # ==============================
    def run(self) -> None:
        if not NOVEL_DIR.exists():
            raise FileNotFoundError(f"小说目录不存在：{NOVEL_DIR}")

        novel_files = self.list_novels(NOVEL_DIR)
        if not novel_files:
            raise FileNotFoundError(f"小说目录中未找到 txt 文件：{NOVEL_DIR}")

        # 限制最多分析的小说数量
        total_available = len(novel_files)
        if MAX_NOVELS > 0 and len(novel_files) > MAX_NOVELS:
            novel_files = novel_files[:MAX_NOVELS]
            print(f"📌 小说库共 {total_available} 篇，根据 MAX_NOVELS={MAX_NOVELS} 限制，只分析前 {MAX_NOVELS} 篇。")

        existing_results = self.load_existing_raw_results()
        processed_names = {item["file_name"] for item in existing_results if item.get("file_name")}
        novels = list(existing_results)

        # 构建已有题材池和场景池
        existing_genres = []
        existing_scenes = []
        seen_genres = set()
        seen_scenes = set()
        for item in novels:
            genre = item.get("genre", "").strip()
            if genre and genre not in seen_genres:
                seen_genres.add(genre)
                existing_genres.append(genre)
            for scene in item.get("scenes", []):
                s = str(scene).strip()
                if s and s not in seen_scenes:
                    seen_scenes.add(s)
                    existing_scenes.append(s)

        pending_files = [p for p in novel_files if p.name not in processed_names]

        print(f"检测到小说 {len(novel_files)} 篇，已缓存 {len(existing_results)} 篇，待分析 {len(pending_files)} 篇。")
        print(f"输出目录：{self.output_dir}")

        for file_path in tqdm(pending_files, desc="分析小说（世界观/题材/场景）"):
            try:
                item = self.analyze_single_novel(file_path, existing_genres, existing_scenes)
                novels.append(item)

                # 更新池
                genre = item.get("genre", "").strip()
                if genre and genre not in seen_genres:
                    seen_genres.add(genre)
                    existing_genres.append(genre)
                for scene in item.get("scenes", []):
                    s = str(scene).strip()
                    if s and s not in seen_scenes:
                        seen_scenes.add(s)
                        existing_scenes.append(s)

                self.save_raw_results(novels)
            except Exception as e:
                print(f"\n⚠ 分析失败：{file_path.name}，错误：{e}")

            time.sleep(REQUEST_SLEEP_SECONDS)

        # 题材聚类
        print("\n正在对题材标签进行聚类归并...")
        raw_genres = [item.get("genre", "") for item in novels if item.get("genre")]
        genre_merge_result = self.merge_genres(raw_genres)

        # 统计汇总
        print("正在生成统计汇总...")
        summary = self.build_summary(novels, genre_merge_result["merged_map"])

        payload = {
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "novel_dir": str(NOVEL_DIR),
            "output_dir": str(self.output_dir),
            "model": self.model,
            "novel_count": len(novels),
            "genre_category_limit": GENRE_CATEGORY_LIMIT,
            "genre_merged_categories": genre_merge_result["merged_categories"],
            "summary": summary,
            "novels": novels,
        }

        self.save_final_results(payload)

        print("正在生成可视化报告...")
        self.generate_html_report(payload)

        print(f"\n✅ 分析完成！")
        print(f"   原始结果：{self.raw_result_path}")
        print(f"   归并结果：{self.final_result_path}")
        print(f"   可视化报告：{self.report_path}")
        print(f"\n📊 统计概览：")
        print(f"   小说总数：{len(novels)}")
        print(f"   世界观分布：{summary['worldview_distribution']}")
        print(f"   题材类别数：{len(summary['genre_merged_distribution'])}")
        print(f"   场景种类数：{len(summary['scene_library'])}")
        print(f"\n🗺️ 世界观→题材映射：")
        for wv, genres in summary['worldview_genre_mapping'].items():
            print(f"   {wv} → {', '.join(genres)}")


if __name__ == "__main__":
    analyzer = NovelThreeLevelAnalyzer()
    analyzer.run()
