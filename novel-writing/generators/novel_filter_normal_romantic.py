#!/usr/bin/env python3
"""
小说库筛选器 —— 从5000篇txt中提取现代言情小说
三步走：规则粗筛 → 关键词中筛 → AI精筛

用法：
    python novel_filter.py --dir /path/to/novels --output ./results --top 60

依赖：
    pip install requests tqdm
"""

import argparse
import csv
import json
import os
import re
import shutil
import time
from pathlib import Path

import requests
from tqdm import tqdm
from openpyxl import Workbook

# ════════════════════════════════════════════════════════════
#  配置区
# ════════════════════════════════════════════════════════════

# DeepSeek API Key（与你的生成器共用）
DEEPSEEK_API_KEY = "sk-8e7e4dc397124f259a6d42578da7dde3"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"

# 读取前多少字用于AI判断（短篇1万字，取前600字足够判断类型）
SAMPLE_CHARS = 600

# AI精筛的置信度阈值（0-1），高于此值才进入候选
AI_THRESHOLD = 0.6

# 最终提取数量（<=0 表示保留全部通过样本）
TARGET_COUNT = 0

# ════════════════════════════════════════════════════════════
#  第一步：规则粗筛——排除明显非现代言情
#  命中任意一个排除词 → 直接淘汰
# ════════════════════════════════════════════════════════════

# 非现代言情的强特征词（命中即排除）
EXCLUDE_KEYWORDS = [
    # 玄幻/修仙
    "修炼", "灵气", "丹药", "渡劫", "飞升", "仙界", "魔界", "灵根",
    "元婴", "金丹", "炼丹", "法宝", "灵石", "宗门", "门派", "道侣",
    "妖兽", "魔兽", "内丹", "修为", "筑基", "炼气",
    # 武侠
    "江湖", "武功", "内力", "轻功", "镖局", "镖师", "帮主", "门主",
    "武林", "侠客", "刀法", "剑法", "掌法",
    # 历史/古代
    "王爷", "将军", "皇上", "皇帝", "皇后", "太子", "娘娘", "本王",
    "本将", "大人", "丞相", "侯爷", "公主", "郡主", "本宫", "哀家",
    "陛下", "皇兄", "皇妹", "朝廷", "圣旨", "奴婢", "奴才", "老爷",
    "小姐", "公子", "夫人", "府邸", "相府", "候府",
    # 科幻/星际
    "星际", "机甲", "星舰", "虫族", "联邦", "帝国军", "基因", "进化",
    "异能", "末世", "丧尸", "变异", "星球", "外星",
    # 游戏/系统
    "系统", "签到", "宿主", "任务完成", "经验值", "等级提升", "技能点",
    "副本", "boss", "BOSS", "玩家", "游戏系统",
]

# ════════════════════════════════════════════════════════════
#  第二步：关键词中筛——验证现代言情特征
#  命中数量越多，越可能是现代言情
# ════════════════════════════════════════════════════════════

# 现代场景词（命中越多越好）
MODERN_SCENE = [
    "医院", "咖啡厅", "公司", "办公室", "电梯", "地铁", "机场",
    "超市", "餐厅", "小区", "公寓", "酒店", "会议室", "停车场",
]

# 现代言情情节词
ROMANCE_PLOT = [
    "总裁", "霸总", "豪门", "前男友", "前女友", "分手", "复合",
    "合同", "协议", "闺蜜", "出轨", "渣男", "白月光", "朱砂痣",
    "追妻", "甜宠", "虐恋", "打脸", "逆袭", "真千金", "假千金",
]

# 现代通讯/生活词（确认时代背景）
MODERN_LIFE = [
    "手机", "微信", "朋友圈", "短信", "视频", "电话", "外卖",
    "快递", "银行卡", "转账", "红包", "直播", "网络",
]

# 情感类词汇
EMOTION_WORDS = [
    "心动", "暗恋", "表白", "告白", "婚礼", "求婚", "戒指",
    "心疼", "在乎", "喜欢", "爱你", "相爱",
]


def read_txt(filepath, max_chars=2000):
    """读取txt文件前max_chars字"""
    encodings = ["utf-8", "gbk", "gb2312", "utf-8-sig", "gb18030"]
    for enc in encodings:
        try:
            with open(filepath, "r", encoding=enc, errors="ignore") as f:
                content = f.read(max_chars * 2)  # 多读一点再截
            # 去掉空白后取前max_chars字
            content = re.sub(r"\s+", " ", content).strip()
            return content[:max_chars], enc
        except Exception:
            continue
    return "", "unknown"


def count_chars(text):
    return len([c for c in text if not c.isspace()])


def step1_rule_filter(filepath):
    """
    粗筛：检测排除词
    返回 True = 通过（未命中排除词）
         False = 淘汰（命中排除词）
    """
    content, _ = read_txt(filepath, max_chars=1500)
    if not content:
        return False, "读取失败"

    for kw in EXCLUDE_KEYWORDS:
        if kw in content:
            return False, f"命中排除词:{kw}"

    return True, "通过粗筛"


def step2_keyword_score(filepath):
    """
    中筛：关键词评分
    返回 (score, detail_dict)
    score 越高越可能是现代言情
    """
    content, _ = read_txt(filepath, max_chars=1500)
    if not content:
        return 0, {}

    scene_hits   = [w for w in MODERN_SCENE   if w in content]
    plot_hits    = [w for w in ROMANCE_PLOT    if w in content]
    life_hits    = [w for w in MODERN_LIFE     if w in content]
    emotion_hits = [w for w in EMOTION_WORDS   if w in content]

    # 加权评分
    score = (
        len(scene_hits)   * 2 +
        len(plot_hits)    * 3 +
        len(life_hits)    * 1 +
        len(emotion_hits) * 1
    )

    detail = {
        "scene":   scene_hits[:5],
        "plot":    plot_hits[:5],
        "life":    life_hits[:3],
        "emotion": emotion_hits[:3],
        "score":   score,
    }
    return score, detail


def step3_ai_judge(filepath, api_key=DEEPSEEK_API_KEY):
    """
    精筛：调用DeepSeek API判断是否是现代言情
    返回 (confidence, reason)
    confidence: 0.0-1.0
    """
    content, _ = read_txt(filepath, max_chars=SAMPLE_CHARS)
    if not content:
        return 0.0, "读取失败"

    prompt = f"""请判断下面这段文字是否属于"现代都市言情小说"。

判断标准：
- 现代都市背景（有手机、公司、医院等现代元素）
- 言情/爱情为主线（有感情纠葛、爱恨情仇）
- 不是玄幻、武侠、历史、科幻、游戏类型

只输出一个合法JSON对象，不要任何其他内容：
{{"is_modern_romance": true或false, "confidence": 0到1的小数, "reason": "一句话理由", "detected_genre": "判断到的类型"}}

待判断文字：
{content}"""

    try:
        resp = requests.post(
            f"{DEEPSEEK_BASE_URL}/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": "deepseek-chat",
                "messages": [
                    {"role": "system", "content": "你是小说分类专家，只输出JSON，不要markdown。"},
                    {"role": "user", "content": prompt},
                ],
                "max_tokens": 150,
                "temperature": 0.1,
                "stream": False,
            },
            timeout=30,
        )
        resp.raise_for_status()
        raw = resp.json()["choices"][0]["message"]["content"].strip()

        # 剥markdown
        raw = re.sub(r"^```[a-z]*\n?", "", raw)
        raw = re.sub(r"\n?```\s*$", "", raw).strip()

        s = raw.find("{")
        e = raw.rfind("}")
        if s != -1 and e != -1:
            raw = raw[s:e+1]

        data = json.loads(raw)
        confidence = float(data.get("confidence", 0))
        if not data.get("is_modern_romance", False):
            confidence = min(confidence, 0.3)

        reason = data.get("reason", "")
        genre  = data.get("detected_genre", "")
        return confidence, f"{genre}|{reason}"

    except Exception as exc:
        return 0.0, f"API错误:{exc}"


# ════════════════════════════════════════════════════════════
#  主流程
# ════════════════════════════════════════════════════════════

def run_filter(novel_dir, output_dir, target=0, skip_ai=False,
               ai_batch_size=0, api_key=DEEPSEEK_API_KEY,
               final_dir=None, excel_path=None, clear_dest=False):

    novel_dir  = Path(novel_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # ── 扫描所有txt ──────────────────────────────────────────
    all_files = sorted(novel_dir.rglob("*.txt"))
    print(f"\n{'='*60}")
    print(f"📚 共找到 {len(all_files)} 个txt文件")
    print(f"🎯 目标提取：{target} 篇现代言情")
    print(f"{'='*60}\n")

    results = []  # [{path, step1, kw_score, kw_detail, ai_conf, ai_reason}]

    # ════════════════════════════════════════════════════════
    #  第一步：规则粗筛
    # ════════════════════════════════════════════════════════
    print("【第一步】规则粗筛——排除玄幻/武侠/历史/科幻...")
    passed_step1 = []
    excluded_count = 0

    for fp in tqdm(all_files, desc="粗筛", ncols=70):
        passed, reason = step1_rule_filter(fp)
        if passed:
            passed_step1.append(fp)
        else:
            excluded_count += 1

    print(f"  ✅ 通过粗筛：{len(passed_step1)} 篇")
    print(f"  ❌ 排除：{excluded_count} 篇\n")

    # ════════════════════════════════════════════════════════
    #  第二步：关键词评分中筛
    # ════════════════════════════════════════════════════════
    print("【第二步】关键词评分——检测现代言情特征...")
    scored = []

    for fp in tqdm(passed_step1, desc="中筛", ncols=70):
        score, detail = step2_keyword_score(fp)
        scored.append({
            "path":      fp,
            "kw_score":  score,
            "kw_detail": detail,
        })

    # 按评分排序，取前 max(target*5, 300) 篇进AI精筛
    scored.sort(key=lambda x: x["kw_score"], reverse=True)
    if ai_batch_size and ai_batch_size > 0:
        ai_candidates = scored[:min(ai_batch_size, len(scored))]
    else:
        ai_candidates = scored

    # 评分为0的直接排除（完全没有现代言情特征）
    zero_score = sum(1 for s in scored if s["kw_score"] == 0)
    print(f"  ✅ 有现代言情特征：{len(scored) - zero_score} 篇")
    print(f"  ⚙️  进入AI精筛：{len(ai_candidates)} 篇（取评分最高的）")
    print(f"  ❌ 零特征排除：{zero_score} 篇\n")

    # ════════════════════════════════════════════════════════
    #  第三步：AI精筛
    # ════════════════════════════════════════════════════════
    if skip_ai:
        print("【第三步】跳过AI精筛（--skip-ai模式），直接用关键词评分排序\n")
        for item in ai_candidates:
            item["ai_conf"]   = item["kw_score"] / 20.0  # 归一化模拟
            item["ai_reason"] = "跳过AI"
        results = ai_candidates
    else:
        print("【第三步】AI精筛——调用DeepSeek判断类型...")
        print(f"  预计消耗：{len(ai_candidates)} 次API调用，约{len(ai_candidates)*0.002:.2f}元\n")

        for item in tqdm(ai_candidates, desc="AI精筛", ncols=70):
            conf, reason = step3_ai_judge(item["path"], api_key=api_key)
            item["ai_conf"]   = conf
            item["ai_reason"] = reason
            time.sleep(0.3)  # 限速，避免触发频率限制

        results = ai_candidates

    # ════════════════════════════════════════════════════════
    #  综合排序：关键词分 × 0.3 + AI置信度 × 0.7
    # ════════════════════════════════════════════════════════
    max_kw = max((r["kw_score"] for r in results), default=1) or 1
    for r in results:
        kw_norm    = r["kw_score"] / max_kw
        ai_conf    = r.get("ai_conf", 0)
        r["final"] = kw_norm * 0.3 + ai_conf * 0.7

    results.sort(key=lambda x: x["final"], reverse=True)

    # 过滤AI置信度太低的（skip_ai模式下不过滤）
    if not skip_ai:
        final_pool = [r for r in results if r.get("ai_conf", 0) >= AI_THRESHOLD]
    else:
        # 跳过AI时至少要求存在现代言情关键词特征
        final_pool = [r for r in results if r.get("kw_score", 0) > 0]

    if target and target > 0:
        selected = final_pool[:target]
    else:
        selected = final_pool

    # ════════════════════════════════════════════════════════
    #  输出结果
    # ════════════════════════════════════════════════════════
    print(f"\n{'='*60}")
    print(f"✅ 最终筛选：{len(selected)} 篇现代言情小说")
    print(f"{'='*60}\n")

    # 复制文件到最终目录（默认 output/selected_novels；可显式指定 model_romantic_novels）
    copy_dir = Path(final_dir) if final_dir else (output_dir / "selected_novels")
    copy_dir.mkdir(parents=True, exist_ok=True)
    if clear_dest:
        removed = 0
        for p in copy_dir.glob("*.txt"):
            # 清理历史编号文件：兼容 1~3 位编号前缀（如 7_ / 07_ / 007_）
            if re.match(r"^\d{1,3}_", p.name):
                p.unlink()
                removed += 1
        print(f"🧹 已清理目标目录旧编号文件：{removed} 个")

    for i, item in enumerate(selected, 1):
        src  = item["path"]
        dest = copy_dir / f"{i:03d}_{src.name}"
        shutil.copy2(src, dest)
        print(f"  {i:03d}. [{item['final']:.2f}] {src.name}")
        print(f"       关键词分:{item['kw_score']} | AI置信:{item.get('ai_conf',0):.2f} | {item.get('ai_reason','')[:40]}")

    # 保存CSV报告
    csv_path = output_dir / "filter_report.csv"
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["排名", "文件名", "综合分", "关键词分", "AI置信度",
                         "AI判断", "命中情节词", "命中场景词"])
        for i, item in enumerate(selected, 1):
            d = item.get("kw_detail", {})
            writer.writerow([
                i,
                item["path"].name,
                f"{item['final']:.3f}",
                item["kw_score"],
                f"{item.get('ai_conf', 0):.2f}",
                item.get("ai_reason", "")[:60],
                " ".join(d.get("plot", [])[:5]),
                " ".join(d.get("scene", [])[:5]),
            ])

    print(f"\n📄 详细报告已保存：{csv_path}")
    print(f"📁 小说文件已复制：{copy_dir}")

    # 保存完整候选列表（供人工复核）
    review_path = output_dir / "full_candidates.csv"
    with open(review_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["排名", "文件名", "综合分", "关键词分", "AI置信度", "AI判断"])
        for i, item in enumerate(results[:200], 1):
            writer.writerow([
                i,
                item["path"].name,
                f"{item['final']:.3f}",
                item["kw_score"],
                f"{item.get('ai_conf', 0):.2f}",
                item.get("ai_reason", "")[:60],
            ])

    print(f"📋 完整候选列表（Top200）：{review_path}")

    # 保存Excel书单
    xlsx_path = Path(excel_path) if excel_path else (output_dir / "romantic_novels_list.xlsx")
    wb = Workbook()
    ws = wb.active
    ws.title = "romantic_novels"
    ws.append(["排名", "编号文件名", "原文件名", "综合分", "关键词分", "AI置信度", "AI判断", "命中情节词", "命中场景词", "原始路径"])
    for i, item in enumerate(selected, 1):
        d = item.get("kw_detail", {})
        numbered = f"{i:03d}_{item['path'].name}"
        ws.append([
            i,
            numbered,
            item["path"].name,
            float(f"{item['final']:.3f}"),
            item["kw_score"],
            float(f"{item.get('ai_conf', 0):.2f}"),
            item.get("ai_reason", "")[:100],
            " ".join(d.get("plot", [])[:5]),
            " ".join(d.get("scene", [])[:5]),
            str(item["path"]),
        ])
    wb.save(xlsx_path)
    print(f"📗 Excel书单已保存：{xlsx_path}")

    print(f"\n✅ 完成！共提取 {len(selected)} 篇现代言情小说。")
    return selected


# ════════════════════════════════════════════════════════════
#  入口
# ════════════════════════════════════════════════════════════

def main():
    global AI_THRESHOLD
    parser = argparse.ArgumentParser(
        description="从大量txt小说中筛选现代言情小说",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "--dir", "-d", required=True,
        help="小说库目录路径（会递归扫描所有.txt文件）"
    )
    parser.add_argument(
        "--output", "-o", default="./filter_results",
        help="结果输出目录（默认 ./filter_results）"
    )
    parser.add_argument(
        "--top", "-n", type=int, default=0,
        help="最终提取数量（默认0=提取全部通过样本）"
    )
    parser.add_argument(
        "--skip-ai", action="store_true",
        help="跳过AI精筛，只用关键词评分（省钱但准确率低）"
    )
    parser.add_argument(
        "--ai-batch", type=int, default=0,
        help="进入AI精筛的候选数量上限（默认0=全部候选）"
    )
    parser.add_argument(
        "--api-key", default=DEEPSEEK_API_KEY,
        help="DeepSeek API Key"
    )
    parser.add_argument(
        "--threshold", type=float, default=AI_THRESHOLD,
        help=f"AI置信度阈值（默认{AI_THRESHOLD}，低于此值不进入最终结果）"
    )
    parser.add_argument(
        "--final-dir", default="",
        help="最终编号小说输出目录（默认 output/selected_novels）"
    )
    parser.add_argument(
        "--excel-path", default="",
        help="Excel书单输出路径（默认 output/romantic_novels_list.xlsx）"
    )
    parser.add_argument(
        "--clear-dest", action="store_true",
        help="复制前清理目标目录中旧编号文件（仅删除 000_*.txt 这类文件）"
    )
    args = parser.parse_args()

    AI_THRESHOLD = args.threshold

    run_filter(
        novel_dir    = args.dir,
        output_dir   = args.output,
        target       = args.top,
        skip_ai      = args.skip_ai,
        ai_batch_size= args.ai_batch,
        api_key      = args.api_key,
        final_dir    = args.final_dir or None,
        excel_path   = args.excel_path or None,
        clear_dest   = args.clear_dest,
    )


if __name__ == "__main__":
    main()
