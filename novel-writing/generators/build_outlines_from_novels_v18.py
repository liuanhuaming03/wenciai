#!/usr/bin/env python3
"""
原文小说 → 梗概 生成器（v18）
目的：仅通过 splitter 生成结构化拆解结果，并抽取为干净梗概。
"""
import importlib.util
import argparse
import concurrent.futures
import os
import re
import sys
from pathlib import Path

from tqdm import tqdm

NOISE_PATTERNS = [
    r"^\s*作者有话说.*$",
    r"^\s*读者.*?互动.*$",
    r"^\s*本章完.*$",
    r"^\s*感谢.*(收藏|月票|推荐|打赏).*$",
    r"^\s*欢迎.*(评论|收藏|打赏).*$",
    r"^\s*平台.*(规则|审核|提示).*$",
]

ROOT = Path(__file__).resolve().parent.parent.parent
SPLITTER_PATH = ROOT / "system/generators/novel_splitter_v18.py"
DEFAULT_OUTPUT_DIR = ROOT / "outputs" / "outlines" / "modern_romantic_full_results"
DEFAULT_SPLITTER_OUTPUT_DIR = ROOT / "outputs" / "outlines" / "modern_romantic_full_splitter_results"


def _resolve_default_input_dir() -> Path:
    candidates = [
        Path("/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels_all/model_romantic_novels_single_chapter_fixed"),
        Path("/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels_all/model_romantic_novels_chapter_normalized"),
        Path("/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels_all/model_romantic_novels_normalized"),
        Path("/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels_all/model_romantic_novels"),
        ROOT.parent / "下载小说存储库" / "model_romantic_novels",
    ]
    for path in candidates:
        if path.exists():
            return path
    return candidates[-1]


DEFAULT_INPUT_DIR = _resolve_default_input_dir()

def _is_noise_line(s: str) -> bool:
    if not s:
        return True
    for pat in NOISE_PATTERNS:
        if re.match(pat, s):
            return True
    return False


def _clean_text(text: str) -> str:
    lines = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        s = line.strip()
        if _is_noise_line(s):
            continue
        lines.append(s)
    cleaned = "\n".join([ln for ln in lines if ln])
    cleaned = re.sub(r"\n{2,}", "\n", cleaned)
    return cleaned.strip()


def load_splitter_module():
    if not SPLITTER_PATH.exists():
        return None
    spec = importlib.util.spec_from_file_location("novel_splitter_mod", SPLITTER_PATH)
    if not spec or not spec.loader:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def extract_outline_from_splitter_result(result: str) -> str:
    """从 splitter 的完整拆解结果中抽出适合向量检索的梗概。"""
    if not result:
        return ""

    def pick(*patterns: str) -> str:
        for pattern in patterns:
            m = re.search(pattern, result, flags=re.S)
            if m:
                return m.group(1).strip()
        return ""

    core_hook = pick(
        r"【核心梗】\s*[:：]\s*(.+)",
        r"(?:^|\n)核心梗\s*[:：]\s*(.+)"
    )
    core_conflict = pick(
        r"【核心冲突】\s*[:：]\s*(.+)",
        r"(?:^|\n)核心冲突\s*[:：]\s*(.+)"
    )
    opening = pick(
        r"【开场冲突】\s*[:：]\s*(.+)",
        r"(?:^|\n)开场冲突\s*[:：]\s*(.+)"
    )
    protagonist = pick(
        r"【主角画像】\s*[:：]\s*(.+)",
        r"(?:^|\n)主角画像\s*[:：]\s*(.+)"
    )
    mainline = pick(
        r"【主线事件】\s*[:：]\s*(.+)",
        r"(?:^|\n)主线事件\s*[:：]\s*(.+)"
    )
    ending = pick(
        r"【结局】\s*[:：]\s*(.+)",
        r"(?:^|\n)结局\s*[:：]\s*(.+)"
    )
    one_line = pick(
        r"【一句话卖点】\s*[:：]\s*(.+)",
        r"(?:^|\n)一句话卖点\s*[:：]\s*(.+)"
    )

    parts = [one_line, core_hook, core_conflict, opening, protagonist, mainline, ending]
    parts = [p for p in parts if p and p != "无"]
    text = "。".join(parts)
    text = re.sub(r"\s+", " ", text).strip("。 ")
    return text + "。" if text else ""


def split_with_splitter(text: str, splitter_mod, api_preset: str = "volcengine") -> str:
    if splitter_mod is None:
        raise RuntimeError("splitter 模块不可用")
    preset = splitter_mod.API_PRESETS.get(api_preset) or splitter_mod.API_PRESETS.get("volcengine")
    if not preset:
        raise RuntimeError(f"未知 splitter 预设: {api_preset}")
    cfg = splitter_mod.SplitConfig(
        api_key=os.getenv(preset["api_key_env"], "").strip() or str(preset.get("default_api_key", "")).strip(),
        base_url=preset["url"],
        model=preset["model"],
        temperature=float(preset.get("temperature", 0.2)),
        max_tokens=int(preset.get("max_tokens", 4000)),
    )
    result = splitter_mod.generate_split_result(
        cfg,
        text,
        use_openai_lib=False,
    )
    hook_tags = splitter_mod.load_hook_tags()
    if hook_tags:
        selected_hook_tags = splitter_mod.retrieve_relevant_hook_tags(
            result, hook_tags, top_k=splitter_mod.HOOK_TAG_RETRIEVAL_TOP_K
        )
        calibrated_tags, ai_tags, _ = splitter_mod.calibrate_hook_tags(
            result, selected_hook_tags, hook_tags, top_k=min(6, splitter_mod.HOOK_TAG_RETRIEVAL_TOP_K)
        )
        result = splitter_mod.apply_calibrated_core_tags(result, calibrated_tags, ai_tags)
    return result


def process_one_file(
    file_path: Path,
    out_dir: Path,
    splitter_out_dir: Path,
    splitter_mod,
    api_preset: str,
    overwrite: bool = False,
) -> tuple[str, str, str]:
    """Process a single novel file and return (status, filename, detail)."""
    out_path = out_dir / file_path.name
    if out_path.exists() and not overwrite:
        return ("skipped", file_path.name, "已存在")

    text = file_path.read_text(encoding="utf-8", errors="ignore")
    cleaned_text = _clean_text(text)
    if not cleaned_text:
        return ("skipped", file_path.name, "清洗后为空")

    splitter_result = split_with_splitter(cleaned_text, splitter_mod, api_preset)
    outline = extract_outline_from_splitter_result(splitter_result)
    if not splitter_result or not outline:
        raise RuntimeError("splitter 返回为空或未能抽取出有效梗概")

    split_path = splitter_out_dir / f"{file_path.stem}_拆解结果.txt"
    split_path.write_text(splitter_result, encoding="utf-8")
    out_path.write_text(outline, encoding="utf-8")
    return ("success", file_path.name, "")


def main():
    parser = argparse.ArgumentParser(description="原文 → 梗概 v18")
    parser.add_argument("--input", default=str(DEFAULT_INPUT_DIR), help="原文小说目录")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_DIR), help="梗概输出目录")
    parser.add_argument("--limit", type=int, default=0, help="仅处理前N本(0为全部)")
    parser.add_argument("--overwrite", action="store_true", help="覆盖已存在梗概")
    parser.add_argument("--splitter-output", default=str(DEFAULT_SPLITTER_OUTPUT_DIR), help="保存 splitter 完整拆解结果的目录")
    parser.add_argument("--splitter-preset", default="volcengine", choices=["volcengine"], help="splitter 使用的 API 预设")
    parser.add_argument("--workers", type=int, default=1, help="并行 worker 数量，默认 1")
    args = parser.parse_args()

    in_dir = Path(args.input)
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    splitter_out_dir = Path(args.splitter_output) if args.splitter_output else out_dir
    splitter_out_dir.mkdir(parents=True, exist_ok=True)

    files = [f for f in in_dir.iterdir() if f.is_file() and f.suffix.lower() == ".txt"]
    files = sorted(files, key=lambda p: p.name)
    if args.limit and args.limit > 0:
        files = files[:args.limit]

    splitter_mod = load_splitter_module()
    if splitter_mod is None:
        raise RuntimeError(f"splitter 模块未找到或加载失败：{SPLITTER_PATH}")

    workers = max(1, int(args.workers))
    if workers == 1:
        for f in tqdm(files, desc="生成梗概", unit="本"):
            try:
                status, name, detail = process_one_file(
                    file_path=f,
                    out_dir=out_dir,
                    splitter_out_dir=splitter_out_dir,
                    splitter_mod=splitter_mod,
                    api_preset=args.splitter_preset,
                    overwrite=args.overwrite,
                )
                if status == "skipped":
                    print(f"【跳过】{name}: {detail}")
            except Exception as e:
                print(f"【失败】{f.name}: {e}")
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            future_map = {
                executor.submit(
                    process_one_file,
                    file_path=f,
                    out_dir=out_dir,
                    splitter_out_dir=splitter_out_dir,
                    splitter_mod=splitter_mod,
                    api_preset=args.splitter_preset,
                    overwrite=args.overwrite,
                ): f
                for f in files
            }
            for future in tqdm(
                concurrent.futures.as_completed(future_map),
                total=len(future_map),
                desc=f"生成梗概({workers}并行)",
                unit="本",
            ):
                src = future_map[future]
                try:
                    status, name, detail = future.result()
                    if status == "skipped":
                        print(f"【跳过】{name}: {detail}")
                except Exception as e:
                    print(f"【失败】{src.name}: {e}")

    print(f"完成：输出目录 {out_dir}")


if __name__ == "__main__":
    main()
