"""Word-budget planning and whole-book adjustment helpers."""

from __future__ import annotations

from typing import Callable


def calc_budget(
    idx: int,
    done: int,
    remaining: int,
    *,
    get_config: Callable[[str, object], object],
    target_total: int,
) -> int:
    b_min = get_config("word_count.chapter_min", 700)
    b_max = get_config("word_count.chapter_max", 1400)
    b_cap = get_config("word_count.chapter_hard_cap", 1500)
    boost = get_config("word_count.boosted_indices", [0, 1, 8, 9]) or []
    extra = get_config("word_count.boosted_extra", 150)
    budget = max(b_min, min(b_max, (target_total - done) // max(remaining, 1)))
    if idx in boost:
        budget += extra
    return min(budget, b_cap)


def global_trim(
    chapters: list[str],
    *,
    total_max: int,
    count_chars: Callable[[str], int],
    hard_trim: Callable[[str, int], str],
) -> list[str]:
    res = list(chapters)
    for i in range(len(res) - 2, -1, -1):
        over = sum(count_chars(t) for t in res) - total_max
        if over <= 0:
            break
        cc = count_chars(res[i])
        res[i] = hard_trim(res[i], max(cc - min(over, int(cc * 0.35)), 500))
    return res


def global_pad(
    chapters: list[str],
    plan: list[dict],
    model: str,
    *,
    min_total: int,
    get_config: Callable[[str, object], object],
    llm: Callable[..., str],
    count_chars: Callable[[str], int],
    postprocess_text: Callable[[str], str],
    remove_placeholder_fragments: Callable[[str], str],
    temperatures: dict,
) -> list[str]:
    sys_prompt = get_config("generate_system_prompt", "") or ""
    pad_prompt = get_config("global_pad_prompt", "") or ""
    for _ in range(3):
        total = sum(count_chars(t) for t in chapters)
        if total >= min_total:
            break
        idx = min(range(len(chapters)), key=lambda i: count_chars(chapters[i]))
        add = min(min_total - total + 200, 600)
        tail = chapters[idx][-400:]
        prompt = (
            pad_prompt
            .replace("{add}", str(add))
            .replace("{plot}", str((plan[idx] or {}).get("plot", "") or ""))
            .replace("{chapter_function}", str((plan[idx] or {}).get("chapter_function", "") or (plan[idx] or {}).get("function", "") or ""))
            .replace("{emotion_arc}", str((plan[idx] or {}).get("emotion_arc", "") or ""))
            .replace("{hook}", str((plan[idx] or {}).get("hook", "") or ""))
            .replace("{tail}", tail)
        )
        try:
            extra = llm(
                sys_prompt,
                prompt,
                model=model,
                max_tokens=int(add * 2.5),
                temperature=temperatures.get("global_pad", 0.82),
            )
            extra = remove_placeholder_fragments(extra)
            chapters[idx] += "\n" + postprocess_text(extra)
        except Exception:
            break
    return chapters
