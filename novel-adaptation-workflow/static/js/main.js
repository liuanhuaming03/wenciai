// ========================================
// 文辞AI - 前端主逻辑
// ========================================

let graphChart = null;
let originalGraphChart = null;
let newGraphChart = null;

const GROUP_COLOR_POOL = ["#00d4ff", "#ff006e", "#ffbe0b", "#8892a4", "#00f5d4", "#b24bff", "#39ff14", "#fb5607", "#8338ec", "#3a86ff"];
const TOTAL_STEPS = 9;
const TOTAL_PROGRESS_STEPS = 3;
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
    // 新增状态字段
    selectedCoreScene: "",
    keptOriginalScene: false,
    keptOriginalCharacters: false,
    keptOriginalWorldview: false,
    keptOriginalGenre: false,
    newCharacterBios: null,
    newOutlineText: "",
};

// ========================================
// 粒子背景
// ========================================
function initParticles() {
    const canvas = document.getElementById("particles-canvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    function resize() {
        canvas.width = window.innerWidth;
        canvas.height = window.innerHeight;
    }
    resize();
    window.addEventListener("resize", resize);

    class Particle {
        constructor() { this.reset(); }
        reset() {
            this.x = Math.random() * canvas.width;
            this.y = Math.random() * canvas.height;
            this.size = Math.random() * 2 + 0.5;
            this.speedX = (Math.random() - 0.5) * 0.5;
            this.speedY = (Math.random() - 0.5) * 0.5;
            this.opacity = Math.random() * 0.5 + 0.1;
            this.color = Math.random() > 0.5 ? "0, 212, 255" : "0, 245, 212";
        }
        update() {
            this.x += this.speedX;
            this.y += this.speedY;
            if (this.x < 0 || this.x > canvas.width) this.speedX *= -1;
            if (this.y < 0 || this.y > canvas.height) this.speedY *= -1;
        }
        draw() {
            ctx.beginPath();
            ctx.arc(this.x, this.y, this.size, 0, Math.PI * 2);
            ctx.fillStyle = `rgba(${this.color}, ${this.opacity})`;
            ctx.fill();
        }
    }

    const count = Math.min(80, Math.floor(window.innerWidth * window.innerHeight / 15000));
    const particles = Array.from({ length: count }, () => new Particle());

    function animate() {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        particles.forEach((p) => {
            p.update();
            p.draw();
        });
        for (let i = 0; i < particles.length; i += 1) {
            for (let j = i + 1; j < particles.length; j += 1) {
                const dx = particles[i].x - particles[j].x;
                const dy = particles[i].y - particles[j].y;
                const d = Math.sqrt(dx * dx + dy * dy);
                if (d < 150) {
                    ctx.beginPath();
                    ctx.moveTo(particles[i].x, particles[i].y);
                    ctx.lineTo(particles[j].x, particles[j].y);
                    ctx.strokeStyle = `rgba(0, 212, 255, ${(1 - d / 150) * 0.15})`;
                    ctx.lineWidth = 0.5;
                    ctx.stroke();
                }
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
    const toast = getEl("error-toast");
    const msgEl = getEl("error-msg");
    const iconEl = toast.querySelector(".error-icon");
    iconEl.textContent = isSuccess ? "✓" : "⚠";
    msgEl.textContent = msg;
    toast.style.display = "flex";
    toast.style.borderColor = isSuccess ? "#00f5d4" : "rgba(255, 0, 110, 0.3)";
    toast.style.color = isSuccess ? "#00f5d4" : "";
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => {
        toast.style.display = "none";
    }, isSuccess ? 2500 : 4000);
}

function showError(msg) { showToast(msg, false); }
function showSuccess(msg) { showToast(msg, true); }

function downloadTextAsTxt(text, filename) {
    const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
}

function showPageLoading(text = "AI 正在处理中...") {
    const overlay = getEl("page-loading");
    const textEl = getEl("page-loading-text");
    const bar = getEl("page-progress-bar");
    textEl.textContent = text;
    overlay.style.display = "flex";
    bar.style.width = "0%";
    let progress = 0;
    window._pageLoadingInterval = setInterval(() => {
        progress += Math.random() * 12;
        if (progress > 90) progress = 90;
        bar.style.width = `${progress}%`;
    }, 500);
}

function hidePageLoading() {
    if (window._pageLoadingInterval) clearInterval(window._pageLoadingInterval);
    const bar = getEl("page-progress-bar");
    bar.style.width = "100%";
    setTimeout(() => {
        getEl("page-loading").style.display = "none";
    }, 250);
}

async function postJSON(url, payload) {
    const res = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok || data.error) throw new Error(data.error || "请求失败");
    return data;
}

function copyTextFromTextarea(id) {
    const el = getEl(id);
    if (!el) return;
    navigator.clipboard.writeText(el.value || "")
        .then(() => showSuccess("已复制到剪贴板"))
        .catch(() => showError("复制失败，请手动复制"));
}

function stringifyMappingRules(rules = []) {
    if (!Array.isArray(rules)) return "";
    return rules.map((r, i) => (
        `${i + 1}. 原元素：${r.original_element || ""}\n新元素：${r.new_element || ""}\n逻辑说明：${r.logic || ""}`
    )).join("\n\n");
}

function escapeHTML(str) {
    const div = document.createElement("div");
    div.textContent = String(str || "");
    return div.innerHTML;
}

function resetDownstreamFromWorldview() {
    workflowState.availableGenres = [];
    workflowState.selectedGenres = [];
    workflowState.targetAudience = "";
    workflowState.selectedScenes = [];
    workflowState.recommendedScenes = [];
    workflowState.environmentResult = null;
    workflowState.characterResult = null;
    workflowState.storylineResult = null;
    workflowState.finalFramework = null;
    workflowState.generatedNovel = null;
    workflowState.chapterDrafts = [];
    workflowState.selectedDraftChapter = 1;
    workflowState.autoFollowDraftChapter = true;
    workflowState.writeJobId = "";
    workflowState.writeJobStatus = "idle";
    workflowState.writeLastNotifiedStatus = "";
    workflowState.selectedCoreScene = "";
    workflowState.keptOriginalScene = false;
    workflowState.keptOriginalCharacters = false;
    workflowState.newCharacterBios = null;
    workflowState.newOutlineText = "";
    stopWriteJobPolling();
    if (getEl("genre-user-note")) getEl("genre-user-note").value = "";
    hideResultSections();
}

function resetDownstreamFromGenres() {
    workflowState.selectedScenes = [];
    workflowState.recommendedScenes = [];
    workflowState.environmentResult = null;
    workflowState.characterResult = null;
    workflowState.storylineResult = null;
    workflowState.finalFramework = null;
    workflowState.generatedNovel = null;
    workflowState.chapterDrafts = [];
    workflowState.selectedDraftChapter = 1;
    workflowState.autoFollowDraftChapter = true;
    workflowState.writeJobId = "";
    workflowState.writeJobStatus = "idle";
    workflowState.writeLastNotifiedStatus = "";
    workflowState.selectedCoreScene = "";
    workflowState.keptOriginalScene = false;
    workflowState.keptOriginalCharacters = false;
    workflowState.newCharacterBios = null;
    workflowState.newOutlineText = "";
    stopWriteJobPolling();
    hideResultSections();
}

function hideResultSections() {
    [
        "environment-candidates-area",
        "scene-recommendation-card",
        "character-result-card",
        "storyline-result-card",
        "framework-result-card",
        "novel-generation-card",
        "generated-novel-card",
        "new-outline-result-card",
    ].forEach((id) => {
        const el = getEl(id);
        if (el) el.style.display = "none";
    });
}

function getCurrentOutlineText() {
    return (getEl("input-outline-text")?.value || workflowState.originalOutlineText || workflowState.splitterResultText || "").trim();
}

function getCurrentFrameworkText() {
    return (getEl("rewrite-framework-text")?.value
        || workflowState.finalFramework?.final_text
        || getEl("new-outline-text")?.value
        || "").trim();
}

function countDraftChars(text) {
    return String(text || "").replace(/\s+/g, "").length;
}

function stopWriteJobPolling() {
    if (workflowState.writePollTimer) {
        clearInterval(workflowState.writePollTimer);
        workflowState.writePollTimer = null;
    }
    workflowState.writePollBusy = false;
}

function getPreferredFollowChapter() {
    const running = workflowState.generatedNovel?.current_chapter;
    if (running) return Number(running);
    const latestCompleted = [...workflowState.chapterDrafts]
        .filter((item) => String(item.text || "").trim())
        .sort((a, b) => Number(b.chapter) - Number(a.chapter))[0];
    return latestCompleted ? Number(latestCompleted.chapter) : 1;
}

function updateChapterFollowButton() {
    const btn = getEl("chapter-follow-toggle-btn");
    if (!btn) return;
    const textEl = btn.querySelector(".btn-text");
    if (!textEl) return;
    textEl.textContent = workflowState.autoFollowDraftChapter ? "自动跟随生成中" : "恢复跟随生成";
}

function toggleChapterAutoFollow() {
    workflowState.autoFollowDraftChapter = !workflowState.autoFollowDraftChapter;
    if (workflowState.autoFollowDraftChapter) {
        workflowState.selectedDraftChapter = getPreferredFollowChapter();
        renderChapterDraftList();
        renderChapterEditor();
        showSuccess("已恢复跟随当前生成章节");
    } else {
        showSuccess("已锁定当前查看章节，后续生成不会自动跳转");
    }
    updateChapterFollowButton();
}

function ensureChapterDrafts(count = 10) {
    const total = Math.max(1, Number(count) || 10);
    if (workflowState.chapterDrafts.length === total) return;
    workflowState.chapterDrafts = Array.from({ length: total }, (_, idx) => {
        const existing = workflowState.chapterDrafts[idx];
        return existing || {
            chapter: idx + 1,
            status: "pending",
            plot: "",
            emotion: "",
            hook: "",
            text: "",
            generatedText: "",
            wordCount: 0,
            edited: false,
        };
    });
}

function getChapterDraft(chapterNo) {
    return workflowState.chapterDrafts.find((item) => Number(item.chapter) === Number(chapterNo)) || null;
}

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
    const container = getEl("chapter-draft-list");
    if (!container) return;
    container.innerHTML = "";

    workflowState.chapterDrafts.forEach((item) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "chapter-draft-item";
        if (Number(item.chapter) === Number(workflowState.selectedDraftChapter)) button.classList.add("is-active");

        const statusClass = item.edited
            ? "is-edited"
            : item.status === "completed"
                ? "is-completed"
                : item.status === "generating"
                    ? "is-generating"
                    : "";
        const statusText = item.edited
            ? "已修改"
            : item.status === "completed"
                ? "已完成"
                : item.status === "generating"
                    ? "生成中"
                    : "待生成";

        button.innerHTML = `
            <div class="chapter-draft-item__title">第${item.chapter}章</div>
            <div class="chapter-draft-item__meta">${escapeHTML((item.plot || "尚未开始生成").slice(0, 24))}</div>
            <span class="chapter-draft-item__status ${statusClass}">${statusText}</span>
        `;
        button.addEventListener("click", () => {
            workflowState.autoFollowDraftChapter = false;
            workflowState.selectedDraftChapter = item.chapter;
            renderChapterDraftList();
            renderChapterEditor();
            updateChapterFollowButton();
        });
        container.appendChild(button);
    });
}

function renderChapterEditor() {
    const draft = getChapterDraft(workflowState.selectedDraftChapter) || workflowState.chapterDrafts[0];
    if (!draft) return;

    if (getEl("chapter-editor-title")) getEl("chapter-editor-title").value = `第${draft.chapter}章`;
    if (getEl("chapter-editor-word-count")) getEl("chapter-editor-word-count").value = `${countDraftChars(draft.text || "")} 字`;
    if (getEl("chapter-editor-text") && getEl("chapter-editor-text") !== document.activeElement) {
        getEl("chapter-editor-text").value = draft.text || "";
    }

    const metaParts = [];
    if (draft.plot) metaParts.push(`剧情：${draft.plot}`);
    if (draft.emotion) metaParts.push(`情绪：${draft.emotion}`);
    if (draft.hook) metaParts.push(`钩子：${draft.hook}`);
    if (draft.edited) metaParts.push("当前章节已手动修改，导出会以你当前编辑内容为准");
    if (getEl("chapter-editor-meta")) getEl("chapter-editor-meta").textContent = metaParts.join(" · ") || "生成后可在这里实时查看并修改每章正文";
}

function copyCurrentChapterDraft() {
    const draft = getChapterDraft(workflowState.selectedDraftChapter);
    if (!draft || !String(draft.text || "").trim()) return showError("当前章节还没有可复制的内容");
    navigator.clipboard.writeText(draft.text || "")
        .then(() => showSuccess(`第${draft.chapter}章已复制到剪贴板`))
        .catch(() => showError("复制失败，请手动复制"));
}

function applyWriteJobStatus(job) {
    workflowState.writeJobStatus = job.status || "running";
    workflowState.generatedNovel = job;
    ensureChapterDrafts(job.chapter_count || (job.chapters || []).length || 10);

    (job.chapters || []).forEach((chapterData) => {
        const chapter = getChapterDraft(chapterData.chapter);
        if (!chapter) return;
        chapter.status = chapterData.status || chapter.status;
        chapter.plot = chapterData.plot || chapter.plot;
        chapter.emotion = chapterData.emotion || chapter.emotion;
        chapter.hook = chapterData.hook || chapter.hook;
        chapter.wordCount = Number(chapterData.word_count || chapter.wordCount || 0);
        chapter.checkpointPath = chapterData.checkpoint_path || chapter.checkpointPath || "";
        chapter.summary = chapterData.summary || chapter.summary || {};

        const incomingText = String(chapterData.text || "");
        if (incomingText) {
            chapter.generatedText = incomingText;
            if (!chapter.edited || !String(chapter.text || "").trim()) {
                chapter.text = incomingText;
            }
        }
    });

    if (workflowState.autoFollowDraftChapter) {
        workflowState.selectedDraftChapter = getPreferredFollowChapter();
    } else if (!getChapterDraft(workflowState.selectedDraftChapter)?.text) {
        const firstCompleted = workflowState.chapterDrafts.find((item) => String(item.text || "").trim());
        if (firstCompleted) workflowState.selectedDraftChapter = firstCompleted.chapter;
    }

    getEl("novel-generation-card").style.display = "block";
    if (getEl("novel-job-status")) getEl("novel-job-status").textContent = job.current_stage || job.status || "进行中";
    if (getEl("novel-job-progress")) getEl("novel-job-progress").textContent = `${job.completed_chapters || 0} / ${job.chapter_count || workflowState.chapterDrafts.length}`;
    if (getEl("novel-job-current-chapter")) getEl("novel-job-current-chapter").textContent = job.current_chapter ? `第 ${job.current_chapter} 章` : "—";
    if (getEl("generated-novel-title")) getEl("generated-novel-title").textContent = job.title || inferNovelTitle();
    if (getEl("generated-novel-output-path")) getEl("generated-novel-output-path").textContent = job.output_path || "生成中";

    renderChapterDraftList();
    renderChapterEditor();
    updateChapterFollowButton();
    updateMergedNovelPreview();

    if (job.status === "completed" && workflowState.writeLastNotifiedStatus !== "completed") {
        workflowState.writeLastNotifiedStatus = "completed";
        showSuccess("整本小说已逐章生成完成，你可以继续在章节窗口中修改正文");
    } else if (job.status === "error" && workflowState.writeLastNotifiedStatus !== "error") {
        workflowState.writeLastNotifiedStatus = "error";
        showError(job.error || "正文生成失败");
    }
}

async function pollWriteJobStatus(jobId) {
    if (!jobId || workflowState.writePollBusy) return;
    workflowState.writePollBusy = true;
    try {
        const res = await fetch(`/api/pipeline/write/status/${jobId}`);
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || "获取正文生成状态失败");
        applyWriteJobStatus(data);
        if (data.status === "completed" || data.status === "error") stopWriteJobPolling();
    } catch (err) {
        stopWriteJobPolling();
        showError(err.message || "获取正文生成状态失败");
    } finally {
        workflowState.writePollBusy = false;
    }
}

function startWriteJobPolling(jobId) {
    stopWriteJobPolling();
    workflowState.writeJobId = jobId;
    pollWriteJobStatus(jobId);
    workflowState.writePollTimer = setInterval(() => pollWriteJobStatus(jobId), 1800);
}

function syncRewriteFrameworkInput() {
    const rewriteInput = getEl("rewrite-framework-text");
    if (!rewriteInput) return;
    const currentText = rewriteInput.value.trim();
    const sourceText = (workflowState.finalFramework?.final_text
        || workflowState.newOutlineText
        || getEl("new-outline-text")?.value
        || "").trim();
    if (!currentText && sourceText) rewriteInput.value = sourceText;
}

function useCurrentFrameworkForWriting() {
    const sourceText = (workflowState.finalFramework?.final_text
        || workflowState.newOutlineText
        || getEl("new-outline-text")?.value
        || "").trim();
    if (!sourceText) return showError("当前工作流里还没有可带入的最终框架");
    getEl("rewrite-framework-text").value = sourceText;
    workflowState.finalFramework = workflowState.finalFramework || {};
    workflowState.finalFramework.final_text = sourceText;
    if (getEl("novel-title-input") && !getEl("novel-title-input").value.trim()) {
        getEl("novel-title-input").value = inferNovelTitle();
    }
    showSuccess("已带入当前工作流框架，可以直接生成正文");
}

function enterModule(module) {
    if (module === "split") {
        switchToStep(1);
        getEl("raw-novel-text")?.focus();
        showSuccess("已进入 AI拆解模块");
        return;
    }

    if (module === "adapt") {
        if (workflowState.outlineAnalysis || workflowState.relationshipData) {
            // 回到最近的改编步骤
            const lastStep = workflowState.currentStep;
            if (lastStep >= 4 && lastStep <= 8) {
                switchToStep(lastStep);
            } else {
                switchToStep(4);
            }
            showSuccess("已回到 AI改编模块，继续当前进度");
        } else {
            switchToStep(2);
            getEl("input-outline-text")?.focus();
            showSuccess("已进入 AI改编模块，请粘贴或上传拆解稿");
        }
        return;
    }

    if (module === "write") {
        syncRewriteFrameworkInput();
        switchToStep(9);
        getEl("rewrite-framework-text")?.focus();
        if (getCurrentFrameworkText()) showSuccess("已进入 AI重写模块，可以直接生成正文");
        else showSuccess("已进入 AI重写模块，请先粘贴或上传最终框架");
    }
}

function getProgressStepForStage(step) {
    if (step <= 1) return 1;
    if (step <= 8) return 2;
    return 3;
}

function updateAdaptationSubsteps(step) {
    const container = getEl("adaptation-substeps");
    if (container) {
        const isAdaptationStage = step >= 2 && step <= 8;
        container.classList.toggle("is-visible", isAdaptationStage);
        container.classList.toggle("is-muted", !isAdaptationStage);
    }

    document.querySelectorAll(".progress-substep").forEach((node) => {
        const stage = Number(node.dataset.stage);
        node.classList.remove("is-active", "is-done");

        if (step >= 9) {
            node.classList.add("is-done");
            return;
        }

        if (step > stage) {
            node.classList.add("is-done");
        } else if (step === stage) {
            node.classList.add("is-active");
        }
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
    if (step === 9) syncRewriteFrameworkInput();

    for (let i = 1; i <= TOTAL_STEPS; i += 1) {
        const el = getEl(`stage-${i}`);
        if (el) el.style.display = i === step ? "block" : "none";
    }

    window.scrollTo({ top: 0, behavior: "smooth" });
}

function updateStep5Header() {
    if (getEl("step5-worldview-label")) getEl("step5-worldview-label").textContent = workflowState.selectedWorldview || "未选择";
    if (getEl("step5-genres-label")) getEl("step5-genres-label").textContent = workflowState.selectedGenres.length ? workflowState.selectedGenres.join("、") : "未选择";
    if (getEl("step5-audience-label")) getEl("step5-audience-label").textContent = workflowState.targetAudience || "未选择";
}

// ========================================
// 元数据
// ========================================
async function loadWorkflowMetadata() {
    try {
        const res = await fetch("/api/workflow/metadata");
        workflowState.metadata = await res.json();
    } catch {
        workflowState.metadata = {
            loaded: false,
            worldviews: ["现代", "年代", "古代", "未来", "玄幻"],
            worldview_genre_mapping: {},
            worldview_scene_mapping: {},
            all_scenes: [],
            scene_library: [],
        };
    }
}

// ========================================
// 上传 / 下载
// ========================================
function initFileUpload() {
    function bindFileInput(inputId, targetId) {
        const fileInput = getEl(inputId);
        if (!fileInput) return;
        fileInput.addEventListener("change", (e) => {
            const file = e.target.files[0];
            if (!file) return;
            const reader = new FileReader();
            reader.onload = (ev) => {
                const target = getEl(targetId);
                if (target) target.value = ev.target.result;
                showSuccess(`已加载文件：${file.name}`);
            };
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
        switchToStep(2);
        showSuccess("拆解完成，请检查结果后进入改编工作流");
    } catch (err) {
        showError(err.message || "拆解失败");
    } finally {
        hidePageLoading();
    }
}

// ========================================
// Step 2: 进入改编工作流 (新: analyzeOutlineStep)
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

        // 跳过人物关系阶段(stage-3)，直接到世界观选择(stage-4)
        switchToStep(4);

        // 如果分析出了世界观，自动预选
        const analysisWv = workflowState.outlineAnalysis?.original_worldview;
        if (analysisWv) {
            const matched = WORLDVIEW_OPTIONS_MAP[analysisWv] || null;
            if (matched) {
                workflowState.selectedWorldview = matched;
                document.querySelectorAll(".worldview-option").forEach(opt => {
                    opt.classList.remove("worldview-option--selected");
                    if (opt.dataset.value === matched) opt.classList.add("worldview-option--selected");
                });
                getEl("confirm-worldview-btn").disabled = false;
            }
        }

        showSuccess("解析+元信息分析完成，请选择世界观");
    } catch (err) {
        showError(err.message || "解析失败");
    } finally {
        hidePageLoading();
    }
}

// 保留旧的 parseOutlineStep 以兼容
async function parseOutlineStep() {
    return analyzeOutlineStep();
}

// ========================================
// Step 3: 人物关系确认 (保留但跳过)
// ========================================
function confirmRelationships() {
    switchToStep(4);
    showSuccess("人物关系已确认，请选择世界观");
}

// ========================================
// Step 4: 世界观选择
// ========================================
function selectWorldview(el) {
    const val = el.dataset.value;
    resetDownstreamFromWorldview();
    workflowState.selectedWorldview = val;
    workflowState.keptOriginalWorldview = false;

    document.querySelectorAll(".worldview-option").forEach((opt) => {
        opt.classList.toggle("worldview-option--selected", opt.dataset.value === val);
    });

    getEl("confirm-worldview-btn").disabled = false;
    getEl("skip-worldview-info").classList.remove("is-visible");
}

function keepOriginalWorldview() {
    const parsed = workflowState.parsedOutline || {};
    const analysis = workflowState.outlineAnalysis || {};
    const originalWv = analysis.original_worldview || parsed.worldview || parsed["原始小说的世界观"] || "";

    resetDownstreamFromWorldview();

    const matched = WORLDVIEW_OPTIONS_MAP[originalWv] || originalWv || "现代";
    workflowState.selectedWorldview = matched;
    workflowState.keptOriginalWorldview = true;

    document.querySelectorAll(".worldview-option").forEach((opt) => {
        opt.classList.toggle("worldview-option--selected", opt.dataset.value === matched);
    });

    getEl("skip-worldview-value").textContent = `${originalWv || "未识别"} → ${matched}`;
    getEl("skip-worldview-info").classList.add("is-visible");
    getEl("confirm-worldview-btn").disabled = false;
    showSuccess(`保持原始世界观：${matched}`);
}

function confirmWorldview() {
    if (!workflowState.selectedWorldview) return showError("请先选择一个世界观");
    renderGenreOptions(workflowState.selectedWorldview);
    switchToStep(5);
    showSuccess(`世界观已选择：${workflowState.selectedWorldview}，请选择题材`);
}

// ========================================
// Step 5: 题材选择
// ========================================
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

    getEl("current-worldview-label").textContent = worldview;
    getEl("selected-genre-count").textContent = `0 / ${MAX_GENRE_SELECTION}`;
}

function selectGenre(genre, el) {
    const idx = workflowState.selectedGenres.indexOf(genre);
    if (idx >= 0) {
        workflowState.selectedGenres.splice(idx, 1);
        el.classList.remove("genre-tag--selected");
    } else {
        if (workflowState.selectedGenres.length >= MAX_GENRE_SELECTION) {
            const oldGenre = workflowState.selectedGenres.shift();
            document.querySelectorAll(".genre-tag").forEach((t) => {
                if (t.dataset.value === oldGenre) t.classList.remove("genre-tag--selected");
            });
        }
        workflowState.selectedGenres.push(genre);
        el.classList.add("genre-tag--selected");
    }

    getEl("selected-genre-count").textContent = `${workflowState.selectedGenres.length} / ${MAX_GENRE_SELECTION}`;

    const previewBox = getEl("selected-genres-preview");
    const tagsContainer = getEl("selected-genres-tags");
    if (workflowState.selectedGenres.length > 0) {
        previewBox.style.display = "block";
        tagsContainer.innerHTML = workflowState.selectedGenres.map((g) => `<span class="selected-tag">${g}</span>`).join("");
    } else {
        previewBox.style.display = "none";
    }

    updateGenreButton();
}

function selectAudience(el) {
    const val = el.dataset.value;
    workflowState.targetAudience = val;
    document.querySelectorAll(".audience-option").forEach((opt) => {
        opt.classList.toggle("audience-option--selected", opt.dataset.value === val);
    });
    updateGenreButton();
}

function updateGenreButton() {
    const btn = getEl("genre-btn");
    if (btn) btn.disabled = !(workflowState.selectedGenres.length > 0 && workflowState.targetAudience);
}

function keepOriginalGenre() {
const parsed = workflowState.parsedOutline || {};
    const analysis = workflowState.outlineAnalysis || {};

    const originalGenre = analysis.original_genre || parsed.genre || parsed["题材"] || "";
    const originalAudience = analysis.original_audience || parsed.audience || parsed["频道"] || "";

    workflowState.keptOriginalGenre = true;

    if (originalGenre) {
        workflowState.selectedGenres = [originalGenre];
        // 尝试高亮匹配的题材标签（若在列表中存在）
        let matched = false;
        document.querySelectorAll(".genre-tag").forEach((tag) => {
            const isMatch = tag.dataset.value === originalGenre;
            tag.classList.toggle("genre-tag--selected", isMatch);
            if (isMatch) matched = true;
        });
        if (!matched) {
            // 原始题材不在当前世界观的题材列表中，清除所有高亮
            document.querySelectorAll(".genre-tag").forEach((tag) => tag.classList.remove("genre-tag--selected"));
        }
    }
    if (originalAudience) {
        workflowState.targetAudience = originalAudience;
        document.querySelectorAll(".audience-option").forEach((opt) => {
            opt.classList.toggle("audience-option--selected", opt.dataset.value === originalAudience);
        });
    }

    getEl("skip-genre-value").textContent = `题材：${originalGenre || "未知"} | 频道：${originalAudience || "未知"}`;
    getEl("skip-genre-info").classList.add("is-visible");

    // 直接启用确认按钮，不受 updateGenreButton 限制
    getEl("genre-btn").disabled = false;
    showSuccess(`保持原始题材：${originalGenre || "未知"} / ${originalAudience || "未知"}`);
}

// ========================================
// Step 5 → Step 6: 进入核心场景选择
// ========================================
function goToBundleStep() {
    if (!workflowState.selectedWorldview) return showError("请先选择世界观");
    if (!workflowState.selectedGenres.length) return showError("请至少选择一个题材");
    if (!workflowState.targetAudience) return showError("请先选择目标读者性别");

    updateStep5Header();

    // 填充原始场景信息到stage-6
    const analysis = workflowState.outlineAnalysis || {};
    const originalScene = analysis.original_core_scene || "未知";
    getEl("original-scene-text").textContent = originalScene;

    switchToStep(6);
    showSuccess("已进入核心场景选择");
}

// ========================================
// Step 6: 核心场景选择
// ========================================
function keepOriginalScene() {
    const analysis = workflowState.outlineAnalysis || {};
    const originalScene = analysis.original_core_scene || "";
    if (!originalScene) return showError("未找到原始核心场景信息");

    workflowState.selectedCoreScene = originalScene;
    workflowState.keptOriginalScene = true;

    getEl("skip-scene-value").textContent = originalScene;
    getEl("skip-scene-info").classList.add("is-visible");
    getEl("confirm-scene-btn").disabled = false;

    // 隐藏匹配区域
    getEl("matched-scenes-area").style.display = "none";

    showSuccess("已保持原始核心场景");
}

async function matchScenesFromLibrary() {
    const analysis = workflowState.outlineAnalysis || {};
    const originalScene = analysis.original_core_scene || "";
    const worldview = workflowState.selectedWorldview || "";

    showPageLoading("正在从场景库匹配相似场景...");
    try {
        const data = await postJSON("/api/workflow/match_scenes", {
            original_scene: originalScene,
            worldview: worldview,
            top_k: 10,
        });

        const container = getEl("new-scene-selection");
        container.innerHTML = "";
        (data.matched_scenes || []).forEach(scene => {
            const el = document.createElement("div");
            el.className = "scene-option";
            el.dataset.value = scene.name || scene.scene_name || "";
            el.innerHTML = `
                <div class="scene-option__name">${escapeHTML(scene.name || scene.scene_name || "")}</div>
            `;
            el.addEventListener("click", () => {
                const sceneName = scene.name || scene.scene_name || "";
                workflowState.selectedCoreScene = sceneName;
                workflowState.keptOriginalScene = false;
                getEl("skip-scene-info").classList.remove("is-visible");
                document.querySelectorAll("#new-scene-selection .scene-option").forEach(opt => {
                    opt.classList.toggle("scene-option--selected", opt.dataset.value === sceneName);
                });
                getEl("confirm-scene-btn").disabled = false;
            });
            container.appendChild(el);
        });

        getEl("matched-scenes-area").style.display = "block";
        showSuccess(`匹配到 ${(data.matched_scenes || []).length} 个相似场景`);
    } catch (err) {
        showError(err.message || "场景匹配失败");
    } finally {
        hidePageLoading();
    }
}

function confirmScene() {
    if (!workflowState.selectedCoreScene) return showError("请先选择一个核心场景");

    // 填充人物小传到 stage-7
    // 优先从原始文本正则提取完整人物小传（LLM 可能会压缩信息）
    let charText = "";

    if (workflowState.originalOutlineText) {
        const match = workflowState.originalOutlineText.match(/【六、人物小传】([\s\S]*?)(?=【七、|$)/);
        if (match) charText = match[1].trim();
    }

    // 如果正则提取失败，回退到 parsedOutline 字段
    if (!charText) {
        const parsed = workflowState.parsedOutline || {};
        const originalCharacters = parsed.character_biographies
            || parsed.character_bios
            || parsed["人设传记"]
            || parsed["人物小传"]
            || parsed["六、人物小传"]
            || parsed.characters
            || "";
        charText = typeof originalCharacters === "string" ? originalCharacters : JSON.stringify(originalCharacters, null, 2);
    }

    getEl("original-characters-display").value = charText;

    switchToStep(7);
    showSuccess(`核心场景已确认：${workflowState.selectedCoreScene}，请选择人物方案`);
}

// ========================================
// Step 7: 人物信息替换
// ========================================
function keepOriginalCharacters() {
    const charText = getEl("original-characters-display").value || "";
    if (!charText.trim()) return showError("未找到原始人物小传信息");

    workflowState.keptOriginalCharacters = true;
    workflowState.newCharacterBios = charText;

    getEl("skip-character-value").textContent = charText.slice(0, 100) + (charText.length > 100 ? "..." : "");
    getEl("skip-character-info").classList.add("is-visible");
    getEl("confirm-character-btn").disabled = false;

    // 隐藏AI生成区域
    getEl("generated-characters-area").style.display = "none";

    showSuccess("已保持原始人物小传");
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
            original_characters: originalChars,
            worldview: worldview,
            genre: genre,
            audience: audience,
            core_scene: scene,
            original_outline: workflowState.originalOutlineText || "",
        });

        const newBios = data.character_bios || data.new_characters || "";
        const bioText = typeof newBios === "string" ? newBios : JSON.stringify(newBios, null, 2);
        getEl("new-character-bios").value = bioText;
        getEl("generated-characters-area").style.display = "block";

        workflowState.keptOriginalCharacters = false;
        workflowState.newCharacterBios = bioText;
        getEl("skip-character-info").classList.remove("is-visible");
        getEl("confirm-character-btn").disabled = false;

        showSuccess("候选人物小传已生成，可编辑后确认");
    } catch (err) {
        showError(err.message || "人物生成失败");
    } finally {
        hidePageLoading();
    }
}

function confirmCharacters() {
    // 获取最终人物文本
    if (!workflowState.keptOriginalCharacters) {
        const edited = getEl("new-character-bios")?.value || "";
        if (edited.trim()) workflowState.newCharacterBios = edited;
    }

    if (!workflowState.newCharacterBios) return showError("请先选择人物方案");

    // 填充 stage-8 的选择汇总
    getEl("outline-worldview-label").textContent = workflowState.selectedWorldview || "—";
    getEl("outline-genre-label").textContent = workflowState.selectedGenres.join("、") || "—";
    getEl("outline-audience-label").textContent = workflowState.targetAudience || "—";
    getEl("outline-scene-label").textContent = workflowState.selectedCoreScene || "—";

    switchToStep(8);
    showSuccess("人物已确认，请生成新大纲");
}

// ========================================
// Step 8: 新大纲生成
// ========================================
async function generateNewOutline() {
    const allOriginal = workflowState.keptOriginalWorldview
        && workflowState.keptOriginalGenre
        && workflowState.keptOriginalScene
        && workflowState.keptOriginalCharacters;

    if (allOriginal) {
        // 全部保持原样，直接输出原始大纲
        workflowState.newOutlineText = workflowState.originalOutlineText;
        getEl("new-outline-text").value = workflowState.originalOutlineText;
        getEl("new-outline-result-card").style.display = "block";
        showSuccess("全部保持原样，已输出原始大纲");
        return;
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
    } catch (err) {
        showError(err.message || "新大纲生成失败");
    } finally {
        hidePageLoading();
    }
}

function goToWritingStepFromOutline() {
    const outlineText = getEl("new-outline-text")?.value || workflowState.newOutlineText || "";
    if (!outlineText.trim()) return showError("请先生成新大纲");

    workflowState.newOutlineText = outlineText;
    workflowState.finalFramework = workflowState.finalFramework || {};
    workflowState.finalFramework.final_text = outlineText;

    switchToStep(9);
    showSuccess("已进入正文生成步骤");
}

// ========================================
// Step 9 (原 Step 8): AI重写 / 正文生成
// ========================================
function goToWritingStep() {
    switchToStep(9);
}

function inferNovelTitle() {
    const parsed = workflowState.parsedOutline || {};
    return parsed.title || parsed["标题"] || parsed["小说标题"] || "";
}

function downloadFrameworkAsTxt() {
    const text = getCurrentFrameworkText();
    if (!text) return showError("还没有可导出的框架文本");
    downloadTextAsTxt(text, "最终框架.txt");
    showSuccess("框架已导出为 .txt 文件");
}

async function generateNovelFromFramework() {
    const frameworkText = getEl("rewrite-framework-text")?.value?.trim() || "";
    if (!frameworkText) return showError("请先粘贴或带入最终框架");

    const title = getEl("novel-title-input")?.value?.trim() || inferNovelTitle() || "";
    const enablePolish = getEl("novel-enable-polish")?.checked ?? true;

    showPageLoading("正在启动逐章小说生成...");
    try {
        const data = await postJSON("/api/pipeline/write/start", {
            framework_text: frameworkText,
            title: title,
            enable_polish: enablePolish,
        });

        const jobId = data.job_id;
        if (!jobId) throw new Error("未返回 job_id");

        workflowState.writeJobId = jobId;
        workflowState.writeJobStatus = "running";
        workflowState.writeLastNotifiedStatus = "";
        ensureChapterDrafts(data.chapter_count || 10);
        renderChapterDraftList();
        renderChapterEditor();
        getEl("novel-generation-card").style.display = "block";

        startWriteJobPolling(jobId);
        showSuccess("正文生成任务已启动，章节将依次生成");
    } catch (err) {
        showError(err.message || "正文生成启动失败");
    } finally {
        hidePageLoading();
    }
}

function downloadGeneratedNovelAsTxt() {
    const text = getMergedNovelDraftText();
    if (!text) return showError("还没有可导出的正文");
    const title = getEl("generated-novel-title")?.textContent || inferNovelTitle() || "改编新小说";
    downloadTextAsTxt(text, `${title}.txt`);
    showSuccess("正文已导出为 .txt 文件");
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
        name: c.name,
        symbolSize: c.importance === "主角" ? 50 : c.importance === "重要" ? 35 : 25,
        category: groups.indexOf(c.group || "默认"),
        itemStyle: { color: GROUP_COLOR_POOL[groups.indexOf(c.group || "默认") % GROUP_COLOR_POOL.length] },
        label: { show: true, fontSize: 12, color: "#e0e6ed" },
    }));

    const links = (data.relationships || []).map((r) => ({
        source: r.source,
        target: r.target,
        label: { show: true, formatter: r.relation || "", fontSize: 10, color: "#8892a4" },
        lineStyle: { color: "#334155", width: 1.5, curveness: 0.2 },
    }));

    const categories = groups.map((g, i) => ({
        name: g,
        itemStyle: { color: GROUP_COLOR_POOL[i % GROUP_COLOR_POOL.length] },
    }));

    chart.setOption({
        backgroundColor: "transparent",
        tooltip: { trigger: "item", backgroundColor: "#1a2332", borderColor: "#334155", textStyle: { color: "#e0e6ed" } },
        legend: { data: groups, textStyle: { color: "#8892a4" }, top: 10 },
        series: [{
            type: "graph",
            layout: "force",
            data: nodes,
            links: links,
            categories: categories,
            roam: true,
            force: { repulsion: 300, edgeLength: [100, 200] },
            emphasis: { focus: "adjacency", lineStyle: { width: 3 } },
        }],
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

    // 替换"原始人物小传"textarea
    const originalEl = getEl("original-characters-display");
    if (originalEl && originalEl.value.includes(oldName)) {
        const matches = originalEl.value.match(regex);
        const count = matches ? matches.length : 0;
        originalEl.value = originalEl.value.replace(regex, newName);
        totalCount += count;
    }

    // 替换"AI生成候选人物"textarea
    const newBiosEl = getEl("new-character-bios");
    if (newBiosEl && newBiosEl.value.includes(oldName)) {
        const matches = newBiosEl.value.match(regex);
        const count = matches ? matches.length : 0;
        newBiosEl.value = newBiosEl.value.replace(regex, newName);
        totalCount += count;
    }

    // 同步更新 workflowState
    if (workflowState.newCharacterBios && typeof workflowState.newCharacterBios === "string") {
        workflowState.newCharacterBios = workflowState.newCharacterBios.replace(regex, newName);
    }

    // 显示替换结果
    const resultEl = getEl("name-replace-result");
    if (resultEl) {
        if (totalCount > 0) {
            resultEl.textContent = `✓ 已将「${oldName}」替换为「${newName}」，共替换 ${totalCount} 处`;
            resultEl.className = "name-replace-result is-success";
        } else {
            resultEl.textContent = `未找到「${oldName}」，请检查姓名是否正确`;
            resultEl.className = "name-replace-result is-empty";
        }
    }

    if (totalCount > 0) {
        showSuccess(`已替换 ${totalCount} 处「${oldName}」→「${newName}」`);
    } else {
        showError(`未找到「${oldName}」`);
    }
}

// ========================================
// 章节编辑器事件
// ========================================
function initChapterEditorEvents() {
    const editor = getEl("chapter-editor-text");
    if (!editor) return;
    editor.addEventListener("input", () => {
        const draft = getChapterDraft(workflowState.selectedDraftChapter);
        if (!draft) return;
        draft.text = editor.value;
        draft.edited = true;
        if (getEl("chapter-editor-word-count")) {
            getEl("chapter-editor-word-count").value = `${countDraftChars(draft.text)} 字`;
        }
        renderChapterDraftList();
        updateMergedNovelPreview();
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
    switchToStep(1);
});
