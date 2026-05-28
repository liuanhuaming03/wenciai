"""
核心梗匹配引擎
从 hook_tags.json 素材库中匹配最合适的核心梗标签
"""

import json
import os
from pathlib import Path


class HookMatcher:
    """核心梗匹配器：基于 hook_tags.json 进行多层级匹配"""

    def __init__(self, hook_tags_path: str = None):
        if hook_tags_path is None:
            # 默认路径：backend/data/hook_tags.json
            hook_tags_path = str(
                Path(__file__).resolve().parent.parent.parent / "data" / "hook_tags.json"
            )

        self.hook_tags_path = hook_tags_path
        self.entries = []  # 原始列表
        self.tag_index = {}  # tag -> entry
        self.alias_index = {}  # alias -> entry
        self.category_index = {}  # category -> [entry, ...]
        self._load()

    def _load(self):
        """加载并构建索引"""
        if not os.path.exists(self.hook_tags_path):
            try:
                print(f"  [HookMatcher] 警告：找不到核心梗素材库 {self.hook_tags_path}", flush=True)
            except OSError:
                pass
            return

        with open(self.hook_tags_path, "r", encoding="utf-8") as f:
            self.entries = json.load(f)

        for entry in self.entries:
            tag = entry.get("tag", "").strip()
            category = entry.get("category", "").strip()
            aliases = entry.get("aliases", [])

            if tag:
                self.tag_index[tag] = entry

            for alias in aliases:
                alias = alias.strip()
                if alias:
                    # alias 可能重复映射到多个 entry，保留第一个
                    if alias not in self.alias_index:
                        self.alias_index[alias] = entry

            if category:
                if category not in self.category_index:
                    self.category_index[category] = []
                self.category_index[category].append(entry)

        try:
            print(f"  [HookMatcher] 已加载 {len(self.entries)} 个核心梗标签，"
                  f"tag 索引 {len(self.tag_index)} 条，alias 索引 {len(self.alias_index)} 条，"
                  f"分类 {len(self.category_index)} 个", flush=True)
        except OSError:
            pass

    def match_single(self, keyword: str) -> list[dict]:
        """
        对单个关键词进行多层匹配，返回匹配到的 entry 列表（按优先级排序）。

        匹配优先级：
        1. tag 精确匹配
        2. alias 精确匹配
        3. keyword 包含在 tag 中，或 tag 包含在 keyword 中
        4. keyword 包含在 alias 中，或 alias 包含在 keyword 中
        5. keyword 出现在 description 中
        """
        keyword = keyword.strip()
        if not keyword:
            return []

        results = []
        seen_tags = set()

        # 层级 1: tag 精确匹配
        if keyword in self.tag_index:
            entry = self.tag_index[keyword]
            results.append({**entry, "_match_level": 1, "_match_type": "tag精确"})
            seen_tags.add(entry["tag"])

        # 层级 2: alias 精确匹配
        if keyword in self.alias_index:
            entry = self.alias_index[keyword]
            if entry["tag"] not in seen_tags:
                results.append({**entry, "_match_level": 2, "_match_type": "alias精确"})
                seen_tags.add(entry["tag"])

        # 层级 3: 包含匹配（tag）
        for tag, entry in self.tag_index.items():
            if entry["tag"] in seen_tags:
                continue
            if len(keyword) >= 2 and (keyword in tag or tag in keyword):
                results.append({**entry, "_match_level": 3, "_match_type": "tag包含"})
                seen_tags.add(entry["tag"])

        # 层级 4: 包含匹配（alias）
        for alias, entry in self.alias_index.items():
            if entry["tag"] in seen_tags:
                continue
            if len(keyword) >= 2 and (keyword in alias or alias in keyword):
                results.append({**entry, "_match_level": 4, "_match_type": "alias包含"})
                seen_tags.add(entry["tag"])

        # 层级 5: description 关键词匹配
        if len(keyword) >= 2:
            for entry in self.entries:
                if entry["tag"] in seen_tags:
                    continue
                desc = entry.get("description", "")
                if keyword in desc:
                    results.append({**entry, "_match_level": 5, "_match_type": "描述包含"})
                    seen_tags.add(entry["tag"])

        return results

    def match_keywords(self, candidates: list[str], top_k: int = 8) -> list[dict]:
        """
        对多个候选关键词进行匹配，去重并返回 top_k 个最佳匹配。

        返回格式：
        [
            {
                "tag": "追妻火葬场",
                "category": "感情梗",
                "aliases": [...],
                "description": "...",
                "_match_level": 1,
                "_match_type": "tag精确",
                "_matched_by": "追妻火葬场"  # 被哪个候选词匹配到
            },
            ...
        ]
        """
        all_matches = []
        seen_tags = set()

        for keyword in candidates:
            keyword = keyword.strip()
            if not keyword:
                continue

            matches = self.match_single(keyword)
            for m in matches:
                if m["tag"] not in seen_tags:
                    m["_matched_by"] = keyword
                    all_matches.append(m)
                    seen_tags.add(m["tag"])

        # 按匹配层级排序（层级小的优先）
        all_matches.sort(key=lambda x: x.get("_match_level", 99))

        return all_matches[:top_k]

    def match_by_context(
        self,
        story_summary: dict | str,
        environment: str = "",
        genre: str = "",
        worldview: str = "",
        existing_hooks: list[str] = None,
        top_k: int = 8,
    ) -> list[str]:
        """
        基于故事上下文生成用于 LLM 语义匹配的 prompt。
        返回所有 tag 列表供 LLM 选择（调用方负责实际调用 LLM）。

        本方法只负责构建 prompt，不直接调用 LLM。
        """
        # 构建 tag 列表字符串（按 category 分组）
        tag_groups = {}
        for entry in self.entries:
            cat = entry.get("category", "未分类")
            if cat not in tag_groups:
                tag_groups[cat] = []
            tag_groups[cat].append(entry["tag"])

        tag_list_text = ""
        for cat, tags in tag_groups.items():
            tag_list_text += f"\n【{cat}】：{', '.join(tags)}"

        # 构建故事摘要
        if isinstance(story_summary, dict):
            summary_text = json.dumps(story_summary, ensure_ascii=False, indent=2)
        else:
            summary_text = str(story_summary)

        existing_text = ""
        if existing_hooks:
            existing_text = f"\nLLM 已生成的候选核心梗（仅供参考）：{', '.join(existing_hooks)}"

        prompt = f"""你是一个爆款小说核心梗标签匹配专家。

请根据以下故事信息，从给定的标签库中选出 {top_k} 个最匹配的核心梗标签。

【故事世界观】：{worldview}
【故事题材】：{genre}
【故事环境】：{environment}
【故事摘要】：
{summary_text}
{existing_text}

【可选标签库】（按分类列出）：
{tag_list_text}

请严格输出 JSON 数组，每个元素是一个标签名（字符串），从上面的标签库中选择。
只输出 JSON 数组，不要有任何解释文字。

示例输出：["追妻火葬场", "重生复仇", "豪门恩怨", "打脸虐渣", "清醒女主"]"""

        return prompt

    def get_all_tags(self) -> list[str]:
        """返回所有 tag 列表"""
        return [e["tag"] for e in self.entries]

    def get_tags_by_category(self, category: str) -> list[str]:
        """返回指定分类下的所有 tag"""
        entries = self.category_index.get(category, [])
        return [e["tag"] for e in entries]

    def get_categories(self) -> list[str]:
        """返回所有分类"""
        return list(self.category_index.keys())

    def get_entry_by_tag(self, tag: str) -> dict | None:
        """根据 tag 获取完整 entry"""
        return self.tag_index.get(tag)

    def validate_tags(self, tags: list[str]) -> tuple[list[str], list[str]]:
        """
        验证标签列表，返回 (有效标签, 无效标签)
        """
        valid = []
        invalid = []
        for tag in tags:
            tag = tag.strip()
            if tag in self.tag_index:
                valid.append(tag)
            else:
                invalid.append(tag)
        return valid, invalid
