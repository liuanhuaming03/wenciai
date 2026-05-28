// Archived: not used by current generation chain.
// The active workflow loads frontend/js/workflow/*.js from index.html.

// ========================================
// 文辞AI - 前端主逻辑（合并改编设定页版本）
// ========================================

// API 基地址：自动检测环境，本地开发用 localhost，生产环境为空（同域 Nginx 代理）
const API_BASE = (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1') ? 'http://localhost:5002' : '';

let graphChart = null;
let originalGraphChart = null;
let newGraphChart = null;

const GROUP_COLOR_POOL = ["#00d4ff", "#ff006e", "#ffbe0b", "#8892a4", "#00f5d4", "#b24bff", "#39ff14", "#fb5607", "#8338ec", "#3a86ff"];
const TOTAL_STEPS = 8;
const TOTAL_PROGRESS_STEPS = 4;
const MAX_GENRE_SELECTION = 1;

const WORLDVIEW_OPTIONS_MAP = {
    "现代": "现代", "都市": "现代", "职场": "现代", "校园": "现代", "当代": "现代",
    "年代": "年代", "民国": "年代", "建国": "年代",
    "古代": "古代", "宫廷": "古代", "江湖": "古代", "王朝": "古代",
    "未来": "未来", "科幻": "未来", "末世": "未来", "星际": "未来",
    "玄幻": "玄幻", "仙侠": "玄幻", "修真": "玄幻", "奇幻": "玄幻",
};

const workflowState = {
    rawNovelText: "",
    splitterResultText: "",
    originalOutlineText: "",
    parsedOutline: null,
    relationshipData: null,
    metadata: null,
    outlineAnalysis: null,
    selectedWorldview: "",
    availableGenres: [],
    selectedGenres: [],
    targetAudience: "",
    selectedScenes: [],
    recommendedScenes: [],
    environmentResult: null,
    characterResult: null,
    storylineResult: null,
    finalFramework: null,
    generatedNovel: null,
    chapterDrafts: [],
    selectedDraftChapter: 1,
    autoFollowDraftChapter: true,
    writeJobId: "",
    writeJobStatus: "idle",
    writePollBusy: false,
    writePollTimer: null,
    writeLastNotifiedStatus: "",
    currentStep: 1,
    selectedCoreScene: "",
    keptOriginalScene: false,
    keptOriginalCharacters: false,
    keptOriginalWorldview: false,
    keptOriginalGenre: false,
    newCharacterBios: null,
    newOutlineText: "",
    isHistoryReferenceExpanded: false,
    historicalReferenceDates: [],
    historicalReferenceBooks: [],
    historicalReferenceDetail: null,
    selectedHistoricalDate: "",
    selectedHistoricalBookId: "",
};

// ========================================
// 粒子背景
// ========================================
function initParticles() {
    const canvas = document.getElementById("particles-canvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    function resize() { canvas.width = window.innerWidth; canvas.height = window.innerHeight; }
    resize();
    window.addEventListener("resize", resize);
    class Particle {
        constructor() { this.reset(); }
        reset() {
            this.x = Math.random() * canvas.width; this.y = Math.random() * canvas.height;
            this.size = Math.random() * 2 + 0.5; this.speedX = (Math.random() - 0.5) * 0.5;
            this.speedY = (Math.random() - 0.5) * 0.5; this.opacity = Math.random() * 0.5 + 0.1;
            this.color = Math.random() > 0.5 ? "0, 212, 255" : "0, 245, 212";
        }
        update() { this.x += this.speedX; this.y += this.speedY; if (this.x < 0 || this.x > canvas.width) this.speedX *= -1; if (this.y < 0 || this.y > canvas.height) this.speedY *= -1; }
        draw() { ctx.beginPath(); ctx.arc(this.x, this.y, this.size, 0, Math.PI * 2); ctx.fillStyle = `rgba(${this.color}, ${this.opacity})`; ctx.fill(); }
    }
    const count = Math.min(80, Math.floor(window.innerWidth * window.innerHeight / 15000));
    const particles = Array.from({ length: count }, () => new Particle());
    function animate() {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        particles.forEach((p) => { p.update(); p.draw(); });
        for (let i = 0; i < particles.length; i += 1) {
            for (let j = i + 1; j < particles.length; j += 1) {
                const dx = particles[i].x - particles[j].x; const dy = particles[i].y - particles[j].y;
                const d = Math.sqrt(dx * dx + dy * dy);
                if (d < 150) { ctx.beginPath(); ctx.moveTo(particles[i].x, particles[i].y); ctx.lineTo(particles[j].x, particles[j].y); ctx.strokeStyle = `rgba(0, 212, 255, ${(1 - d / 150) * 0.15})`; ctx.lineWidth = 0.5; ctx.stroke(); }
            }
        }
        requestAnimationFrame(animate);
    }
    animate();
}

// ========================================
// 通用工具
// ========================================
function getEl(id) { return document.getElementById(id); }

function showToast(msg, isSuccess = false) {
    const toast = getEl("error-toast"); const msgEl = getEl("error-msg");
    const iconEl = toast.querySelector(".error-icon");
    iconEl.textContent = isSuccess ? "✓" : "⚠"; msgEl.textContent = msg;
    toast.style.display = "flex";
    toast.style.borderColor = isSuccess ? "#00f5d4" : "rgba(255, 0, 110, 0.3)";
    toast.style.color = isSuccess ? "#00f5d4" : "";
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => { toast.style.display = "none"; }, isSuccess ? 2500 : 4000);
}
function showError(msg) { showToast(msg, false); }
function showSuccess(msg) { showToast(msg, true); }

function downloadTextAsTxt(text, filename) {
    const blob = new Blob([text], { type: "text/plain;charset=utf-8" }); const url = URL.createObjectURL(blob);
    const a = document.createElement("a"); a.href = url; a.download = filename;
    document.body.appendChild(a); a.click(); document.body.removeChild(a); URL.revokeObjectURL(url);
}

function showPageLoading(text = "AI 正在处理中...") {
    const overlay = getEl("page-loading"); const textEl = getEl("page-loading-text"); const bar = getEl("page-progress-bar");
    textEl.textContent = text; overlay.style.display = "flex"; bar.style.width = "0%";
    let progress = 0;
    window._pageLoadingInterval = setInterval(() => { progress += Math.random() * 12; if (progress > 90) progress = 90; bar.style.width = `${progress}%`; }, 500);
}
function hidePageLoading() {
    if (window._pageLoadingInterval) clearInterval(window._pageLoadingInterval);
    const bar = getEl("page-progress-bar"); bar.style.width = "100%";
    setTimeout(() => { getEl("page-loading").style.display = "none"; }, 250);
}

async function postJSON(url, payload) {
    const res = await fetch(API_BASE + appendUserQuery(url), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload), credentials: "include" });
    const data = await res.json(); if (!res.ok || data.error) throw new Error(data.error || "请求失败"); return data;
}

function copyTextFromTextarea(id) {
    const el = getEl(id); if (!el) return;
    navigator.clipboard.writeText(el.value || "").then(() => showSuccess("已复制到剪贴板")).catch(() => showError("复制失败，请手动复制"));
}

function escapeHTML(str) { const div = document.createElement("div"); div.textContent = String(str || ""); return div.innerHTML; }

function resetDownstreamFromWorldview() {
    workflowState.availableGenres = []; workflowState.selectedGenres = []; workflowState.targetAudience = "";
    workflowState.selectedScenes = []; workflowState.recommendedScenes = [];
    workflowState.environmentResult = null; workflowState.characterResult = null; workflowState.storylineResult = null;
    workflowState.finalFramework = null; workflowState.generatedNovel = null; workflowState.chapterDrafts = [];
    workflowState.selectedDraftChapter = 1; workflowState.autoFollowDraftChapter = true;
    workflowState.writeJobId = ""; workflowState.writeJobStatus = "idle"; workflowState.writeLastNotifiedStatus = "";
    workflowState.selectedCoreScene = ""; workflowState.keptOriginalScene = false;
    workflowState.keptOriginalCharacters = false; workflowState.newCharacterBios = null; workflowState.newOutlineText = "";
    stopWriteJobPolling();
    if (getEl("genre-user-note")) getEl("genre-user-note").value = "";
    // 重置题材区域
    const genreContainer = getEl("genre-selection");
    if (genreContainer) genreContainer.innerHTML = "";
    const placeholder = getEl("genre-placeholder");
    if (placeholder) placeholder.style.display = "block";
    const preview = getEl("selected-genres-preview");
    if (preview) preview.style.display = "none";
    const genreCount = getEl("selected-genre-count");
    if (genreCount) genreCount.textContent = "已选 0 / 1";
    // 重置audience下拉
    const audienceSelect = getEl("audience-select");
    if (audienceSelect) audienceSelect.selectedIndex = 0;
    // 重置skip info
    const skipGenreInfo = getEl("skip-genre-info");
    if (skipGenreInfo) skipGenreInfo.classList.remove("is-visible");
    const skipSceneInfo = getEl("skip-scene-info");
    if (skipSceneInfo) skipSceneInfo.classList.remove("is-visible");
    // 重置场景匹配区域
    const matchedArea = getEl("matched-scenes-area");
    if (matchedArea) matchedArea.style.display = "none";
    updateAdaptationConfirmButton();
}

function hideResultSections() {
    ["environment-candidates-area", "scene-recommendation-card", "character-result-card",
     "storyline-result-card", "framework-result-card", "novel-generation-card",
     "generated-novel-card", "new-outline-result-card"].forEach((id) => {
        const el = getEl(id); if (el) el.style.display = "none";
    });
}

function getCurrentOutlineText() {
    return (getEl("input-outline-text")?.value || workflowState.originalOutlineText || workflowState.splitterResultText || "").trim();
}
function getCurrentFrameworkText() {
    return (getEl("rewrite-framework-text")?.value || workflowState.finalFramework?.final_text || getEl("new-outline-text")?.value || "").trim();
}
function countDraftChars(text) { return String(text || "").replace(/\s+/g, "").length; }

function stopWriteJobPolling() {
    if (workflowState.writePollTimer) { clearInterval(workflowState.writePollTimer); workflowState.writePollTimer = null; }
    workflowState.writePollBusy = false;
}
function getPreferredFollowChapter() {
    const running = workflowState.generatedNovel?.current_chapter;
    if (running) return Number(running);
    const latestCompleted = [...workflowState.chapterDrafts].filter((item) => String(item.text || "").trim()).sort((a, b) => Number(b.chapter) - Number(a.chapter))[0];
    return latestCompleted ? Number(latestCompleted.chapter) : 1;
}
function updateChapterFollowButton() {
    const btn = getEl("chapter-follow-toggle-btn"); if (!btn) return;
    const textEl = btn.querySelector(".btn-text"); if (!textEl) return;
    textEl.textContent = workflowState.autoFollowDraftChapter ? "自动跟随生成中" : "恢复跟随生成";
}
function toggleChapterAutoFollow() {
    workflowState.autoFollowDraftChapter = !workflowState.autoFollowDraftChapter;
    if (workflowState.autoFollowDraftChapter) {
        workflowState.selectedDraftChapter = getPreferredFollowChapter();
        renderChapterDraftList(); renderChapterEditor();
        showSuccess("已恢复跟随当前生成章节");
    } else { showSuccess("已锁定当前查看章节，后续生成不会自动跳转"); }
    updateChapterFollowButton();
}
function ensureChapterDrafts(count = 10) {
    const total = Math.max(1, Number(count) || 10);
    if (workflowState.chapterDrafts.length === total) return;
    workflowState.chapterDrafts = Array.from({ length: total }, (_, idx) => {
        const existing = workflowState.chapterDrafts[idx];
        return existing || { chapter: idx + 1, status: "pending", plot: "", emotion: "", hook: "", text: "", generatedText: "", wordCount: 0, edited: false };
    });
}
function getChapterDraft(chapterNo) { return workflowState.chapterDrafts.find((item) => Number(item.chapter) === Number(chapterNo)) || null; }
function getMergedNovelDraftText() {
    const title = (getEl("generated-novel-title")?.textContent || getEl("novel-title-input")?.value || inferNovelTitle() || "改编新小说").trim();
    const filled = workflowState.chapterDrafts.filter((item) => String(item.text || "").trim());
    if (!filled.length) return "";
    const blocks = filled.map((item) => `第${item.chapter}章\n\n${item.text}`);
    return `${title}\n\n${blocks.join("\n\n" + "─".repeat(20) + "\n\n")}`;
}
function updateMergedNovelPreview() {
    const mergedText = getMergedNovelDraftText();
    if (getEl("generated-novel-text")) getEl("generated-novel-text").value = mergedText;
    const totalWords = workflowState.chapterDrafts.reduce((sum, item) => sum + countDraftChars(item.text || ""), 0);
    if (getEl("generated-novel-word-count")) getEl("generated-novel-word-count").textContent = `${totalWords} 字`;
    if (mergedText) getEl("generated-novel-card").style.display = "block";
}
function renderChapterDraftList() {
    const container = getEl("chapter-draft-list"); if (!container) return; container.innerHTML = "";
    workflowState.chapterDrafts.forEach((item) => {
        const button = document.createElement("button"); button.type = "button"; button.className = "chapter-draft-item";
        if (Number(item.chapter) === Number(workflowState.selectedDraftChapter)) button.classList.add("is-active");
        const statusClass = item.edited ? "is-edited" : item.status === "completed" ? "is-completed" : item.status === "generating" ? "is-generating" : "";
        const statusText = item.edited ? "已修改" : item.status === "completed" ? "已完成" : item.status === "generating" ? "生成中" : "待生成";
        button.innerHTML = `<div class="chapter-draft-item__title">第${item.chapter}章</div><div class="chapter-draft-item__meta">${escapeHTML((item.plot || "尚未开始生成").slice(0, 24))}</div><span class="chapter-draft-item__status ${statusClass}">${statusText}</span>`;
        button.addEventListener("click", () => { workflowState.autoFollowDraftChapter = false; workflowState.selectedDraftChapter = item.chapter; renderChapterDraftList(); renderChapterEditor(); updateChapterFollowButton(); });
        container.appendChild(button);
    });
}
function renderChapterEditor() {
    const draft = getChapterDraft(workflowState.selectedDraftChapter) || workflowState.chapterDrafts[0]; if (!draft) return;
    if (getEl("chapter-editor-title")) getEl("chapter-editor-title").value = `第${draft.chapter}章`;
    if (getEl("chapter-editor-word-count")) getEl("chapter-editor-word-count").value = `${countDraftChars(draft.text || "")} 字`;
    if (getEl("chapter-editor-text") && getEl("chapter-editor-text") !== document.activeElement) getEl("chapter-editor-text").value = draft.text || "";
    const metaParts = [];
    if (draft.plot) metaParts.push(`剧情：${draft.plot}`); if (draft.emotion) metaParts.push(`情绪：${draft.emotion}`);
    if (draft.hook) metaParts.push(`钩子：${draft.hook}`); if (draft.edited) metaParts.push("当前章节已手动修改");
    if (getEl("chapter-editor-meta")) getEl("chapter-editor-meta").textContent = metaParts.join(" · ") || "生成后可在这里实时查看并修改每章正文";
}
function copyCurrentChapterDraft() {
    const draft = getChapterDraft(workflowState.selectedDraftChapter);
    if (!draft || !String(draft.text || "").trim()) return showError("当前章节还没有可复制的内容");
    navigator.clipboard.writeText(draft.text || "").then(() => showSuccess(`第${draft.chapter}章已复制到剪贴板`)).catch(() => showError("复制失败"));
}
function applyWriteJobStatus(job) {
    workflowState.writeJobStatus = job.status || "running"; workflowState.generatedNovel = job;
    ensureChapterDrafts(job.chapter_count || (job.chapters || []).length || 10);
    (job.chapters || []).forEach((chapterData) => {
        const chapter = getChapterDraft(chapterData.chapter); if (!chapter) return;
        chapter.status = chapterData.status || chapter.status; chapter.plot = chapterData.plot || chapter.plot;
        chapter.emotion = chapterData.emotion || chapter.emotion; chapter.hook = chapterData.hook || chapter.hook;
        chapter.wordCount = Number(chapterData.word_count || chapter.wordCount || 0);
        chapter.checkpointPath = chapterData.checkpoint_path || chapter.checkpointPath || "";
        chapter.summary = chapterData.summary || chapter.summary || {};
        const incomingText = String(chapterData.text || "");
        if (incomingText) { chapter.generatedText = incomingText; if (!chapter.edited || !String(chapter.text || "").trim()) chapter.text = incomingText; }
    });
    if (workflowState.autoFollowDraftChapter) workflowState.selectedDraftChapter = getPreferredFollowChapter();
    else if (!getChapterDraft(workflowState.selectedDraftChapter)?.text) {
        const firstCompleted = workflowState.chapterDrafts.find((item) => String(item.text || "").trim());
        if (firstCompleted) workflowState.selectedDraftChapter = firstCompleted.chapter;
    }
    getEl("novel-generation-card").style.display = "block";
    if (getEl("novel-job-status")) getEl("novel-job-status").textContent = job.current_stage || job.status || "进行中";
    if (getEl("novel-job-progress")) getEl("novel-job-progress").textContent = `${job.completed_chapters || 0} / ${job.chapter_count || workflowState.chapterDrafts.length}`;
    if (getEl("novel-job-current-chapter")) getEl("novel-job-current-chapter").textContent = job.current_chapter ? `第 ${job.current_chapter} 章` : "—";
    if (getEl("generated-novel-title")) getEl("generated-novel-title").textContent = job.title || inferNovelTitle();
    if (getEl("generated-novel-output-path")) getEl("generated-novel-output-path").textContent = job.output_path || "生成中";
    renderChapterDraftList(); renderChapterEditor(); updateChapterFollowButton(); updateMergedNovelPreview();
    if (job.status === "completed" && workflowState.writeLastNotifiedStatus !== "completed") { workflowState.writeLastNotifiedStatus = "completed"; showSuccess("整本小说已逐章生成完成"); }
    else if (job.status === "error" && workflowState.writeLastNotifiedStatus !== "error") { workflowState.writeLastNotifiedStatus = "error"; showError(job.error || "正文生成失败"); }
}
async function pollWriteJobStatus(jobId) {
    if (!jobId || workflowState.writePollBusy) return; workflowState.writePollBusy = true;
    try {
        const res = await fetch(API_BASE + appendUserQuery(`/api/pipeline/write/status/${jobId}`), { credentials: "include" }); const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || "获取正文生成状态失败");
        applyWriteJobStatus(data);
        if (data.status === "completed" || data.status === "error") stopWriteJobPolling();
    } catch (err) { stopWriteJobPolling(); showError(err.message || "获取正文生成状态失败"); }
    finally { workflowState.writePollBusy = false; }
}
function startWriteJobPolling(jobId) { stopWriteJobPolling(); workflowState.writeJobId = jobId; pollWriteJobStatus(jobId); workflowState.writePollTimer = setInterval(() => pollWriteJobStatus(jobId), 1800); }

function syncRewriteFrameworkInput() {
    const rewriteInput = getEl("rewrite-framework-text"); if (!rewriteInput) return;
    const currentText = rewriteInput.value.trim();
    const sourceText = (workflowState.finalFramework?.final_text || workflowState.newOutlineText || getEl("new-outline-text")?.value || "").trim();
    if (!currentText && sourceText) rewriteInput.value = sourceText;
}
function useCurrentFrameworkForWriting() {
    const sourceText = (workflowState.finalFramework?.final_text || workflowState.newOutlineText || getEl("new-outline-text")?.value || "").trim();
    if (!sourceText) return showError("当前工作流里还没有可带入的最终框架");
    getEl("rewrite-framework-text").value = sourceText;
    workflowState.finalFramework = workflowState.finalFramework || {};
    workflowState.finalFramework.final_text = sourceText;
    if (getEl("novel-title-input") && !getEl("novel-title-input").value.trim()) getEl("novel-title-input").value = inferNovelTitle();
    showSuccess("已带入当前内容，可以直接生成正文");
}

// ========================================
// 模块入口 & 步骤切换
// ========================================
// 新步骤映射: 1=拆解, 2=拆解输入, 3=人物关系(跳过), 4=合并设定页, 5=人物替换, 6=新大纲, 7=AI重写

function enterModule(module) {
    if (module === "split") { switchToStep(1); getEl("raw-novel-text")?.focus(); showSuccess("已进入 AI拆解模块"); return; }
    if (module === "adapt") {
        if (workflowState.outlineAnalysis || workflowState.relationshipData) {
            const lastStep = workflowState.currentStep;
            if (lastStep >= 4 && lastStep <= 6) switchToStep(lastStep);
            else switchToStep(4);
            showSuccess("已回到 AI改编模块，继续当前进度");
        } else { switchToStep(2); getEl("input-outline-text")?.focus(); showSuccess("已进入 AI改编模块，请粘贴或上传拆解稿"); }
        return;
    }
    if (module === "write") {
        syncRewriteFrameworkInput(); switchToStep(7); getEl("rewrite-framework-text")?.focus();
        if (getCurrentFrameworkText()) showSuccess("已进入 AI重写模块，可以直接生成正文");
        else showSuccess("已进入 AI重写模块，请先粘贴或上传最终框架");
        return;
    }
    if (module === "intro") {
        enterIntroEdit(); showSuccess("已进入 导语优化模块"); return;
    }
}

function getProgressStepForStage(step) {
    if (step <= 1) return 1;
    if (step <= 6) return 2;
    if (step <= 7) return 3;
    return 4;
}

function updateAdaptationSubsteps(step) {
    const container = getEl("adaptation-substeps");
    if (container) {
        const isAdaptationStage = step >= 2 && step <= 6;
        container.classList.toggle("is-visible", isAdaptationStage);
        container.classList.toggle("is-muted", !isAdaptationStage);
    }
    document.querySelectorAll(".progress-substep").forEach((node) => {
        const stage = Number(node.dataset.stage);
        node.classList.remove("is-active", "is-done");
        if (step >= 7) { node.classList.add("is-done"); return; }
        if (step > stage) node.classList.add("is-done");
        else if (step === stage) node.classList.add("is-active");
    });
}

function switchToStep(step) {
    workflowState.currentStep = step;
    const progressStep = getProgressStepForStage(step);
    document.querySelectorAll(".progress-step").forEach((node) => {
        const n = Number(node.dataset.step);
        node.classList.remove("is-active", "is-done");
        if (n < progressStep) node.classList.add("is-done");
        else if (n === progressStep) node.classList.add("is-active");
    });
    updateAdaptationSubsteps(step);
    if (step === 7) syncRewriteFrameworkInput();
    for (let i = 1; i <= TOTAL_STEPS; i += 1) {
        const el = getEl(`stage-${i}`);
        if (el) el.style.display = i === step ? "block" : "none";
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
}

function renderHistoryReferencePanel() {
    const panel = getEl("history-reference-panel");
    const toggle = getEl("history-reference-toggle");
    if (!panel || !toggle) return;
    const expanded = Boolean(workflowState.isHistoryReferenceExpanded);
    panel.style.display = expanded ? "block" : "none";
    toggle.setAttribute("aria-expanded", expanded ? "true" : "false");
    toggle.classList.toggle("is-active", expanded);
}

function renderHistoryReferenceStatus() {
    const dateEl = getEl("history-reference-current-date");
    const bookEl = getEl("history-reference-current-book");
    const autoStatusEl = getEl("history-reference-auto-status");
    if (dateEl) dateEl.textContent = workflowState.selectedHistoricalDate || "未选择";
    if (bookEl) bookEl.textContent = workflowState.historicalReferenceDetail?.title || "未选择";
    if (autoStatusEl) {
        if (workflowState.historicalReferenceDates.length) {
            autoStatusEl.textContent = "当前展示的是已落盘的历史爆款参考数据。";
        } else {
            autoStatusEl.textContent = "近一周暂无可用的历史爆款参考数据。";
        }
    }
}

function toggleHistoryReferencePanel() {
    workflowState.isHistoryReferenceExpanded = !workflowState.isHistoryReferenceExpanded;
    renderHistoryReferencePanel();
}

function closeHistoryReferencePanel() {
    if (!workflowState.isHistoryReferenceExpanded) return;
    workflowState.isHistoryReferenceExpanded = false;
    renderHistoryReferencePanel();
}

function renderHistoryReferenceDates() {
    const container = getEl("history-reference-dates");
    if (!container) return;
    const dates = workflowState.historicalReferenceDates || [];
    if (!dates.length) {
        container.innerHTML = '<div class="history-reference-empty">近一周暂无可用历史爆款参考</div>';
        renderHistoryReferenceStatus();
        return;
    }
    container.innerHTML = dates.map((item) => `
        <button
            type="button"
            class="history-reference-item ${workflowState.selectedHistoricalDate === item.date ? "is-active" : ""}"
            onclick="selectHistoricalDate('${escapeHTML(item.date)}')"
        >
            <span class="history-reference-item__title">${escapeHTML(item.date)}</span>
            <span class="history-reference-item__meta">${escapeHTML(item.available_count + " 本")}${item.is_priority ? " · 前一日" : ""}</span>
        </button>
    `).join("");
}

function renderHistoryReferenceBooks() {
    const container = getEl("history-reference-books");
    if (!container) return;
    const books = workflowState.historicalReferenceBooks || [];
    if (!workflowState.selectedHistoricalDate) {
        container.innerHTML = '<div class="history-reference-empty">请先选择日期</div>';
        renderHistoryReferenceStatus();
        return;
    }
    if (!books.length) {
        container.innerHTML = '<div class="history-reference-empty">该日期暂无已拆解完成的历史爆款</div>';
        renderHistoryReferenceStatus();
        return;
    }
    container.innerHTML = books.map((item) => `
        <button
            type="button"
            class="history-reference-item ${workflowState.selectedHistoricalBookId === item.book_id ? "is-active" : ""}"
            onclick="selectHistoricalBook('${escapeHTML(item.book_id)}')"
        >
            <span class="history-reference-item__title">TOP${escapeHTML(String(item.rank))} · ${escapeHTML(item.title)}</span>
            <span class="history-reference-item__meta">书籍ID：${escapeHTML(item.book_id)}</span>
        </button>
    `).join("");
}

function renderHistoryReferenceDetail() {
    const preview = getEl("history-reference-preview");
    const fillBtn = getEl("history-reference-fill-btn");
    const goBtn = getEl("history-reference-go-step2-btn");
    const detail = workflowState.historicalReferenceDetail;
    if (!preview || !fillBtn || !goBtn) return;
    if (!detail || !detail.split_result) {
        preview.value = "";
        fillBtn.disabled = true;
        goBtn.disabled = true;
        renderHistoryReferenceStatus();
        return;
    }
    preview.value = detail.split_result;
    fillBtn.disabled = false;
    goBtn.disabled = false;
    renderHistoryReferenceStatus();
}

async function loadHistoricalReferenceDates(options = {}) {
    const { preserveSelection = true, silent = false } = options;
    const previousDate = preserveSelection ? workflowState.selectedHistoricalDate : "";
    const previousBookId = preserveSelection ? workflowState.selectedHistoricalBookId : "";
    try {
        const res = await fetch(`${API_BASE}/api/history_reference/dates?max_days=7`);
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || "加载日期失败");
        workflowState.historicalReferenceDates = data.dates || [];
        renderHistoryReferenceDates();
        if (workflowState.historicalReferenceDates.length) {
            const targetDate = workflowState.historicalReferenceDates.some((item) => item.date === previousDate)
                ? previousDate
                : workflowState.historicalReferenceDates[0].date;
            await selectHistoricalDate(targetDate, { preferredBookId: previousBookId, silent: true });
        } else {
            workflowState.selectedHistoricalDate = "";
            workflowState.selectedHistoricalBookId = "";
            workflowState.historicalReferenceDetail = null;
            renderHistoryReferenceBooks();
            renderHistoryReferenceDetail();
        }
    } catch (err) {
        if (!silent) showError(err.message || "历史爆款参考加载失败");
    }
}

async function selectHistoricalDate(dateText, options = {}) {
    const { preferredBookId = "", silent = false } = options;
    workflowState.selectedHistoricalDate = dateText;
    workflowState.selectedHistoricalBookId = "";
    workflowState.historicalReferenceBooks = [];
    workflowState.historicalReferenceDetail = null;
    renderHistoryReferenceDates();
    renderHistoryReferenceBooks();
    renderHistoryReferenceDetail();
    try {
        const res = await fetch(`${API_BASE}/api/history_reference/books?date=${encodeURIComponent(dateText)}`);
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || "加载书单失败");
        workflowState.historicalReferenceBooks = data.books || [];
        renderHistoryReferenceBooks();
        if (workflowState.historicalReferenceBooks.length) {
            const targetBookId = workflowState.historicalReferenceBooks.some((item) => item.book_id === preferredBookId)
                ? preferredBookId
                : workflowState.historicalReferenceBooks[0].book_id;
            await selectHistoricalBook(targetBookId, { silent: true });
        }
    } catch (err) {
        if (!silent) showError(err.message || "加载历史爆款书单失败");
    }
}

async function selectHistoricalBook(bookId, options = {}) {
    const { silent = false } = options;
    workflowState.selectedHistoricalBookId = bookId;
    workflowState.historicalReferenceDetail = null;
    renderHistoryReferenceBooks();
    renderHistoryReferenceDetail();
    try {
        const dateText = workflowState.selectedHistoricalDate;
        const res = await fetch(`${API_BASE}/api/history_reference/detail?date=${encodeURIComponent(dateText)}&book_id=${encodeURIComponent(bookId)}`);
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || "加载详情失败");
        workflowState.historicalReferenceDetail = data;
        renderHistoryReferenceDetail();
    } catch (err) {
        if (!silent) showError(err.message || "加载历史爆款详情失败");
    }
}

function fillHistoricalReferenceToStep2() {
    const detail = workflowState.historicalReferenceDetail;
    if (!detail?.split_result) return showError("请先选择一份历史爆款拆解框架");
    getEl("input-outline-text").value = detail.split_result;
    workflowState.originalOutlineText = detail.split_result;
    showSuccess(`已填入《${detail.title || "历史爆款"}》的拆解框架`);
}

function goToStep2WithHistoricalReference() {
    fillHistoricalReferenceToStep2();
    switchToStep(2);
    getEl("input-outline-text")?.focus();
}

function hideRelationshipResult() {
    const card = getEl("step1-relationship-card");
    if (card) card.style.display = "none";
    if (graphChart) {
        graphChart.dispose();
        graphChart = null;
    }
}

function renderRelationshipResult(data) {
    const characters = data.characters || [];
    const relationships = data.relationships || [];
    const groups = new Set(characters.map((c) => c.group || "未分组"));
    getEl("stat-characters").textContent = characters.length;
    getEl("stat-relations").textContent = relationships.length;
    getEl("stat-groups").textContent = groups.size;
    getEl("relationship-summary-text").textContent = data.relationship_summary || "";
    getEl("step1-relationship-card").style.display = "block";
    if (graphChart) {
        graphChart.dispose();
        graphChart = null;
    }
    graphChart = renderRelationshipGraph("graph-chart", data);
}

// ========================================
// 元数据
// ========================================
async function loadWorkflowMetadata() {
    try { const res = await fetch(API_BASE + "/api/workflow/metadata"); workflowState.metadata = await res.json(); }
    catch { workflowState.metadata = { loaded: false, worldviews: ["现代", "年代", "古代", "未来", "玄幻"], worldview_genre_mapping: {}, worldview_scene_mapping: {}, all_scenes: [], scene_library: [] }; }
}

// ========================================
// 上传
// ========================================
function initFileUpload() {
    function bindFileInput(inputId, targetId) {
        const fileInput = getEl(inputId); if (!fileInput) return;
        fileInput.addEventListener("change", (e) => {
            const file = e.target.files[0]; if (!file) return;
            const reader = new FileReader();
            reader.onload = (ev) => { const target = getEl(targetId); if (target) target.value = ev.target.result; showSuccess(`已加载文件：${file.name}`); };
            reader.readAsText(file);
        });
    }
    bindFileInput("upload-raw-file", "raw-novel-text");
    bindFileInput("upload-txt-file", "input-outline-text");
    bindFileInput("upload-framework-file", "rewrite-framework-text");
}

// ========================================
// Step 1: AI 拆解
// ========================================
async function splitNovelStep() {
    const rawText = getEl("raw-novel-text").value.trim();
    if (!rawText) return showError("请先粘贴原始小说正文");
    showPageLoading("AI 正在拆解原文，生成标准化框架...");
    try {
        const data = await postJSON("/api/pipeline/split", { text: rawText });
        workflowState.rawNovelText = rawText;
        workflowState.splitterResultText = data.split_result || data.result || "";
        getEl("input-outline-text").value = workflowState.splitterResultText;
        switchToStep(2); showSuccess("拆解完成，请检查结果后进入改编工作流");
    } catch (err) { showError(err.message || "拆解失败"); }
    finally { hidePageLoading(); }
}

// ========================================
// Step 2: 进入改编工作流
// ========================================
async function analyzeOutlineStep() {
    const text = getEl("input-outline-text").value.trim();
    if (!text) return showError("请输入爆款小说拆解结果");
    showPageLoading("AI 正在解析拆解结构 + 分析元信息...");
    try {
        const data = await postJSON("/api/workflow/analyze_outline", { text });
        workflowState.originalOutlineText = text;
        workflowState.parsedOutline = data.parsed_outline || {};
        workflowState.relationshipData = data.relationship_data || null;
        workflowState.outlineAnalysis = data.outline_analysis || {};
        workflowState.splitterResultText = text;

        if (workflowState.relationshipData?.characters?.length) {
            renderRelationshipResult(workflowState.relationshipData);
        } else {
            hideRelationshipResult();
            showError("人物关系数据为空，可能解析异常。");
        }

        // 直接到合并设定页(stage-4)
        switchToStep(4);

        // 填充原始场景信息
        const analysis = workflowState.outlineAnalysis || {};
        const originalScene = analysis.original_core_scene || "未知";
        getEl("original-scene-text").textContent = originalScene;

        // 如果分析出了世界观，自动预选下拉
        const analysisWv = analysis.original_worldview;
        if (analysisWv) {
            const matched = WORLDVIEW_OPTIONS_MAP[analysisWv] || null;
            if (matched) {
                workflowState.selectedWorldview = matched;
                const wvSelect = getEl("worldview-select");
                if (wvSelect) { wvSelect.value = matched; }
                renderGenreOptions(matched);
            }
        }

        showSuccess("解析+元信息分析完成，请配置改编设定");
    } catch (err) { showError(err.message || "解析失败"); }
    finally { hidePageLoading(); }
}

async function parseOutlineStep() { return analyzeOutlineStep(); }

// ========================================
// Step 3: 人物关系确认 (保留但跳过)
// ========================================
function confirmRelationships() { switchToStep(4); showSuccess("已进入改编设定"); }

// ========================================
// Step 4: 合并设定页 — 世界观+题材+男女频+场景
// ========================================

// 世界观下拉变更
function onWorldviewSelectChange(selectEl) {
    const val = selectEl.value;
    if (!val) return;
    workflowState.selectedWorldview = val;
    workflowState.keptOriginalWorldview = false;
    workflowState.selectedGenres = [];
    workflowState.keptOriginalGenre = false;
    getEl("skip-worldview-info").classList.remove("is-visible");
    getEl("skip-genre-info").classList.remove("is-visible");
    renderGenreOptions(val);
    updateAdaptationConfirmButton();
}

function keepOriginalWorldview() {
    const parsed = workflowState.parsedOutline || {};
    const analysis = workflowState.outlineAnalysis || {};
    const originalWv = analysis.original_worldview || parsed.worldview || parsed["原始小说的世界观"] || "";
    const matched = WORLDVIEW_OPTIONS_MAP[originalWv] || originalWv || "现代";
    workflowState.selectedWorldview = matched;
    workflowState.keptOriginalWorldview = true;
    const wvSelect = getEl("worldview-select");
    if (wvSelect) wvSelect.value = matched;
    getEl("skip-worldview-value").textContent = `${originalWv || "未识别"} → ${matched}`;
    getEl("skip-worldview-info").classList.add("is-visible");
    renderGenreOptions(matched);
    updateAdaptationConfirmButton();
    showSuccess(`保持原始世界观：${matched}`);
}

// 题材渲染
function renderGenreOptions(worldview) {
    const mapping = workflowState.metadata?.worldview_genre_mapping || {};
    const genres = mapping[worldview] || ["家庭", "职场", "校园", "悬疑", "言情"];
    workflowState.availableGenres = genres;
    const container = getEl("genre-selection");
    container.innerHTML = "";
    genres.forEach((genre) => {
        const div = document.createElement("div");
        div.className = "genre-tag";
        div.dataset.value = genre;
        div.textContent = genre;
        div.addEventListener("click", () => selectGenre(genre, div));
        container.appendChild(div);
    });
    // 隐藏placeholder，显示题材列表
    const placeholder = getEl("genre-placeholder");
    if (placeholder) placeholder.style.display = "none";
    getEl("selected-genre-count").textContent = `已选 ${workflowState.selectedGenres.length} / ${MAX_GENRE_SELECTION}`;
}

function selectGenre(genre, el) {
    const idx = workflowState.selectedGenres.indexOf(genre);
    if (idx >= 0) {
        workflowState.selectedGenres.splice(idx, 1);
        el.classList.remove("genre-tag--selected");
    } else {
        if (workflowState.selectedGenres.length >= MAX_GENRE_SELECTION) {
            const oldGenre = workflowState.selectedGenres.shift();
            document.querySelectorAll(".genre-tag").forEach((t) => { if (t.dataset.value === oldGenre) t.classList.remove("genre-tag--selected"); });
        }
        workflowState.selectedGenres.push(genre);
        el.classList.add("genre-tag--selected");
    }
    workflowState.keptOriginalGenre = false;
    getEl("skip-genre-info").classList.remove("is-visible");
    getEl("selected-genre-count").textContent = `已选 ${workflowState.selectedGenres.length} / ${MAX_GENRE_SELECTION}`;
    const previewBox = getEl("selected-genres-preview");
    const tagsContainer = getEl("selected-genres-tags");
    if (workflowState.selectedGenres.length > 0) {
        previewBox.style.display = "block";
        tagsContainer.innerHTML = workflowState.selectedGenres.map((g) => `<span class="selected-tag">${g}</span>`).join("");
    } else { previewBox.style.display = "none"; }
    updateAdaptationConfirmButton();
}

function keepOriginalGenre() {
    const parsed = workflowState.parsedOutline || {};
    const analysis = workflowState.outlineAnalysis || {};
    const originalGenre = analysis.original_genre || parsed.genre || parsed["题材"] || "";
    const originalAudience = analysis.original_audience || parsed.audience || parsed["频道"] || "";
    workflowState.keptOriginalGenre = true;
    if (originalGenre) {
        let matchedGenre = originalGenre;
        let matched = false;
        const allTags = document.querySelectorAll(".genre-tag");
        // 精确匹配
        allTags.forEach((tag) => {
            if (tag.dataset.value === originalGenre) matched = true;
        });
        // 模糊匹配：子串包含
        if (!matched) {
            allTags.forEach((tag) => {
                if (matched) return;
                const v = tag.dataset.value || "";
                if (v.includes(originalGenre) || originalGenre.includes(v)) {
                    matchedGenre = v;
                    matched = true;
                }
            });
        }
        // 模糊匹配：共同字符最多
        if (!matched && allTags.length > 0) {
            let bestScore = 0, bestVal = "";
            allTags.forEach((tag) => {
                const v = tag.dataset.value || "";
                let score = 0;
                for (const ch of originalGenre) { if (v.includes(ch)) score++; }
                if (score > bestScore) { bestScore = score; bestVal = v; }
            });
            if (bestScore >= 2) { matchedGenre = bestVal; matched = true; }
        }
        workflowState.selectedGenres = [matchedGenre];
        allTags.forEach((tag) => {
            tag.classList.toggle("genre-tag--selected", tag.dataset.value === matchedGenre);
        });
        if (!matched) {
            console.warn(`[keepOriginalGenre] 无法匹配题材 "${originalGenre}"，请手动选择`);
            allTags.forEach((tag) => tag.classList.remove("genre-tag--selected"));
            workflowState.selectedGenres = [];
        }
    }
    if (originalAudience) {
        workflowState.targetAudience = originalAudience;
        const audienceSelect = getEl("audience-select");
        if (audienceSelect) audienceSelect.value = originalAudience;
    }
    getEl("skip-genre-value").textContent = `题材：${originalGenre || "未知"} | 频道：${originalAudience || "未知"}`;
    getEl("skip-genre-info").classList.add("is-visible");
    updateAdaptationConfirmButton();
    showSuccess(`保持原始题材：${originalGenre || "未知"} / ${originalAudience || "未知"}`);
}

// 男女频下拉变更
function onAudienceSelectChange(selectEl) {
    workflowState.targetAudience = selectEl.value;
    updateAdaptationConfirmButton();
}

// 核心场景
function keepOriginalScene() {
    const analysis = workflowState.outlineAnalysis || {};
    const originalScene = analysis.original_core_scene || "";
    if (!originalScene) return showError("未找到原始核心场景信息");
    workflowState.selectedCoreScene = originalScene;
    workflowState.keptOriginalScene = true;
    getEl("skip-scene-value").textContent = originalScene;
    getEl("skip-scene-info").classList.add("is-visible");
    getEl("matched-scenes-area").style.display = "none";
    updateAdaptationConfirmButton();
    showSuccess("已保持原始核心场景");
}

async function matchScenesFromLibrary() {
    const analysis = workflowState.outlineAnalysis || {};
    const originalScene = analysis.original_core_scene || "";
    const worldview = workflowState.selectedWorldview || "";
    showPageLoading("正在从场景库匹配相似场景...");
    try {
        const data = await postJSON("/api/workflow/match_scenes", { original_scene: originalScene, worldview: worldview, top_k: 10 });
        const container = getEl("new-scene-selection");
        container.innerHTML = "";
        (data.matched_scenes || []).forEach(scene => {
            const el = document.createElement("div");
            el.className = "scene-option";
            el.dataset.value = scene.name || scene.scene_name || "";
            el.innerHTML = `<div class="scene-option__name">${escapeHTML(scene.name || scene.scene_name || "")}</div>`;
            el.addEventListener("click", () => {
                const sceneName = scene.name || scene.scene_name || "";
                workflowState.selectedCoreScene = sceneName;
                workflowState.keptOriginalScene = false;
                getEl("skip-scene-info").classList.remove("is-visible");
                document.querySelectorAll("#new-scene-selection .scene-option").forEach(opt => {
                    opt.classList.toggle("scene-option--selected", opt.dataset.value === sceneName);
                });
                updateAdaptationConfirmButton();
            });
            container.appendChild(el);
        });
        getEl("matched-scenes-area").style.display = "block";
        showSuccess(`匹配到 ${(data.matched_scenes || []).length} 个相似场景`);
    } catch (err) { showError(err.message || "场景匹配失败"); }
    finally { hidePageLoading(); }
}

// 统一确认按钮状态
function updateAdaptationConfirmButton() {
    const btn = getEl("confirm-adaptation-btn");
    if (!btn) return;
    const hasWorldview = !!workflowState.selectedWorldview;
    const hasGenre = workflowState.selectedGenres.length > 0;
    const hasAudience = !!workflowState.targetAudience;
    const hasScene = !!workflowState.selectedCoreScene;
    btn.disabled = !(hasWorldview && hasGenre && hasAudience && hasScene);
}

// 统一确认
function confirmAdaptationSettings() {
    if (!workflowState.selectedWorldview) return showError("请先选择世界观");
    if (!workflowState.selectedGenres.length) return showError("请至少选择一个题材");
    if (!workflowState.targetAudience) return showError("请选择目标读者");
    if (!workflowState.selectedCoreScene) return showError("请选择核心场景");

    // stage-5 初始化：清空编辑框，隐藏各区域
    getEl("original-characters-display").value = "";
    getEl("original-characters-display").readOnly = false;
    getEl("generated-characters-area").style.display = "none";
    getEl("skip-character-info").classList.remove("is-visible");
    getEl("name-replace-tool").style.display = "none";
    getEl("confirm-character-btn").disabled = true;
    workflowState.keptOriginalCharacters = false;
    workflowState.newCharacterBios = null;

    switchToStep(5);
    showSuccess("改编设定已确认，请选择人物方案");
}

// ========================================
// Step 5: 人物信息替换
// ========================================
function keepOriginalCharacters() {
    // 从原始大纲提取人物小传
    let charText = "";
    if (workflowState.originalOutlineText) {
        const match = workflowState.originalOutlineText.match(/【六、人物小传】([\s\S]*?)(?=【七、|$)/);
        if (match) charText = match[1].trim();
    }
    if (!charText) {
        const parsed = workflowState.parsedOutline || {};
        const originalCharacters = parsed.character_biographies || parsed.character_bios || parsed["人设传记"] || parsed["人物小传"] || parsed["六、人物小传"] || parsed.characters || "";
        charText = typeof originalCharacters === "string" ? originalCharacters : JSON.stringify(originalCharacters, null, 2);
    }
    if (!charText.trim()) return showError("未找到原始人物小传信息");

    // 填入编辑框
    getEl("original-characters-display").value = charText;
    getEl("original-characters-display").readOnly = false;

    workflowState.keptOriginalCharacters = true;
    workflowState.newCharacterBios = charText;

    // 隐藏AI生成区域、隐藏skip-info-box、隐藏姓名替换工具
    getEl("generated-characters-area").style.display = "none";
    getEl("skip-character-info").classList.remove("is-visible");
    getEl("name-replace-tool").style.display = "none";

    getEl("confirm-character-btn").disabled = false;
    showSuccess("已填入原始人物小传，可编辑后确认");
}

async function generateCandidateCharacters() {
    const originalChars = getEl("original-characters-display").value || "";
    const worldview = workflowState.selectedWorldview || "";
    const genre = workflowState.selectedGenres[0] || "";
    const audience = workflowState.targetAudience || "";
    const scene = workflowState.selectedCoreScene || "";
    showPageLoading("AI 正在生成候选人物小传...");
    try {
        const data = await postJSON("/api/workflow/generate_characters", {
            original_characters: originalChars, worldview, genre, audience, core_scene: scene,
            original_outline: workflowState.originalOutlineText || "",
        });
        const newBios = data.character_bios || data.new_characters || "";
        const bioText = typeof newBios === "string" ? newBios : JSON.stringify(newBios, null, 2);
        getEl("new-character-bios").value = bioText;
        getEl("generated-characters-area").style.display = "block";
        getEl("name-replace-tool").style.display = "block";
        workflowState.keptOriginalCharacters = false;
        workflowState.newCharacterBios = bioText;
        getEl("skip-character-info").classList.remove("is-visible");
        getEl("confirm-character-btn").disabled = false;
        showSuccess("候选人物小传已生成，可编辑后确认");
    } catch (err) { showError(err.message || "人物生成失败"); }
    finally { hidePageLoading(); }
}

function confirmCharacters() {
    if (workflowState.keptOriginalCharacters) {
        // 保持原样模式：从编辑框获取最新内容（用户可能编辑过）
        const editedOriginal = getEl("original-characters-display")?.value || "";
        if (editedOriginal.trim()) workflowState.newCharacterBios = editedOriginal;
    } else {
        const edited = getEl("new-character-bios")?.value || "";
        if (edited.trim()) workflowState.newCharacterBios = edited;
    }
    if (!workflowState.newCharacterBios) return showError("请先选择人物方案");
    // 填充 stage-6 的选择汇总
    getEl("outline-worldview-label").textContent = workflowState.selectedWorldview || "—";
    getEl("outline-genre-label").textContent = workflowState.selectedGenres.join("、") || "—";
    getEl("outline-audience-label").textContent = workflowState.targetAudience || "—";
    getEl("outline-scene-label").textContent = workflowState.selectedCoreScene || "—";
    switchToStep(6);
    showSuccess("人物已确认，请生成新大纲");
}

// ========================================
// Step 6: 新大纲生成
// ========================================
async function generateNewOutline() {
    const allOriginal = workflowState.keptOriginalWorldview && workflowState.keptOriginalGenre && workflowState.keptOriginalScene && workflowState.keptOriginalCharacters;
    if (allOriginal) {
        workflowState.newOutlineText = workflowState.originalOutlineText;
        getEl("new-outline-text").value = workflowState.originalOutlineText;
        getEl("new-outline-result-card").style.display = "block";
        showSuccess("全部保持原样，已输出原始大纲"); return;
    }
    showPageLoading("AI 正在生成新大纲...");
    try {
        const data = await postJSON("/api/workflow/generate_new_outline", {
            original_outline: workflowState.originalOutlineText || "",
            parsed_outline: workflowState.parsedOutline || {},
            worldview: workflowState.selectedWorldview || "",
            genre: workflowState.selectedGenres[0] || "",
            audience: workflowState.targetAudience || "",
            core_scene: workflowState.selectedCoreScene || "",
            character_bios: workflowState.newCharacterBios || "",
            kept_original_worldview: workflowState.keptOriginalWorldview,
            kept_original_genre: workflowState.keptOriginalGenre,
            kept_original_scene: workflowState.keptOriginalScene,
            kept_original_characters: workflowState.keptOriginalCharacters,
        });
        const outlineText = data.final_text || data.new_outline || data.outline || "";
        workflowState.newOutlineText = outlineText;
        getEl("new-outline-text").value = outlineText;
        getEl("new-outline-result-card").style.display = "block";
        showSuccess("新大纲已生成，可编辑后确认进入正文生成");
    } catch (err) { showError(err.message || "新大纲生成失败"); }
    finally { hidePageLoading(); }
}

function goToWritingStepFromOutline() {
    const outlineText = getEl("new-outline-text")?.value || workflowState.newOutlineText || "";
    if (!outlineText.trim()) return showError("请先生成新大纲");
    workflowState.newOutlineText = outlineText;
    workflowState.finalFramework = workflowState.finalFramework || {};
    workflowState.finalFramework.final_text = outlineText;
    switchToStep(7);
    showSuccess("已进入正文生成步骤");
}

// ========================================
// Step 7: AI重写 / 正文生成
// ========================================
function inferNovelTitle() {
    const parsed = workflowState.parsedOutline || {};
    return parsed.title || parsed["标题"] || parsed["小说标题"] || "";
}

function downloadFrameworkAsTxt() {
    const text = getCurrentFrameworkText();
    if (!text) return showError("还没有可导出的框架文本");
    downloadTextAsTxt(text, "最终框架.txt"); showSuccess("框架已导出为 .txt 文件");
}

async function generateNovelFromFramework() {
    const frameworkText = getEl("rewrite-framework-text")?.value?.trim() || "";
    if (!frameworkText) return showError("请先粘贴或带入最终框架");
    const title = getEl("novel-title-input")?.value?.trim() || inferNovelTitle() || "";
    const enablePolish = getEl("novel-enable-polish")?.checked ?? true;
    showPageLoading("正在启动逐章小说生成...");
    try {
        const data = await postJSON("/api/pipeline/write/start", { framework_text: frameworkText, title, enable_polish: enablePolish });
        const jobId = data.job_id; if (!jobId) throw new Error("未返回 job_id");
        workflowState.writeJobId = jobId; workflowState.writeJobStatus = "running"; workflowState.writeLastNotifiedStatus = "";
        ensureChapterDrafts(data.chapter_count || 10); renderChapterDraftList(); renderChapterEditor();
        getEl("novel-generation-card").style.display = "block";
        startWriteJobPolling(jobId); showSuccess("正文生成任务已启动，章节将依次生成");
    } catch (err) { showError(err.message || "正文生成启动失败"); }
    finally { hidePageLoading(); }
}

function downloadGeneratedNovelAsTxt() {
    const text = getMergedNovelDraftText();
    if (!text) return showError("还没有可导出的正文");
    const title = getEl("generated-novel-title")?.textContent || inferNovelTitle() || "改编新小说";
    downloadTextAsTxt(text, `${title}.txt`); showSuccess("正文已导出为 .txt 文件");
}

// ========================================
// 人物关系图谱渲染 (保留)
// ========================================
function renderRelationshipGraph(container, data) {
    if (!data || !data.characters || !container) return;
    const chartDom = typeof container === "string" ? getEl(container) : container;
    if (!chartDom) return;
    const chart = echarts.init(chartDom);
    const groups = [...new Set(data.characters.map((c) => c.group || "默认"))];
    const nodes = data.characters.map((c) => ({
        name: c.name, symbolSize: c.importance === "主角" ? 50 : c.importance === "重要" ? 35 : 25,
        category: groups.indexOf(c.group || "默认"),
        itemStyle: { color: GROUP_COLOR_POOL[groups.indexOf(c.group || "默认") % GROUP_COLOR_POOL.length] },
        label: { show: true, fontSize: 12, color: "#e0e6ed" },
    }));
    const links = (data.relationships || []).map((r) => ({
        source: r.source, target: r.target,
        label: { show: true, formatter: r.relation || "", fontSize: 10, color: "#8892a4" },
        lineStyle: { color: "#334155", width: 1.5, curveness: 0.2 },
    }));
    const categories = groups.map((g, i) => ({ name: g, itemStyle: { color: GROUP_COLOR_POOL[i % GROUP_COLOR_POOL.length] } }));
    chart.setOption({
        backgroundColor: "transparent",
        tooltip: { trigger: "item", backgroundColor: "#1a2332", borderColor: "#334155", textStyle: { color: "#e0e6ed" } },
        legend: { data: groups, textStyle: { color: "#8892a4" }, top: 10 },
        series: [{ type: "graph", layout: "force", data: nodes, links, categories, roam: true, force: { repulsion: 300, edgeLength: [100, 200] }, emphasis: { focus: "adjacency", lineStyle: { width: 3 } } }],
    });
    window.addEventListener("resize", () => chart.resize());
    return chart;
}

// ========================================
// 批量姓名替换
// ========================================
function batchReplaceName() {
    const oldName = getEl("old-name-input")?.value?.trim();
    const newName = getEl("new-name-input")?.value?.trim();
    if (!oldName) return showError("请输入要替换的原始姓名");
    if (!newName) return showError("请输入新姓名");
    if (oldName === newName) return showError("新旧姓名相同，无需替换");
    const regex = new RegExp(oldName.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "g");
    let totalCount = 0;
    const originalEl = getEl("original-characters-display");
    if (originalEl && originalEl.value.includes(oldName)) {
        const matches = originalEl.value.match(regex); const count = matches ? matches.length : 0;
        originalEl.value = originalEl.value.replace(regex, newName); totalCount += count;
    }
    const newBiosEl = getEl("new-character-bios");
    if (newBiosEl && newBiosEl.value.includes(oldName)) {
        const matches = newBiosEl.value.match(regex); const count = matches ? matches.length : 0;
        newBiosEl.value = newBiosEl.value.replace(regex, newName); totalCount += count;
    }
    if (workflowState.newCharacterBios && typeof workflowState.newCharacterBios === "string") {
        workflowState.newCharacterBios = workflowState.newCharacterBios.replace(regex, newName);
    }
    const resultEl = getEl("name-replace-result");
    if (resultEl) {
        if (totalCount > 0) { resultEl.textContent = `✓ 已将「${oldName}」替换为「${newName}」，共替换 ${totalCount} 处`; resultEl.className = "name-replace-result is-success"; }
        else { resultEl.textContent = `未找到「${oldName}」，请检查姓名是否正确`; resultEl.className = "name-replace-result is-empty"; }
    }
    if (totalCount > 0) showSuccess(`已替换 ${totalCount} 处「${oldName}」→「${newName}」`);
    else showError(`未找到「${oldName}」`);
}

// ========================================
// 章节编辑器事件
// ========================================
function initChapterEditorEvents() {
    const editor = getEl("chapter-editor-text"); if (!editor) return;
    editor.addEventListener("input", () => {
        const draft = getChapterDraft(workflowState.selectedDraftChapter); if (!draft) return;
        draft.text = editor.value; draft.edited = true;
        if (getEl("chapter-editor-word-count")) getEl("chapter-editor-word-count").value = `${countDraftChars(draft.text)} 字`;
        renderChapterDraftList(); updateMergedNovelPreview();
    });
}

// ========================================
// DOMContentLoaded
// ========================================
document.addEventListener("DOMContentLoaded", () => {
    initParticles();
    initFileUpload();
    initChapterEditorEvents();
    loadWorkflowMetadata();
    renderHistoryReferencePanel();
    renderHistoryReferenceStatus();
    loadHistoricalReferenceDates({ preserveSelection: false, silent: true });
    hideRelationshipResult();
    switchToStep(1);
});
