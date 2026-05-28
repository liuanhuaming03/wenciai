"""Config-backed formatting and cleanup for generated chapter text.

This module only performs deterministic postprocessing: punctuation cleanup,
sentence-per-line formatting, placeholder removal, and configured low-signal
line cleanup. It does not call an LLM.
"""

import re

def _config_pattern(cfgv, key: str, default: str = "") -> re.Pattern:
    """从配置读取正则片段列表；缺失时使用兼容旧逻辑的默认正则。"""
    try:
        value = cfgv(key, None)
    except Exception:
        value = None
    if isinstance(value, list):
        pattern = "|".join(str(item) for item in value if str(item).strip())
    elif isinstance(value, str) and value.strip():
        pattern = value.strip()
    else:
        pattern = default or r"(?!)"
    try:
        return re.compile(pattern)
    except re.error:
        return re.compile(default or r"(?!)")


def _config_list(cfgv, key: str, default: list) -> list:
    try:
        value = cfgv(key, None)
    except Exception:
        value = None
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return default


def clean_text_whitespace(text: str) -> str:
    """仅做空白与换行规范化，不做词语替换。"""
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"  +", " ", text)).strip()


def remove_ch_heading(text: str) -> str:
    """删除正文中的章节标题标记。"""
    text = re.sub(r"^\s*【?第[一二三四五六七八九十百\d]+章[】]?[^\n]*\n+",
                  "", text, flags=re.MULTILINE)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def format_text(text: str, cfgv) -> str:
    """
    小说排版：
    - 段首缩进由配置 text_format.paragraph_indent 控制
    - 段间空行由配置 text_format.blank_line_between_paragraphs 控制
    - 删除分隔符号行
    """
    indent = cfgv("text_format.paragraph_indent", "")
    blank_between = bool(cfgv("text_format.blank_line_between_paragraphs", True))
    text = re.sub(r"(?m)^\s*[\*\-\#\_]{3,}\s*$", "", text)
    text = re.sub(r"\n{2,}", "\n", text)
    lines = []
    for line in text.splitlines():
        s = line.strip()
        if s:
            lines.append(f"{indent}{s}")
    sep = "\n\n" if blank_between else "\n"
    return sep.join(lines)


def split_line_for_readability(line: str, max_chars: int, punct: str) -> list:
    """将过长句子按标点切成更接近爆款短句节奏的多行。"""
    s = line.strip()
    if not s:
        return []
    if len(s) <= max_chars:
        return [s]
    # 若引号数量不成对，避免切分导致引号断行
    if (s.count("“") != s.count("”")) or (s.count("\"") % 2 != 0):
        return [s]

    out = []
    punct_set = set(punct or "，。！？；")
    while len(s) > max_chars:
        cut = -1
        left_bound = max(int(max_chars * 0.45), 8)
        right_bound = min(max_chars + 10, len(s) - 1)
        for i in range(right_bound, left_bound - 1, -1):
            if s[i] in punct_set:
                cut = i
                break
        if cut == -1:
            cut = max_chars - 1
        seg = s[:cut + 1].strip()
        if seg:
            out.append(seg)
        s = s[cut + 1:].strip()
    if s:
        out.append(s)
    return out


def split_sentences_per_line(line: str) -> list:
    """让一个完整句子独立成行；长句再交给 readability 规则处理。"""
    s = line.strip()
    if not s:
        return []
    if re.match(r"^【[^】\n]{1,220}】$", s):
        return [s]
    if (s.count("“") != s.count("”")) or (s.count("\"") % 2 != 0):
        return [s]

    parts = []
    start = 0
    closers = "”’」』】）》〕）)]"
    sentence_punct = "。！？；"
    for idx, ch in enumerate(s):
        if ch not in sentence_punct:
            continue
        end = idx + 1
        while end < len(s) and s[end] in closers:
            end += 1
        part = s[start:end].strip()
        if part:
            parts.append(part)
        start = end
    tail = s[start:].strip()
    if tail:
        parts.append(tail)
    return parts or [s]


def split_multisentence_dialogue_block(text: str) -> str:
    """把一整段多句对白拆成每句独立引号行。"""
    raw_text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    out: list[str] = []
    i = 0

    def split_quote_content(content: str) -> list[str]:
        content = str(content or "").strip()
        if not content:
            return []
        parts: list[str] = []
        start = 0
        for idx, ch in enumerate(content):
            if ch not in "。！？；":
                continue
            part = content[start:idx + 1].strip()
            if part:
                parts.append(part)
            start = idx + 1
        tail = content[start:].strip()
        if tail:
            parts.append(tail)
        return parts

    def split_quoted(raw: str) -> list[str] | None:
        s = raw.strip()
        if not (s.startswith("“") and s.endswith("”") and s.count("“") == 1 and s.count("”") == 1):
            return None
        parts = split_quote_content(s[1:-1])
        if not parts:
            return [s]
        if len(parts) <= 1:
            return [s]
        return [f"“{part}”" for part in parts]

    def split_inline_quote(match: re.Match) -> str:
        content = match.group(1)
        parts = split_quote_content(content)
        if len(parts) <= 1:
            return match.group(0)
        return "\n".join(f"“{part}”" for part in parts)

    raw_text = re.sub(r"“([^”]{1,900})”", split_inline_quote, raw_text, flags=re.DOTALL)
    src_lines = raw_text.split("\n")

    while i < len(src_lines):
        line = src_lines[i]
        s = line.strip()
        if not s:
            out.append(line)
            i += 1
            continue

        if s.startswith("“") and s.count("“") > s.count("”"):
            block = [s]
            i += 1
            while i < len(src_lines):
                nxt = src_lines[i].strip()
                if nxt:
                    block.append(nxt)
                if "”" in nxt:
                    i += 1
                    break
                i += 1
            joined = "".join(block)
            split_lines = split_quoted(joined)
            out.extend(split_lines or [joined])
            continue

        split_lines = split_quoted(s)
        if split_lines:
            out.extend(split_lines)
        else:
            out.append(line)
        i += 1

    return "\n".join(out)


def split_clauses_per_line(line: str, *, max_chars: int) -> list:
    """把一个句子里连续动作/信息点按逗号拆成短句行。"""
    s = line.strip()
    if not s:
        return []
    if re.match(r"^【[^】\n]{1,220}】$", s):
        return [s]
    if (s.count("“") != s.count("”")) or (s.count("\"") % 2 != 0):
        return [s]
    comma_count = s.count("，") + s.count(",")
    if comma_count <= 0:
        return [s]
    if comma_count < 2 and len(s) <= max_chars:
        return [s]
    parts = [part.strip() for part in re.split(r"(?<=[，,])", s) if part.strip()]
    return parts or [s]


def fix_orphan_quote_lines(lines: list) -> list:
    """把落在下一行开头的收尾引号并回上一行。"""
    if not lines:
        return lines
    out = []
    for line in lines:
        s = line.strip()
        if not s:
            out.append(s)
            continue
        if out and (s.startswith("”") or s.startswith("’")):
            out[-1] = (out[-1].rstrip() + s[0] + s[1:].lstrip()).strip()
            continue
        out.append(s)
    return out


def fix_orphan_bracket_lines(lines: list) -> list:
    """把落在下一行开头的方括号结尾并回上一行。"""
    if not lines:
        return lines
    out = []
    for line in lines:
        s = line.strip()
        if not s:
            out.append(s)
            continue
        if out and s.startswith("】"):
            out[-1] = (out[-1].rstrip() + "】" + s[1:].lstrip()).strip()
            continue
        out.append(s)
    return out


def fix_trailing_comma_lines(lines: list) -> list:
    """
    修复“行尾逗号过多”的问题：
    若某行以逗号结尾且下一行不是明显独立块（如【...】/“...”），则合并两行。
    """
    if not lines:
        return lines
    out = []
    i = 0
    while i < len(lines):
        cur = lines[i].strip()
        if i < len(lines) - 1:
            nxt = lines[i + 1].strip()
            is_block_next = bool(
                re.match(r"^【[^】\n]{1,220}】$", nxt) or
                re.match(r'^[“"][^”"\n]{1,220}[”"]$', nxt)
            )
            if cur.endswith(("，", ",")) and not is_block_next:
                out.append((cur[:-1] + nxt).strip())
                i += 2
                continue
        out.append(cur)
        i += 1
    return out


def normalize_line_end_comma(lines: list) -> list:
    """将行尾逗号统一改为句号，避免段落视觉上悬空。"""
    out = []
    for s in lines:
        t = s.strip()
        if t.endswith(("，", ",")):
            t = t[:-1] + "。"
        out.append(t)
    return out


def remove_atmosphere_filler_lines(lines: list, cfgv) -> list:
    """删除不推进冲突的氛围空镜句，保留带人物/证据/电话等现场压力的环境信息。"""
    if not lines:
        return lines
    atmosphere_re = _config_pattern(
        cfgv,
        "bestseller_format_profile.line_cleanup.atmosphere_patterns",
    )
    keep_re = _config_pattern(
        cfgv,
        "bestseller_format_profile.line_cleanup.atmosphere_keep_patterns",
    )
    out = []
    for line in lines:
        s = str(line or "").strip()
        if atmosphere_re.search(s) and not keep_re.search(s):
            continue
        out.append(line)
    return out


def remove_idle_staging_lines(lines: list, cfgv) -> list:
    """删除无推进的入场摆位、家具摆拍和物件状态收束句。"""
    if not lines:
        return lines
    staging_re = _config_pattern(
        cfgv,
        "bestseller_format_profile.line_cleanup.idle_staging_patterns",
    )
    progress_re = _config_pattern(
        cfgv,
        "bestseller_format_profile.line_cleanup.progress_keep_patterns",
    )
    opening_drop_max = int(cfgv("bestseller_format_profile.line_cleanup.idle_staging_opening_drop_max_index", 2) or 2)
    always_drop_patterns = _config_list(
        cfgv,
        "bestseller_format_profile.line_cleanup.idle_staging_always_drop_patterns",
        [],
    )
    out = []
    for idx, line in enumerate(lines):
        s = str(line or "").strip()
        if staging_re.search(s) and not progress_re.search(s):
            prev_s = str(lines[idx - 1]).strip() if idx > 0 else ""
            next_s = str(lines[idx + 1]).strip() if idx + 1 < len(lines) else ""
            if not progress_re.search(prev_s + next_s):
                continue
            # 开头两行常是摆位铺垫，即使后面有冲突，也删除不影响信息。
            if idx <= opening_drop_max:
                continue
            # 章尾物件状态通常是氛围收束。
            if any(pat in s for pat in always_drop_patterns):
                continue
        out.append(line)
    return out


def normalize_bestseller_format(text: str, cfgv) -> str:
    """
    按爆款格式画像做二次规整：
    - 清除噪音行（分隔线、孤立编号、markdown残留）
    - 长句切分为短句行
    - 对话优先独立成行
    """
    if not cfgv("bestseller_format_profile.enabled", True):
        return text

    if bool(cfgv("bestseller_format_profile.split_multisentence_dialogue", True)):
        text = split_multisentence_dialogue_block(text)

    strip_noise = bool(cfgv("bestseller_format_profile.strip_noise_lines", True))
    remove_number_line = bool(cfgv("bestseller_format_profile.remove_pure_number_lines", True))
    split_long = bool(cfgv("bestseller_format_profile.split_long_lines", True))
    sentence_per_line = bool(cfgv("bestseller_format_profile.sentence_per_line", True))
    clause_per_line = bool(cfgv("bestseller_format_profile.clause_per_line", True))
    max_chars = int(cfgv("bestseller_format_profile.max_line_chars", 28))
    punct = cfgv("bestseller_format_profile.split_punctuation", "。！？；")
    opening_hook = bool(cfgv("bestseller_format_profile.enforce_opening_hook_short_line", True))
    opening_max = int(cfgv("bestseller_format_profile.opening_hook_max_chars", 34))

    noise_patterns = _config_list(cfgv, "bestseller_format_profile.noise_line_patterns", [])

    src_lines = [ln.strip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    merged = []

    for line in src_lines:
        if not line:
            continue
        if strip_noise and any(re.match(p, line) for p in noise_patterns):
            continue
        if remove_number_line and re.match(r"^\d{1,2}[、.．]?$", line):
            continue

        line = re.sub(r"([，。！？；：:])\s*(“[^”\n]{1,120}”)", r"\1\n\2", line)
        chunks = [x.strip() for x in line.split("\n") if x.strip()]

        for chunk in chunks:
            # 短信块保持完整，避免被切分成“【... ”与“】”
            if re.match(r"^【[^】\n]{1,220}】$", chunk):
                merged.append(chunk)
                continue
            sentence_chunks = split_sentences_per_line(chunk) if sentence_per_line else [chunk]
            for sentence_chunk in sentence_chunks:
                clause_chunks = split_clauses_per_line(sentence_chunk, max_chars=max_chars) if clause_per_line else [sentence_chunk]
                for clause_chunk in clause_chunks:
                    if split_long:
                        merged.extend(split_line_for_readability(clause_chunk, max_chars=max_chars, punct=punct))
                    else:
                        merged.append(clause_chunk)

    merged = fix_orphan_quote_lines(merged)
    merged = fix_orphan_bracket_lines(merged)
    merged = remove_atmosphere_filler_lines(merged, cfgv)
    merged = remove_idle_staging_lines(merged, cfgv)

    if opening_hook and merged and len(merged[0]) > opening_max:
        first_split = split_line_for_readability(merged[0], max_chars=opening_max, punct=punct)
        if first_split:
            merged = first_split + merged[1:]

    if bool(cfgv("bestseller_format_profile.merge_trailing_comma_lines", True)):
        merged = fix_trailing_comma_lines(merged)
    if bool(cfgv("bestseller_format_profile.normalize_line_end_comma", True)):
        merged = normalize_line_end_comma(merged)

    return "\n".join(merged).strip()


def normalize_punctuation(text: str, cfgv) -> str:
    """按配置统一标点风格。"""
    if not cfgv("punctuation_rules.enabled", True):
        return text

    if cfgv("punctuation_rules.prefer_chinese_punctuation", True):
        text = re.sub(r"(?<=[\u4e00-\u9fff]),", "，", text)
        text = re.sub(r"(?<=[\u4e00-\u9fff])\.", "。", text)
        text = re.sub(r"(?<=[\u4e00-\u9fff]);", "；", text)
        text = re.sub(r"(?<=[\u4e00-\u9fff]):", "：", text)
        text = re.sub(r"(?<=[\u4e00-\u9fff])\?", "？", text)
        text = re.sub(r"(?<=[\u4e00-\u9fff])!", "！", text)

    if cfgv("punctuation_rules.convert_ascii_quotes", True):
        text = re.sub(r'"([^"\n]{1,120})"', r"“\1”", text)

    if cfgv("punctuation_rules.normalize_ellipsis", True):
        text = re.sub(r"\.{3,}", "……", text)
        text = re.sub(r"…{3,}", "……", text)

    if cfgv("punctuation_rules.collapse_repeated_punct", True):
        text = re.sub(r"[!！]{2,}", "！", text)
        text = re.sub(r"[?？]{2,}", "？", text)
        text = re.sub(r"[。]{2,}", "。", text)
        text = re.sub(r"[，]{2,}", "，", text)

    return text


def normalize_weibo_hotsearch(text: str, cfgv) -> str:
    """
    统一微博热搜格式为：
    微博热搜：#话题#
    """
    if not cfgv("weibo_hotsearch_rules.enabled", True):
        return text

    prefix = cfgv("weibo_hotsearch_rules.prefix", "微博热搜：")
    wrap_hash = bool(cfgv("weibo_hotsearch_rules.wrap_with_hash", True))
    out_lines = []
    for line in text.splitlines():
        s = line.strip()
        if not s or "热搜" not in s or len(s) > 80:
            out_lines.append(line)
            continue

        m_hash = re.search(r"#([^#\n]{1,40})#", s)
        if m_hash:
            topic = m_hash.group(1).strip()
        else:
            m_tail = re.search(r"(?:微博)?热搜(?:榜)?[：:]\s*([^\n]{1,40})", s)
            if m_tail:
                topic = m_tail.group(1).strip(" ：:，。!！？?")
            else:
                topic = s.split("热搜", 1)[-1].strip(" ：:，。!！？?")[:30]

        if topic in {"...", "…", "#...#", "#…#"}:
            continue

        if topic:
            topic_fmt = f"#{topic}#" if wrap_hash else topic
            out_lines.append(f"{prefix}{topic_fmt}")
        else:
            out_lines.append(line)
    return "\n".join(out_lines)


def normalize_system_notice_blocks(text: str, cfgv) -> str:
    """
    统一手机推送/系统通知格式：
    推送弹出来：
    【通知内容】
    """
    if not cfgv("context_format_rules.enabled", True):
        return text
    if not cfgv("context_format_rules.contexts.system_notice.enabled", False):
        return text

    def repl_notice(m):
        prefix = m.group(1).strip()
        content = m.group(2).strip()
        if not content:
            return m.group(0)
        template = str(cfgv("context_format_rules.contexts.system_notice.notice_output_template", "{prefix}\n【{content}】") or "{prefix}\n【{content}】")
        return template.replace("{prefix}", prefix).replace("{content}", content)

    notice_prefix = str(cfgv("context_format_rules.contexts.system_notice.notice_prefix_pattern", "") or "").strip()
    if not notice_prefix:
        return text
    tail_max = int(cfgv("context_format_rules.contexts.system_notice.notice_prefix_tail_max_chars", 24) or 24)
    min_chars = int(cfgv("context_format_rules.contexts.system_notice.quoted_notice_min_chars", 2) or 2)
    max_chars = int(cfgv("context_format_rules.contexts.system_notice.quoted_notice_max_chars", 120) or 120)
    try:
        text = re.sub(
            rf"((?:{notice_prefix})[^\n：:。！？]{{0,{tail_max}}}[：:])\s*[“\"]([^”\"\n]{{{min_chars},{max_chars}}})[”\"]",
            repl_notice,
            text,
        )
    except re.error:
        return text
    return text


def normalize_contextual_blocks(text: str, cfgv) -> str:
    """
    统一“语境化格式”：
    - 聊天/短信/群聊
    - 评论区/弹幕/网友摘录
    - 系统通知/到账提醒
    将这些语境中的引号内容规范为【...】。
    """
    if not cfgv("context_format_rules.enabled", True):
        return text

    rules = cfgv("context_format_rules", {}) or {}
    contexts = rules.get("contexts", {}) or {}
    max_len = int(rules.get("max_block_len", 90))
    normalize_ascii = bool(rules.get("normalize_ascii_square_brackets", True))
    strip_speaker = bool(rules.get("strip_speaker_prefix_in_chat", True))
    always_strip_speaker = bool(rules.get("always_strip_speaker_in_brackets", True))
    clean_empty_paren = bool(rules.get("clean_empty_parentheses", True))
    drop_empty_bracket = bool(rules.get("drop_empty_bracket_lines", True))
    speaker_patterns = rules.get("speaker_prefix_patterns", []) or []
    phone_keywords = rules.get("phone_keywords", []) or []
    phone_window = int(rules.get("phone_window_lines", 5))
    convert_phone_brackets = bool(rules.get("convert_phone_brackets_to_quotes", True))

    states = {k: 0 for k in contexts.keys()}
    phone_mode = 0
    out = []
    lines = text.splitlines()

    def to_bracket(content: str) -> str:
        content = content.strip()
        if not content:
            return ""
        if len(content) > max_len:
            return content
        return f"【{content}】"

    def strip_speaker_prefix(content: str, active_ctx: list, force: bool = False) -> str:
        if not strip_speaker and not force:
            return content
        if not force and "chat" not in active_ctx:
            return content
        s = content.strip()
        for pat in speaker_patterns:
            try:
                ns = re.sub(pat, "", s)
            except re.error:
                continue
            if ns != s:
                return ns.strip()
        return s

    def replace_inline_quotes(s: str) -> str:
        def repl(mo):
            inner = mo.group(1).strip()
            if not inner:
                return mo.group(0)
            return to_bracket(inner)
        return re.sub(r'[“"]([^”"\n]{1,120})[”"]', repl, s)

    for raw in lines:
        s = raw.strip()
        if not s:
            out.append(s)
            for name in states:
                if states[name] > 0:
                    states[name] -= 1
            if phone_mode > 0:
                phone_mode -= 1
            continue

        chat_keywords = []
        if isinstance(contexts.get("chat"), dict) and bool(contexts.get("chat", {}).get("enabled", True)):
            chat_keywords = contexts.get("chat", {}).get("keywords", []) or []
        if chat_keywords and any(k in s for k in chat_keywords):
            phone_mode = 0

        if any(k in s for k in phone_keywords):
            phone_mode = max(phone_mode, phone_window)
        in_phone_scene = phone_mode > 0

        if normalize_ascii and not in_phone_scene:
            m_sq = re.match(r"^\[([^\]\n]{1,120})\]$", s)
            if m_sq:
                active_preview = [name for name, v in states.items() if v > 0]
                inner = strip_speaker_prefix(m_sq.group(1), active_preview)
                s = to_bracket(inner)

        for name, rc in contexts.items():
            if not bool(rc.get("enabled", True)):
                continue
            kws = rc.get("keywords", []) or []
            if any(k in s for k in kws):
                states[name] = max(states[name], int(rc.get("window_lines", 5)))

        active = [name for name, v in states.items() if v > 0]

        if in_phone_scene and convert_phone_brackets:
            s = re.sub(r"【([^】\n]{1,200})】", r"“\1”", s)

        if active and not in_phone_scene:
            for name in active:
                rc = contexts.get(name, {})
                if not bool(rc.get("convert_full_quote_line", True)):
                    continue
                m_full = re.match(r'^[“"]([^”"\n]{1,200})[”"]$', s)
                if m_full:
                    inner = strip_speaker_prefix(m_full.group(1), active)
                    s = to_bracket(inner)
                    break

        if active and not in_phone_scene and ("“" in s or '"' in s):
            for name in active:
                rc = contexts.get(name, {})
                if bool(rc.get("convert_inline_quote", False)):
                    s = replace_inline_quotes(s)
                    s = re.sub(
                        r"【([^】\n]{1,200})】",
                        lambda mo: to_bracket(strip_speaker_prefix(mo.group(1), active)),
                        s,
                    )
                    break

        if active and not in_phone_scene and re.search(r"【[^】\n]{1,200}】", s):
            s = re.sub(
                r"【([^】\n]{1,200})】",
                lambda mo: to_bracket(strip_speaker_prefix(mo.group(1), active)),
                s,
            )

        if not in_phone_scene and not re.match(r"^【[^】\n]{1,120}】$", s):
            for name in active:
                rc = contexts.get(name, {})
                if not bool(rc.get("force_bracket_short_line", False)):
                    continue
                pats = rc.get("line_patterns", []) or []
                if any(re.search(pat, s) for pat in pats):
                    if len(s) <= int(rc.get("force_max_len", max_len)):
                        s = to_bracket(s)
                    break

        if always_strip_speaker and re.search(r"【[^】\n]{1,200}】", s):
            s = re.sub(
                r"【([^】\n]{1,200})】",
                lambda mo: to_bracket(strip_speaker_prefix(mo.group(1), active, force=True)),
                s,
            )
        if clean_empty_paren:
            s = re.sub(r"[（(][\s\u3000]*[）)]", "", s)
        if drop_empty_bracket and re.match(r"^【\s*】$", s):
            s = ""
        out.append(s)
        for name in states:
            if states[name] > 0:
                states[name] -= 1
        if phone_mode > 0:
            phone_mode -= 1

    return "\n".join(out)


def postprocess_text(text: str, cfgv) -> str:
    text = normalize_punctuation(text, cfgv)
    text = normalize_weibo_hotsearch(text, cfgv)
    text = normalize_system_notice_blocks(text, cfgv)
    text = normalize_contextual_blocks(text, cfgv)
    text = normalize_bestseller_format(text, cfgv)
    return format_text(text, cfgv)
