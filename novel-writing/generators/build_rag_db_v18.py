import os
import re
import sys
from pathlib import Path
import chromadb
from chromadb.utils import embedding_functions
from tqdm import tqdm

# 配置路径（基于脚本位置自动定位项目根目录，不依赖工作目录） v18
_ROOT = Path(__file__).resolve().parent.parent.parent
DB_DIR    = str(_ROOT / "system/data/rag_db/modern_romantic_novel")
COLLECTION_NAME = "tomato_novels"
RESET_COLLECTION = True
EMBED_MODEL = os.getenv("RAG_EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")


def _resolve_input_dir() -> Path:
    env_path = os.getenv("RAG_INPUT_DIR", "").strip()
    if env_path:
        return Path(env_path).expanduser()

    candidates = [
        _ROOT.parent / "下载小说存储库" / "model_romantic_novels",
        Path("/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels"),
        Path("/Users/xiaoruan/Desktop/3.25-26小软/下载小说存储库/model_romantic_novels"),
    ]
    for path in candidates:
        if path.exists():
            return path
    return candidates[0]


INPUT_DIR = str(_resolve_input_dir())

# 切分策略（严格按完整句边界切分）
CHUNK_MIN = 180
CHUNK_MAX = 260
CHUNK_OVERLAP = 0
CHUNK_MIN_SENTENCES = 3
CHUNK_MAX_SENTENCES = 5
INTRO_MAX_SENTENCES = 4

# 章节识别：用于“导语/章节”分段，避免跨章节切块
CHAPTER_HEADER_PATTERNS = [
    re.compile(r"^\s*第([一二三四五六七八九十百千零\d]+)章(?:\s*[：:·\-—]?\s*(.*))?\s*$"),
    re.compile(r"^\s*第([一二三四五六七八九十百千零\d]+)节(?:\s*[：:·\-—]?\s*(.*))?\s*$"),
    re.compile(r"^\s*(\d{1,3})\s*[、.．\-—:：]?\s*(.*)\s*$"),  # 01 / 1 / 01 标题
]

NOISE_PATTERNS = [
    r"^\s*[=\-_*~─═—━·•]{3,}\s*$",
    r"^\s*(?:[=\-_*~─═—━]{2,}\s*){2,}\s*$",
    r"^\s*作者有话说.*$",
    r"^\s*读者.*?互动.*$",
    r"^\s*本章完.*$",
    r"^\s*全文完\s*$",
    r"^\s*[(（]?\s*全文完\s*[)）]?\s*$",
    r"^\s*[—\- ]*END[—\- ]*\s*$",
    r"^\s*[—\- ]*完[—\- ]*\s*$",
    r"^\s*感谢.*(收藏|月票|推荐|打赏).*$",
    r"^\s*欢迎.*(评论|收藏|打赏).*$",
    r"^\s*平台.*(规则|审核|提示).*$",
]

# 简单类型标注
ACTION_VERBS = ["冲","推","拽","甩","扯","抓","攥","掐","压","逼","退","靠","砸","扔","撞","扑","跪","抬","掀"]
EMOTION_WORDS = ["委屈","崩溃","绝望","心凉","心冷","难受","慌","紧张","害怕","不甘","恨","愤怒","甜","酸","心疼","发抖","发寒"]
CONFLICT_WORDS = ["揭穿", "反杀", "凭什么", "翻盘", "当众", "证据", "打脸", "算账", "反击", "质问"]
PAYWALL_WORDS = ["下一秒", "就在这时", "突然", "手机震了", "门开了", "他来了", "电话响了", "我看见了", "递过来", "名字"]
INFO_WORDS = ["发现", "知道", "原来", "竟然", "显示", "记录", "转账", "证据", "监控", "合同", "报告"]
EMOTION_HINTS = ["疼", "痛", "怕", "慌", "汗", "抖", "颤", "冷", "麻", "酸"]
PURE_ACTION_VERBS = set("走站坐推拽转抬压扯抓打关拿放翻找按扔塞掀甩拍砸开冲退靠扑跪")
_SENTENCE_END_CORE = set('。！？；…!?')
_TRAILING_CLOSERS = set('”’"\'」』】）》〕）)]')
_LEADING_PUNCT_TO_PREV = set('，、；：')


def _split_units(text: str) -> list:
    parts = [p.strip() for p in re.split(r"[\n。！？!?]+", text) if p.strip()]
    return parts or ([text.strip()] if text.strip() else [])


def _extend_cut_to_sentence_closers(text: str, cut: int) -> int:
    n = len(text)
    while cut < n and text[cut] in _TRAILING_CLOSERS:
        cut += 1
    return cut


def _find_prev_sentence_cut(text: str, left: int, right: int) -> int:
    for j in range(right - 1, left - 1, -1):
        if text[j] in _SENTENCE_END_CORE:
            return _extend_cut_to_sentence_closers(text, j + 1)
    return -1


def _find_next_sentence_cut(text: str, start: int) -> int:
    n = len(text)
    for j in range(start, n):
        if text[j] in _SENTENCE_END_CORE:
            return _extend_cut_to_sentence_closers(text, j + 1)
    return -1


def _split_sentences(text: str) -> list:
    """
    方案B：先句切分（保留句末标点及其后置引号），再按长度拼句。
    """
    text = text.strip()
    if not text:
        return []

    sents = []
    start = 0
    n = len(text)
    i = 0
    while i < n:
        if text[i] in _SENTENCE_END_CORE:
            cut = _extend_cut_to_sentence_closers(text, i + 1)
            seg = text[start:cut].strip()
            if seg:
                sents.append(seg)
            start = cut
            i = cut
            continue
        i += 1

    tail = text[start:].strip()
    if tail:
        # 尾段无句末也先保留，后续由 _force_sentence_ending 统一裁齐
        sents.append(tail)
    return sents


def _normalize_sentence(sentence: str) -> str:
    cur = re.sub(r"\s+", " ", str(sentence or "")).strip()
    if not cur:
        return ""
    return _force_sentence_ending(cur)


def _collect_sentences(text: str) -> list[str]:
    sentences = []
    for sent in _split_sentences(text):
        cur = _normalize_sentence(sent)
        if cur:
            sentences.append(cur)
    return sentences


def _split_long_sentence(sentence: str, max_len: int) -> list:
    """
    严格句边界：即使单句超长也不在句内切分，避免“半句截断”。
    """
    s = sentence.strip()
    return [s] if s else []


def _slice_by_sentence_boundary(
    text: str,
    min_len: int = CHUNK_MIN,
    max_len: int = CHUNK_MAX,
    min_sentences: int = CHUNK_MIN_SENTENCES,
    max_sentences: int = CHUNK_MAX_SENTENCES,
) -> list:
    """
    严格句切分 + 3~5句聚合：
    1) 先按完整句边界切分
    2) chunk 主要按句数控制（3-5句）
    3) 长度阈值仅作为软约束，不会导致句内截断
    """
    text = text.strip()
    if not text:
        return []

    sentences = [s.strip() for s in _split_sentences(text) if s.strip()]
    if not sentences:
        return []

    chunks = []
    cur_sents = []
    cur_len = 0

    def flush_cur():
        nonlocal cur_sents, cur_len
        if cur_sents:
            chunks.append("".join(cur_sents).strip())
        cur_sents = []
        cur_len = 0

    for sent in sentences:
        sent_parts = _split_long_sentence(sent, max_len=max_len)
        for part in sent_parts:
            if not part:
                continue
            part_len = len(part)

            if not cur_sents:
                cur_sents = [part]
                cur_len = part_len
                continue

            next_count = len(cur_sents) + 1
            next_len = cur_len + part_len

            if len(cur_sents) >= max_sentences:
                flush_cur()
                cur_sents = [part]
                cur_len = part_len
                continue

            if next_count >= min_sentences and next_len >= max_len:
                cur_sents.append(part)
                cur_len = next_len
                flush_cur()
                continue

            cur_sents.append(part)
            cur_len = next_len

    if cur_sents:
        # 尾块不足 min_sentences 时，优先并入前一块，避免产生太碎片段
        if chunks and len(cur_sents) < min_sentences:
            chunks[-1] = (chunks[-1] + "".join(cur_sents)).strip()
        else:
            chunks.append("".join(cur_sents).strip())

    return chunks


def _build_chunk_entries(
    sentences: list[str],
    *,
    min_len: int,
    max_len: int,
    min_sentences: int,
    max_sentences: int,
) -> list[dict]:
    if not sentences:
        return []

    entries = []
    cur_sents = []
    start_idx = 0
    cur_len = 0

    def flush_cur():
        nonlocal cur_sents, start_idx, cur_len
        if not cur_sents:
            return
        text = "".join(cur_sents).strip()
        text = _force_sentence_ending(text)
        if text:
            entries.append({
                "text": text,
                "sentence_start": start_idx,
                "sentence_end": start_idx + len(cur_sents) - 1,
                "sentence_count": len(cur_sents),
            })
        cur_sents = []
        cur_len = 0

    for idx, sent in enumerate(sentences):
        part = _normalize_sentence(sent)
        if not part:
            continue
        part_len = len(part)

        if not cur_sents:
            cur_sents = [part]
            start_idx = idx
            cur_len = part_len
            continue

        next_count = len(cur_sents) + 1
        next_len = cur_len + part_len

        if len(cur_sents) >= max_sentences:
            flush_cur()
            cur_sents = [part]
            start_idx = idx
            cur_len = part_len
            continue

        if next_count >= min_sentences and next_len >= max_len:
            cur_sents.append(part)
            cur_len = next_len
            flush_cur()
            continue

        cur_sents.append(part)
        cur_len = next_len

    if cur_sents:
        if entries and len(cur_sents) < min_sentences:
            prev = entries[-1]
            merged_sents = sentences[prev["sentence_start"]:prev["sentence_end"] + 1] + cur_sents
            merged_text = _force_sentence_ending("".join(merged_sents).strip())
            prev["text"] = merged_text
            prev["sentence_end"] = start_idx + len(cur_sents) - 1
            prev["sentence_count"] = prev["sentence_end"] - prev["sentence_start"] + 1
        else:
            flush_cur()

    return entries


def _last_sentence_cut_in_chunk(chunk: str) -> int:
    for i in range(len(chunk) - 1, -1, -1):
        if chunk[i] in _SENTENCE_END_CORE:
            return _extend_cut_to_sentence_closers(chunk, i + 1)
    return -1


def _force_sentence_ending(chunk: str) -> str:
    cur = chunk.strip()
    if not cur:
        return ""
    # 已经是句末（含后置引号/括号）则直接返回
    if cur[-1] in _SENTENCE_END_CORE or cur[-1] in _TRAILING_CLOSERS:
        return cur
    # 回溯到上一个句末，后续舍去
    cut = _last_sentence_cut_in_chunk(cur)
    if cut > 0:
        cur = cur[:cut].strip()
    return cur


def _normalize_chunk_boundaries(chunks: list) -> list:
    normalized = []
    for chunk in chunks:
        cur = chunk.strip()
        if not cur:
            continue
        while normalized and cur and cur[0] in _LEADING_PUNCT_TO_PREV:
            normalized[-1] = (normalized[-1] + cur[0]).strip()
            cur = cur[1:].lstrip()
        while cur and cur[0] in _LEADING_PUNCT_TO_PREV:
            cur = cur[1:].lstrip()
        cur = _force_sentence_ending(cur)
        if cur:
            normalized.append(cur)
    return normalized


def _looks_like_dialogue_heavy(text: str) -> bool:
    dialog = text.count("“") + text.count("”") + text.count("【") + text.count("】")
    return dialog / max(len(text), 1) > 0.02


def _is_paywall_like(text: str) -> bool:
    tail = text[-80:]
    units = _split_units(tail)
    if not units:
        return False
    return any(w in tail for w in PAYWALL_WORDS) and len(units[-1]) <= 32


def _is_conflict_like(text: str) -> bool:
    hit = sum(text.count(w) for w in CONFLICT_WORDS)
    return hit >= 1 and not _looks_like_dialogue_heavy(text)


def _is_pure_action_unit(unit: str) -> bool:
    if not unit or len(unit) >= 16:
        return False
    if not any(v in unit for v in PURE_ACTION_VERBS):
        return False
    if any(w in unit for w in INFO_WORDS):
        return False
    if any(w in unit for w in EMOTION_HINTS):
        return False
    if any(w in unit for w in ['"', "“", "”", "说", "问", "道"]):
        return False
    return True


def _pure_action_ratio(text: str) -> float:
    units = _split_units(text)
    if not units:
        return 0.0
    pure = sum(1 for unit in units if _is_pure_action_unit(unit))
    return pure / max(len(units), 1)


def _dialogue_ratio(text: str) -> float:
    dialog_marks = text.count("“") + text.count("”") + text.count("【") + text.count("】")
    return dialog_marks / max(len(text), 1)


def _tail_is_short_sentence(text: str) -> bool:
    units = _split_units(text[-80:])
    return bool(units) and len(units[-1]) <= 24


def _style_scores(text: str) -> dict:
    dialog_ratio = _dialogue_ratio(text)
    action_hits = sum(text.count(v) for v in ACTION_VERBS)
    emotion_hits = sum(text.count(w) for w in EMOTION_WORDS)
    conflict_hits = sum(text.count(w) for w in CONFLICT_WORDS)
    paywall_hits = sum(text.count(w) for w in PAYWALL_WORDS)
    info_hits = sum(text.count(w) for w in INFO_WORDS)
    exclaim_hits = text.count("！") + text.count("!")
    question_hits = text.count("？") + text.count("?")
    pure_action = _pure_action_ratio(text)

    paywall_score = 0.0
    if paywall_hits:
        paywall_score += 1.2
    if _tail_is_short_sentence(text):
        paywall_score += 0.9
    if text.rstrip().endswith(("？", "?", "！”", "!”")) and paywall_hits:
        paywall_score += 0.4

    conflict_score = conflict_hits * 1.2 + info_hits * 0.25 + exclaim_hits * 0.2
    if dialog_ratio > 0.03:
        conflict_score -= 0.4

    dialogue_score = dialog_ratio * 40
    if any(w in text for w in ["说", "问", "道", "喊", "开口", "冷笑"]):
        dialogue_score += 0.8
    if question_hits >= 2:
        dialogue_score += 0.3

    action_score = action_hits * 0.9 + pure_action * 2.0
    if dialog_ratio > 0.03:
        action_score -= 0.3

    emotion_score = emotion_hits * 1.0 + exclaim_hits * 0.25
    if any(w in text for w in ["眼眶", "鼻尖", "发抖", "哽咽", "窒息", "心口"]):
        emotion_score += 0.8

    return {
        "paywall": paywall_score,
        "conflict": conflict_score,
        "dialogue": dialogue_score,
        "action": action_score,
        "emotion": emotion_score,
        "mixed": 0.1,
    }


def _tag_style(text: str) -> str:
    # 五个标签定义：
    # paywall: 结尾悬念强、短尾句明显
    # conflict: 对抗、揭穿、算账、反击密集
    # dialogue: 对话符号和说话动词明显偏多
    # action: 动作推进明显
    # emotion: 情绪和身体反应明显
    scores = _style_scores(text)
    if _is_paywall_like(text):
        scores["paywall"] += 1.0
    if _is_conflict_like(text):
        scores["conflict"] += 0.8
    best_tag, best_score = max(scores.items(), key=lambda kv: kv[1])
    if best_score < 1.0:
        return "mixed"
    return best_tag


def _is_noise_line(s: str) -> bool:
    if not s:
        return True
    for pat in NOISE_PATTERNS:
        if re.match(pat, s):
            return True
    return False


def _detect_chapter_header(line: str) -> dict | None:
    s = line.strip()
    if not s:
        return None
    for idx, pat in enumerate(CHAPTER_HEADER_PATTERNS):
        m = pat.match(s)
        if not m:
            continue
        chapter_no = (m.group(1) or "").strip() if m.lastindex and m.lastindex >= 1 else ""
        chapter_title = (m.group(2) or "").strip() if m.lastindex and m.lastindex >= 2 else ""

        # 数字行模式做更严格约束，避免把普通内容误判成章节
        if idx == 2:
            if len(s) > 26:
                continue
            if re.search(r"[。！？!?]$", s):
                continue
            if not chapter_no:
                continue
        return {
            "header_line": s,
            "chapter_no": chapter_no,
            "chapter_title": chapter_title,
        }
    return None


def _split_novel_sections(raw_text: str) -> list:
    """
    按“导语/章节”分段：
    - 第一章（或 01/1 章节标记）之前全部归为 intro
    - 章节之间严格隔离，后续 chunk 不跨章节
    """
    lines = raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    sections = []
    current = {
        "section_type": "intro",
        "chapter_no": "",
        "chapter_title": "",
        "header_line": "",
        "lines": [],
    }

    for line in lines:
        header = _detect_chapter_header(line)
        if header:
            if any(x.strip() for x in current["lines"]):
                sections.append(current)
            current = {
                "section_type": "chapter",
                "chapter_no": header["chapter_no"],
                "chapter_title": header["chapter_title"],
                "header_line": header["header_line"],
                "lines": [],
            }
            continue
        current["lines"].append(line)

    if any(x.strip() for x in current["lines"]):
        sections.append(current)

    return sections


def _clean_text(text: str) -> str:
    # 去分隔线、口播、互动类内容（章节分段已在 _split_novel_sections 完成）
    lines = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        s = line.strip()
        if _is_noise_line(s):
            continue
        s = re.sub(r"^[=\-─═—━_*~·•]{3,}\s*", "", s)
        s = re.sub(r"\s*[=\-─═—━_*~·•]{3,}$", "", s)
        s = re.sub(r"^\s*[、，；：:]+\s*", "", s)
        s = s.strip()
        if not s:
            continue
        lines.append(s)
    cleaned = "\n".join([ln for ln in lines if ln])
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = cleaned.strip()
    if cleaned and cleaned[-1] not in _SENTENCE_END_CORE and cleaned[-1] not in _TRAILING_CLOSERS:
        cleaned += "。"
    return cleaned


def _slice_with_overlap(text: str, min_len: int, max_len: int, overlap: int) -> list:
    """保留旧接口兼容性，但不再作为主切片路径。"""
    return _normalize_chunk_boundaries(
        _slice_by_sentence_boundary(text, min_len=min_len, max_len=max_len)
    )


def _title_from_filename(name: str) -> str:
    base = os.path.splitext(name)[0]
    base = re.sub(r"^\d+[_-]?", "", base)
    return base.strip()


def _normalize_chapter_no(value: str) -> str:
    s = str(value or "").strip()
    if not s:
        return ""
    if s.isdigit():
        return str(int(s))
    cn_map = {
        "零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
        "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
    }
    if s in cn_map:
        return str(cn_map[s])
    if len(s) == 2 and s[0] == "十" and s[1] in cn_map:
        return str(10 + cn_map[s[1]])
    if len(s) == 2 and s[1] == "十" and s[0] in cn_map:
        return str(cn_map[s[0]] * 10)
    if len(s) == 3 and s[1] == "十" and s[0] in cn_map and s[2] in cn_map:
        return str(cn_map[s[0]] * 10 + cn_map[s[2]])
    return s

def build_vector_db():
    print("正在初始化本地向量数据库...")
    # 创建本地持久化客户端
    client = chromadb.PersistentClient(path=DB_DIR)
    
    # 使用可控的句向量模型（可通过环境变量 RAG_EMBED_MODEL 指定）
    try:
        print(f"使用嵌入模型：{EMBED_MODEL}")
        print("首次运行可能需要下载模型，请耐心等待…")
        sentence_transformer_ef = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=EMBED_MODEL
        )
        # 触发一次加载，避免进度条卡在 0% 无提示
        _ = sentence_transformer_ef(["warmup"])
    except Exception as e:
        print(f"【错误】嵌入模型加载失败：{e}")
        print("提示：请确认网络可用，或先手动下载模型，再设置 RAG_EMBED_MODEL 指向本地路径。")
        sys.exit(1)
    
    # 创建或获取集合
    if RESET_COLLECTION:
        try:
            client.delete_collection(name=COLLECTION_NAME)
        except Exception:
            pass
    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=sentence_transformer_ef
    )

    documents = []
    metadatas = []
    ids = []
    batch_size = 2000

    def flush_batch(force: bool = False):
        nonlocal documents, metadatas, ids
        if not documents:
            return
        if not force and len(documents) < batch_size:
            return
        collection.add(
            documents=documents,
            metadatas=metadatas,
            ids=ids
        )
        tqdm.write(f"  已写入 {len(documents)} 个片段到向量库")
        documents = []
        metadatas = []
        ids = []
    
    chunk_id = 0
    files_seen = 0
    all_files = sorted([f for f in os.listdir(INPUT_DIR) if f.endswith(".txt")])
    progress = tqdm(all_files, desc="读取小说", unit="篇", mininterval=0.5, dynamic_ncols=True)
    for idx, filename in enumerate(progress, 1):
        filepath = os.path.join(INPUT_DIR, filename)
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            text = f.read()

        files_seen += 1
        title = _title_from_filename(filename)

        sections = _split_novel_sections(text)
        for sec_idx, sec in enumerate(sections):
            cleaned = _clean_text("\n".join(sec["lines"]))
            if not cleaned:
                continue
            chapter_no = _normalize_chapter_no(sec["chapter_no"])
            sentences = _collect_sentences(cleaned)
            if not sentences:
                continue

            for sent_idx, sent in enumerate(sentences):
                style_tag = _tag_style(sent)
                documents.append(sent)
                metadatas.append({
                    "source": filename,
                    "title": title,
                    "chunk_id": chunk_id,
                    "char_len": len(sent),
                    "style_tag": style_tag,
                    "section_type": sec["section_type"],
                    "section_index": sec_idx,
                    "chapter_no": chapter_no,
                    "chapter_title": sec["chapter_title"],
                    "chapter_header": sec["header_line"],
                    "chunk_level": "sentence",
                    "content_role": "intro_sentence" if sec["section_type"] == "intro" else "chapter_sentence",
                    "sentence_index": sent_idx,
                    "sentence_start": sent_idx,
                    "sentence_end": sent_idx,
                    "sentence_count": 1,
                    "is_paywall_candidate": False,
                })
                ids.append(f"chunk_{chunk_id}")
                chunk_id += 1

            chunk_entries = _build_chunk_entries(
                sentences,
                min_len=CHUNK_MIN,
                max_len=CHUNK_MAX,
                min_sentences=CHUNK_MIN_SENTENCES,
                max_sentences=CHUNK_MAX_SENTENCES,
            )
            if sec["section_type"] == "intro" and not chunk_entries:
                chunk_entries = _build_chunk_entries(
                    sentences,
                    min_len=0,
                    max_len=max(CHUNK_MAX, 320),
                    min_sentences=1,
                    max_sentences=INTRO_MAX_SENTENCES,
                )

            total_chunks = len(chunk_entries)
            for order_idx, entry in enumerate(chunk_entries):
                ck = entry["text"]
                if _pure_action_ratio(ck) > 0.60:
                    continue
                is_intro = sec["section_type"] == "intro"
                is_paywall_candidate = (
                    not is_intro
                    and chapter_no == "4"
                    and order_idx >= max(total_chunks - 2, 0)
                )
                style_tag = "paywall" if is_paywall_candidate else _tag_style(ck)
                documents.append(ck)
                metadatas.append({
                    "source": filename,
                    "title": title,
                    "chunk_id": chunk_id,
                    "char_len": len(ck),
                    "style_tag": style_tag,
                    "section_type": sec["section_type"],
                    "section_index": sec_idx,
                    "chapter_no": chapter_no,
                    "chapter_title": sec["chapter_title"],
                    "chapter_header": sec["header_line"],
                    "chunk_level": "intro" if is_intro else "scene",
                    "content_role": (
                        "intro"
                        if is_intro
                        else ("paywall_candidate" if is_paywall_candidate else "chapter_scene")
                    ),
                    "sentence_index": entry["sentence_start"],
                    "sentence_start": entry["sentence_start"],
                    "sentence_end": entry["sentence_end"],
                    "sentence_count": entry["sentence_count"],
                    "is_paywall_candidate": is_paywall_candidate,
                })
                ids.append(f"chunk_{chunk_id}")
                chunk_id += 1

        progress.set_postfix({
            "当前": filename[:12],
            "累计chunk": chunk_id
        })
        if idx % 5 == 0:
            tqdm.write(f"  进度 {idx}/{len(all_files)}，累计 chunk={chunk_id}")
        flush_batch(force=False)

    flush_batch(force=True)
    print(f"入库统计：文件={files_seen} chunk={chunk_id}")
    print("知识库构建完成！")

if __name__ == "__main__":
    build_vector_db()
