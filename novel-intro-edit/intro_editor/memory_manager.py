"""记忆管理模块 — 技能库和案例库的只读/写入操作（不含学习进度管理）"""
import json
import os
import time

# 技能文件路径（相对于本模块目录）
_MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
SKILLS_DIR = os.path.join(_MODULE_DIR, "skills")
EXAMPLES_FILE = os.path.join(_MODULE_DIR, "examples.json")


def _ensure_dirs():
    os.makedirs(SKILLS_DIR, exist_ok=True)


def _load_json(filepath: str, default=None):
    if os.path.exists(filepath):
        with open(filepath, "r", encoding="utf-8") as f:
            return json.load(f)
    return default if default is not None else []


def _save_json(filepath: str, data):
    _ensure_dirs()
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ============================================================
# 技能类型 → 文件名映射
# ============================================================

SKILL_TYPE_FILES = {
    "first_sentence": os.path.join(SKILLS_DIR, "first_sentence.json"),
    "structure": os.path.join(SKILLS_DIR, "structure.json"),
    "sentence_rewrite": os.path.join(SKILLS_DIR, "sentence_rewrite.json"),
}


def load_skills(skill_type: str) -> list[dict]:
    filepath = SKILL_TYPE_FILES.get(skill_type)
    if not filepath:
        raise ValueError(f"未知的技能类型: {skill_type}")
    return _load_json(filepath, [])


def save_skills(skill_type: str, skills: list[dict]):
    filepath = SKILL_TYPE_FILES.get(skill_type)
    if not filepath:
        raise ValueError(f"未知的技能类型: {skill_type}")
    _save_json(filepath, skills)


def get_all_skills() -> dict[str, list[dict]]:
    return {
        "first_sentence": load_skills("first_sentence"),
        "structure": load_skills("structure"),
        "sentence_rewrite": load_skills("sentence_rewrite"),
    }


def get_skills_detail_text(skill_type: str) -> str:
    """获取技能详细文本（用于编辑执行 Prompt）"""
    skills = load_skills(skill_type)
    if not skills:
        return "（暂无技能，请先进行学习）"

    parts = []
    for i, s in enumerate(skills, 1):
        name = s.get("name", "未命名")
        desc = s.get("description", "")
        part = f"### 方法{i}: {name}\n{desc}\n"

        if "pattern" in s:
            patterns = _normalize_patterns(s["pattern"])
            if len(patterns) == 1:
                part += f"模式: {patterns[0]}\n"
            elif len(patterns) > 1:
                part += "模式:\n" + "\n".join(f"  - {p}" for p in patterns) + "\n"
        if "rules" in s:
            part += "规则:\n" + "\n".join(f"  - {r}" for r in s["rules"]) + "\n"
        if "examples" in s and isinstance(s["examples"], list):
            if isinstance(s["examples"][0], str):
                part += "案例:\n" + "\n".join(f"  - {e}" for e in s["examples"][:3]) + "\n"
        if "before_after" in s:
            for ba in s["before_after"][:2]:
                part += f"  改前: {ba.get('before', '')}\n  改后: {ba.get('after', '')}\n"

        parts.append(part)

    return "\n".join(parts)


def _normalize_patterns(pattern_value) -> list[str]:
    if not pattern_value:
        return []
    if isinstance(pattern_value, list):
        return [p for p in pattern_value if p and str(p).strip()]
    if isinstance(pattern_value, str):
        lines = [l.strip() for l in pattern_value.split("\n") if l.strip()]
        return lines if lines else [pattern_value.strip()]
    return []


# ============================================================
# 案例管理
# ============================================================

def load_examples() -> list[dict]:
    return _load_json(EXAMPLES_FILE, [])


def get_examples_text(n: int = 3) -> str:
    """获取案例文本（用于编辑执行 Prompt 的 few-shot）"""
    examples = load_examples()
    if not examples:
        return "（暂无案例）"

    selected = examples[-n:]
    parts = []
    for i, ex in enumerate(selected, 1):
        book_name = ex.get("metadata", {}).get("book_name", "未知")
        parts.append(
            f"### 案例{i}: 《{book_name}》\n"
            f"原文:\n{ex['original'][:300]}\n\n"
            f"修改后:\n{ex['edited'][:300]}"
        )

    return "\n\n".join(parts)
