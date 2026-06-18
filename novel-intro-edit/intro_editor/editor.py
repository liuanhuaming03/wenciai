"""编辑执行模块 — 三步管道: 第一句生成 → 结构编排 → 逐句润色"""
import re
import traceback
from . import llm_client, memory_manager, prompts


def _clean_dialogue_newlines(text: str) -> str:
    """Remove newlines that split a closing quote from its preceding punctuation.

    LLM 有时会在对话引号内的句号后错误换行，产生 「？\\n"」 或 「。\\n」」，
    此函数将这些错误换行合并回同一行。
    """
    if not text:
        return text
    # 句号/问号/感叹号 + 换行 + 右引号 → 去掉换行
    text = re.sub(r'([。？！])\n(["」』”])', r'\1\2', text)
    return text


def generate_first_sentences(original_text: str, metadata: dict = None) -> list[dict]:
    """
    Step 1: 生成3个候选第一句话

    Args:
        original_text: 原始导语文本
        metadata: 小说元信息

    Returns:
        3个候选第一句 [{"sentence": ..., "method_used": ..., "reason": ...}]
    """
    skills_text = memory_manager.get_skills_detail_text("first_sentence")
    examples_text = memory_manager.get_examples_text(3)
    metadata_text = _format_metadata(metadata) if metadata else "（无额外信息）"

    messages = [
        {"role": "system", "content": "你是一位顶级网文编辑。请严格按照JSON格式输出。"},
        {"role": "user", "content": prompts.EDIT_FIRST_SENTENCE.format(
            skills_text=skills_text,
            examples_text=examples_text,
            original_text=original_text,
            metadata_text=metadata_text,
        )},
    ]

    try:
        result = llm_client.chat_json(messages, temperature=0.7, max_tokens=2048)
        if isinstance(result, dict):
            result = [result]
        return result
    except Exception as e:
        print(f"[ERROR] 第一句生成失败: {e}")
        traceback.print_exc()
        return [{"sentence": "（生成失败，请重试）", "method_used": "N/A", "reason": str(e)}]


def restructure_intro(original_text: str, first_sentence: str, metadata: dict = None) -> dict:
    """
    Step 2: 基于选定的第一句话，重新编排导语结构
    """
    skills_text = memory_manager.get_skills_detail_text("structure")
    examples_text = memory_manager.get_examples_text(2)
    metadata_text = _format_metadata(metadata) if metadata else "（无额外信息）"

    messages = [
        {"role": "system", "content": "你是一位顶级网文编辑，擅长编排爆款导语结构。请严格按照JSON格式输出。"},
        {"role": "user", "content": prompts.EDIT_STRUCTURE.format(
            skills_text=skills_text,
            examples_text=examples_text,
            first_sentence=first_sentence,
            original_text=original_text,
            metadata_text=metadata_text,
        )},
    ]

    try:
        result = llm_client.chat_json(messages, temperature=0.7, max_tokens=2048)
        if isinstance(result, list):
            result = result[0] if result else {}
        if not isinstance(result, dict):
            result = {"restructured_text": str(result)}
        bridge_step = _normalize_intro_substep(
            result.get("bridge_step"),
            default_label="衔接",
            fallback_summary="承接开头的核心爽点/虐点，补齐中段推进，让读者自然跟进情境。",
        )
        turn_step = _normalize_intro_substep(
            result.get("turn_step"),
            default_label="转折",
            fallback_summary="在结尾抬高张力，给出反打、底牌、反常识或悬念截断。",
        )
        return {
            "restructured_text": _clean_dialogue_newlines(result.get("restructured_text", "")),
            "skill_used": result.get("skill_used", "未知"),
            "bridge_step": bridge_step,
            "turn_step": turn_step,
            "changes": result.get("changes", []),
            "reasoning": result.get("reasoning", ""),
        }
    except Exception as e:
        print(f"[ERROR] 结构编排失败: {e}")
        traceback.print_exc()
        return {
            "restructured_text": f"{first_sentence}\n\n（结构编排失败，请重试）",
            "skill_used": "N/A",
            "bridge_step": _normalize_intro_substep(
                None,
                default_label="衔接",
                fallback_summary="承接开头信息，补齐中段推进。",
            ),
            "turn_step": _normalize_intro_substep(
                None,
                default_label="转折",
                fallback_summary="在结尾制造翻转或悬念。",
            ),
            "changes": [],
            "reasoning": f"错误: {e}",
        }


def polish_sentences(draft_text: str, original_text: str, selected_skills: list[str] = None) -> dict:
    """
    Step 3: 逐句润色导语

    Args:
        draft_text: 经过结构编排后的导语草稿
        original_text: 原始导语文本（参考）
        selected_skills: 用户选择的技能名称列表，None或空列表表示使用全部技能
    """
    if selected_skills:
        all_skills = memory_manager.load_skills("sentence_rewrite")
        filtered = [s for s in all_skills if s.get("name") in selected_skills]
        skills_text = _format_skills_detail(filtered) if filtered else "（无可用技能，请基于通用改写原则进行润色）"
    else:
        skills_text = memory_manager.get_skills_detail_text("sentence_rewrite")

    messages = [
        {"role": "system", "content": "你是一位顶级网文编辑，擅长逐句润色。请严格按照JSON格式输出。"},
        {"role": "user", "content": prompts.EDIT_SENTENCE_POLISH.format(
            skills_text=skills_text,
            draft_text=draft_text,
            original_text=original_text,
        )},
    ]

    try:
        print(f"[DEBUG] polish_sentences: draft={len(draft_text)}chars, original={len(original_text)}chars", flush=True)
        result = llm_client.chat_json(messages, temperature=0.6, max_tokens=4096)
        print(f"[DEBUG] polish raw result type={type(result).__name__}, keys={result.keys() if isinstance(result, dict) else 'N/A'}", flush=True)
        if isinstance(result, list):
            result = result[0] if result else {}
        if not isinstance(result, dict):
            print(f"[WARN] polish returned non-dict, coercing: {str(result)[:200]}", flush=True)
            result = {"polished_text": str(result)}
        changes = result.get("sentence_changes", [])
        if not changes:
            print(f"[WARN] polish returned empty sentence_changes, result keys: {list(result.keys())}", flush=True)
            # fallback: auto-detect changes by comparing draft vs polished sentence-by-sentence
            changes = _detect_changes(draft_text, result.get("polished_text", ""))
        return {
            "polished_text": _clean_dialogue_newlines(result.get("polished_text", "")),
            "sentence_changes": changes,
        }
    except Exception as e:
        print(f"[ERROR] 逐句润色失败: {e}")
        traceback.print_exc()
        return {
            "polished_text": draft_text,
            "sentence_changes": [],
        }


def run_full_intro_edit(
    original_text: str,
    metadata: dict | None = None,
    selected_first_sentence: str | None = None,
    selected_skills: list[str] | None = None,
    candidate_index: int = 0,
) -> dict:
    """Run the full Step 4 intro editing pipeline in one API call."""
    candidates = generate_first_sentences(original_text, metadata)
    normalized_candidates = candidates if isinstance(candidates, list) else []

    chosen_sentence = (selected_first_sentence or "").strip()
    chosen_candidate = None

    if chosen_sentence:
        for candidate in normalized_candidates:
            if str(candidate.get("sentence") or "").strip() == chosen_sentence:
                chosen_candidate = candidate
                break
        if chosen_candidate is None:
            chosen_candidate = {
                "sentence": chosen_sentence,
                "method_used": "external_input",
                "reason": "调用方直接指定第一句",
            }
    else:
        if normalized_candidates:
            safe_index = candidate_index if isinstance(candidate_index, int) else 0
            if safe_index < 0 or safe_index >= len(normalized_candidates):
                safe_index = 0
            chosen_candidate = normalized_candidates[safe_index]
            chosen_sentence = str(chosen_candidate.get("sentence") or "").strip()
        else:
            chosen_candidate = {
                "sentence": "",
                "method_used": "fallback",
                "reason": "未生成到可用候选第一句",
            }
            chosen_sentence = ""

    restructure_result = restructure_intro(original_text, chosen_sentence, metadata)
    restructured_text = str(restructure_result.get("restructured_text") or "")
    polish_result = polish_sentences(restructured_text, original_text, selected_skills)

    return {
        "candidates": normalized_candidates,
        "selected_candidate": chosen_candidate,
        "selected_first_sentence": chosen_sentence,
        "restructured_text": restructured_text,
        "polished_text": str(polish_result.get("polished_text") or ""),
        "skill_used": restructure_result.get("skill_used", "未知"),
        "bridge_step": restructure_result.get("bridge_step") or {},
        "turn_step": restructure_result.get("turn_step") or {},
        "changes": restructure_result.get("changes", []),
        "reasoning": restructure_result.get("reasoning", ""),
        "sentence_changes": polish_result.get("sentence_changes", []),
    }


def _format_metadata(metadata: dict) -> str:
    if not metadata:
        return "（无）"
    parts = []
    if "book_name" in metadata:
        parts.append(f"书名: {metadata['book_name']}")
    if "type" in metadata:
        parts.append(f"类型: {metadata['type']}")
    if "style" in metadata:
        parts.append(f"风格: {metadata['style']}")
    if "background" in metadata:
        parts.append(f"背景: {metadata['background']}")
    if "emotion" in metadata:
        parts.append(f"情感: {metadata['emotion']}")
    return " | ".join(parts) if parts else "（无）"


def _format_skills_detail(skills: list[dict]) -> str:
    """将筛选后的技能列表格式化为文本"""
    if not skills:
        return "（无可用技能）"
    parts = []
    for i, s in enumerate(skills, 1):
        name = s.get("name", "未命名")
        desc = s.get("description", "")
        part = f"### 技巧{i}: {name}\n{desc}\n"
        if "rules" in s:
            part += "规则:\n" + "\n".join(f"  - {r}" for r in s["rules"]) + "\n"
        if "before_after" in s:
            for ba in s["before_after"][:2]:
                part += f"  改前: {ba.get('before', '')}\n  改后: {ba.get('after', '')}\n"
        parts.append(part)
    return "\n".join(parts)


def _normalize_intro_substep(step_data, *, default_label: str, fallback_summary: str) -> dict:
    if isinstance(step_data, dict):
        label = str(step_data.get("label") or default_label).strip() or default_label
        summary = str(step_data.get("summary") or "").strip() or fallback_summary
        focus_text = str(step_data.get("focus_text") or "").strip()
        return {
            "label": label,
            "summary": summary,
            "focus_text": focus_text,
        }
    return {
        "label": default_label,
        "summary": fallback_summary,
        "focus_text": "",
    }


def _detect_changes(draft_text: str, polished_text: str) -> list[dict]:
    """Fallback: compare draft vs polished sentence by sentence to detect changes."""
    import re
    draft_sentences = [s.strip() for s in re.split(r'[。！？\n]', draft_text) if s.strip()]
    polished_sentences = [s.strip() for s in re.split(r'[。！？\n]', polished_text) if s.strip()]

    changes = []
    # First sentence is supposed to be preserved
    if draft_sentences and polished_sentences:
        if draft_sentences[0] == polished_sentences[0]:
            changes.append({
                "sentence_index": 0,
                "original_sentence": draft_sentences[0][:80],
                "polished_sentence": polished_sentences[0][:80],
                "skill_used": "保留原文",
                "change_description": "第一句话经精心设计，原文保留",
            })
        elif len(draft_sentences[0]) > 5 and len(polished_sentences[0]) > 5:
            changes.append({
                "sentence_index": 0,
                "original_sentence": draft_sentences[0][:80],
                "polished_sentence": polished_sentences[0][:80],
                "skill_used": "表达优化",
                "change_description": "第一句措辞微调",
            })

    max_len = max(len(draft_sentences), len(polished_sentences))
    for i in range(1, max_len):
        orig = draft_sentences[i] if i < len(draft_sentences) else ""
        pol = polished_sentences[i] if i < len(polished_sentences) else ""
        if not orig and not pol:
            continue
        if orig != pol:
            change_desc = "句子已润色优化" if pol else "句子已精简"
            if orig and pol and len(orig) > 3 and len(pol) > 3:
                # describe what changed
                if len(pol) > len(orig) * 1.3:
                    change_desc = "扩充细节，丰富表达"
                elif len(pol) < len(orig) * 0.7:
                    change_desc = "精简表达，去除冗余"
                elif orig[:5] != pol[:5]:
                    change_desc = "调整语序或表达方式"
            changes.append({
                "sentence_index": i,
                "original_sentence": orig[:80] if orig else "（无）",
                "polished_sentence": pol[:80] if pol else "（已删除）",
                "skill_used": "逐句润色",
                "change_description": change_desc,
            })

    return changes
