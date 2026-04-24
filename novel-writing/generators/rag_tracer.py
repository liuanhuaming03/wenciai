#!/usr/bin/env python3
"""
RAG 检索追踪器 v18

用途：
  在小说生成过程中记录完整的 RAG 检索链路，输出结构化 JSON 日志。
  搭配 rag_dashboard.html 使用，可视化检索过程、召回分布和来源覆盖。

使用方式：
  1. 在 novel_generator_v18.py 所在目录放置本文件
  2. 在 generate_novel() 最前面添加：
       from rag_tracer import RAGTracer
       tracer = RAGTracer(title)
  3. 在 get_top_sources_from_outline() 返回后添加：
       tracer.log_outline_retrieval(outline[:200], blueprint, outline_sources)
  4. 在 get_rag_bundle() 内部五路查询循环后添加：
       tracer.log_chapter_retrieval(ch["chapter"], query_specs_used, groups, per_source, constraints)
  5. 在 generate_novel() 结尾添加：
       tracer.save()

  或者直接使用 patch_generator() 一键注入。
"""

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

# 默认输出目录
_ROOT = Path(__file__).resolve().parent
TRACE_DIR = _ROOT.parent / "outputs" / "rag_traces"


class RAGTracer:
    """记录单次小说生成的完整 RAG 检索链路。"""

    def __init__(self, title: str = "", trace_dir: str = ""):
        self.title = title
        self.trace_dir = Path(trace_dir) if trace_dir else TRACE_DIR
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        self.start_time = time.time()
        self.trace = {
            "title": title,
            "timestamp": datetime.now().isoformat(),
            "blueprint": {},
            "outline_retrieval": {},
            "chapter_retrievals": [],
            "summary": {},
        }

    def log_blueprint(self, blueprint: dict):
        """记录蓝图提炼结果。"""
        self.trace["blueprint"] = {
            "genre": blueprint.get("genre", ""),
            "protagonist": blueprint.get("protagonist", ""),
            "core_conflict": blueprint.get("core_conflict", ""),
            "emotional_engine": blueprint.get("emotional_engine", ""),
            "setting": blueprint.get("setting", ""),
        }

    def log_outline_retrieval(self, outline_snippet: str, blueprint: dict,
                               source_hits: list):
        """记录梗概检索阶段——找到了哪些相似来源小说。"""
        self.log_blueprint(blueprint)
        hits = []
        for h in (source_hits or []):
            if isinstance(h, dict):
                hits.append({
                    "source": h.get("source", ""),
                    "score": round(float(h.get("score", 0)), 4),
                    "distance": round(float(h.get("distance", 0)), 4) if h.get("distance") is not None else None,
                })
            else:
                hits.append({"source": str(h), "score": 0, "distance": None})

        self.trace["outline_retrieval"] = {
            "query_snippet": outline_snippet[:300],
            "top_sources": hits,
            "source_count": len(hits),
        }

    def log_chapter_retrieval(self, chapter_num: int,
                               query_labels: list,
                               groups: dict,
                               per_source: dict,
                               group_items: dict = None,
                               constraints: str = "",
                               distances_by_label: dict = None):
        """
        记录某一章的五路 RAG 检索结果。

        参数：
          chapter_num: 章节号
          query_labels: 查询标签列表，如 ["对话参考片段", "动作/叙事参考片段", ...]
          groups: {label: [chunk_text, ...]} 检索到的分组片段
          group_items: {label: [{text, source, chunk_level, ...}, ...]} 片段详情（可选）
          per_source: {source_name: count} 每个来源贡献的 chunk 数
          constraints: 提取的风格约束文本
          distances_by_label: {label: [distance, ...]} 每路查询的距离列表（可选）
        """
        label_stats = []
        for label in query_labels:
            chunks = groups.get(label, [])
            items = (group_items or {}).get(label, [])
            dists = (distances_by_label or {}).get(label, [])
            level_dist = {}
            role_dist = {}
            for item in items:
                level = str(item.get("chunk_level", "") or "")
                role = str(item.get("content_role", "") or "")
                if level:
                    level_dist[level] = level_dist.get(level, 0) + 1
                if role:
                    role_dist[role] = role_dist.get(role, 0) + 1
            label_stats.append({
                "label": label,
                "chunk_count": len(chunks),
                "total_chars": sum(len(c) for c in chunks),
                "avg_distance": round(sum(dists) / max(len(dists), 1), 4) if dists else None,
                "chunks_preview": [c[:80] + "..." if len(c) > 80 else c for c in chunks[:6]],
                "chunk_items_preview": items[:6],
                "chunk_level_distribution": level_dist,
                "content_role_distribution": role_dist,
            })

        source_distribution = [
            {"source": src, "count": cnt}
            for src, cnt in sorted(per_source.items(), key=lambda x: -x[1])
        ]

        self.trace["chapter_retrievals"].append({
            "chapter": chapter_num,
            "queries": label_stats,
            "total_chunks": sum(s["chunk_count"] for s in label_stats),
            "total_chars": sum(s["total_chars"] for s in label_stats),
            "source_distribution": source_distribution,
            "unique_sources": len(per_source),
            "constraints_snippet": constraints[:500] if constraints else "",
        })

    def finalize(self):
        """计算汇总统计。"""
        chapters = self.trace["chapter_retrievals"]
        all_sources = {}
        total_chunks = 0
        total_chars = 0
        label_totals = {}
        chunk_level_totals = {}
        content_role_totals = {}
        empty_chapters = 0

        for ch in chapters:
            tc = ch.get("total_chunks", 0)
            total_chunks += tc
            total_chars += ch.get("total_chars", 0)
            if tc == 0:
                empty_chapters += 1
            for sd in ch.get("source_distribution", []):
                src = sd["source"]
                all_sources[src] = all_sources.get(src, 0) + sd["count"]
            for q in ch.get("queries", []):
                label = q["label"]
                label_totals[label] = label_totals.get(label, 0) + q["chunk_count"]
                for level, cnt in (q.get("chunk_level_distribution") or {}).items():
                    chunk_level_totals[level] = chunk_level_totals.get(level, 0) + cnt
                for role, cnt in (q.get("content_role_distribution") or {}).items():
                    content_role_totals[role] = content_role_totals.get(role, 0) + cnt

        outline_hits = self.trace.get("outline_retrieval", {}).get("top_sources", [])

        self.trace["summary"] = {
            "total_chapters": len(chapters),
            "total_chunks_retrieved": total_chunks,
            "total_chars_retrieved": total_chars,
            "avg_chunks_per_chapter": round(total_chunks / max(len(chapters), 1), 1),
            "empty_chapters": empty_chapters,
            "unique_sources_used": len(all_sources),
            "outline_sources_found": len(outline_hits),
            "source_coverage": sorted(
                [{"source": s, "total_chunks": c} for s, c in all_sources.items()],
                key=lambda x: -x["total_chunks"]
            ),
            "label_distribution": label_totals,
            "chunk_level_distribution": chunk_level_totals,
            "content_role_distribution": content_role_totals,
            "elapsed_sec": round(time.time() - self.start_time, 1),
        }

    def save(self, filename: str = "") -> str:
        """保存追踪日志为 JSON 文件。"""
        self.finalize()
        if not filename:
            safe_title = re.sub(r'[\\/:" *?<>|]', "_", self.title).strip("_") or "trace"
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"rag_trace_{safe_title}_{ts}.json"
        path = self.trace_dir / filename
        path.write_text(
            json.dumps(self.trace, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
        print(f"【RAG追踪】已保存: {path}")
        return str(path)

    def to_dict(self) -> dict:
        self.finalize()
        return self.trace


def patch_get_rag_bundle(generator_module, tracer: RAGTracer):
    """
    猴子补丁：给 get_rag_bundle 注入追踪逻辑。
    调用方式：
        import novel_generator_v18 as gen
        tracer = RAGTracer(title)
        patch_get_rag_bundle(gen, tracer)
    """
    original_fn = generator_module.get_rag_bundle

    def traced_get_rag_bundle(outline, blueprint, ch, scene_card, prev_summary,
                               sources=None, is_ch4=False):
        ctx, constraints = original_fn(
            outline, blueprint, ch, scene_card, prev_summary,
            sources=sources, is_ch4=is_ch4,
        )

        payload = getattr(generator_module, "_LAST_RAG_TRACE", {}) or {}
        groups = payload.get("groups") if isinstance(payload.get("groups"), dict) else {}
        group_items = payload.get("group_items") if isinstance(payload.get("group_items"), dict) else {}
        per_source = payload.get("per_source") if isinstance(payload.get("per_source"), dict) else {}
        distances_by_label = payload.get("distances_by_label") if isinstance(payload.get("distances_by_label"), dict) else {}
        query_labels = payload.get("query_labels") if isinstance(payload.get("query_labels"), list) else []

        if not groups and ctx and ctx != "（无）":
            current_label = ""
            for line in ctx.split("\n"):
                line = line.strip()
                if line.startswith("[") and line.endswith("]"):
                    current_label = line[1:-1]
                elif line and current_label:
                    groups.setdefault(current_label, []).append(line)

        if not query_labels:
            query_labels = [
                "对话参考片段", "冲突/反击参考片段",
                "动作/叙事参考片段", "情绪参考片段",
            ]
            if is_ch4:
                query_labels.append("付费卡点参考片段")

        tracer.log_chapter_retrieval(
            chapter_num=ch.get("chapter", 0),
            query_labels=query_labels,
            groups=groups,
            group_items=group_items,
            per_source=per_source,
            constraints=constraints if constraints != "（无）" else "",
            distances_by_label=distances_by_label,
        )
        return ctx, constraints

    generator_module.get_rag_bundle = traced_get_rag_bundle


def patch_generator(generator_module, title: str, trace_dir: str = "") -> RAGTracer:
    """
    一键补丁：注入追踪到 generator 模块。
    返回 tracer 实例，生成结束后调用 tracer.save()。

    用法：
        import novel_generator_v18 as gen
        tracer = patch_generator(gen, "我的小说标题")
        gen.generate_novel(outline, title, model)
        tracer.save()
    """
    tracer = RAGTracer(title, trace_dir)

    # 补丁 get_top_sources_from_outline
    original_outline_fn = generator_module.get_top_sources_from_outline

    def traced_outline_fn(outline, blueprint):
        hits = original_outline_fn(outline, blueprint)
        tracer.log_outline_retrieval(outline[:200], blueprint, hits)
        return hits

    generator_module.get_top_sources_from_outline = traced_outline_fn

    # 补丁 get_rag_bundle
    patch_get_rag_bundle(generator_module, tracer)

    return tracer
