// ========================================
// 文辞AI - 前端主逻辑
// ========================================

let graphChart = null;
let originalGraphChart = null;
let newGraphChart = null;

const GROUP_COLOR_POOL = ["#00d4ff", "#ff006e", "#ffbe0b", "#8892a4", "#00f5d4", "#b24bff", "#39ff14", "#fb5607", "#8338ec", "#3a86ff"];
const TOTAL_STEPS = 8;
const TOTAL_PROGRESS_STEPS = 3;
const MAX_GENRE_SELECTION = 1;

const workflowState = {
    rawNovelText: "",
    splitterResultText: "",
    originalOutlineText: "",
    parsedOutline: null,
    relationshipData: null,
    metadata: null,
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
    stopWriteJobPolling();
    if (getEl("genre-user-note")) getEl("genre-user-note").value = "";
    if (getEl("character-user-note")) getEl("character-user-note").value = "";
    if (getEl("framework-user-note")) getEl("framework-user-note").value = "";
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
        || getEl("final-framework-text")?.value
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
    const sourceText = (workflowState.finalFramework?.final_text || getEl("final-framework-text")?.value || "").trim();
    if (!currentText && sourceText) rewriteInput.value = sourceText;
}

function useCurrentFrameworkForWriting() {
    const sourceText = (workflowState.finalFramework?.final_text || getEl("final-framework-text")?.value || "").trim();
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
        if (workflowState.relationshipData) {
            switchToStep(3);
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
        switchToStep(8);
        getEl("rewrite-framework-text")?.focus();
        if (getCurrentFrameworkText()) showSuccess("已进入 AI重写模块，可以直接生成正文");
        else showSuccess("已进入 AI重写模块，请先粘贴或上传最终框架");
    }
}

function getProgressStepForStage(step) {
    if (step <= 1) return 1;
    if (step <= 7) return 2;
    return 3;
}

function updateAdaptationSubsteps(step) {
    const container = getEl("adaptation-substeps");
    if (container) {
        const isAdaptationStage = step >= 2 && step <= 7;
        container.classList.toggle("is-visible", isAdaptationStage);
        container.classList.toggle("is-muted", !isAdaptationStage);
    }

    document.querySelectorAll(".progress-substep").forEach((node) => {
        const stage = Number(node.dataset.stage);
        node.classList.remove("is-active", "is-done");

        if (step >= 8) {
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
    if (step === 8) syncRewriteFrameworkInput();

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
        fileInput.addEventListener("change", function (e) {
            const file = e.target.files[0];
            if (!file) return;
            if (!file.name.toLowerCase().endsWith(".txt")) {
                showError("请上传 .txt 格式的文件");
                return;
            }
            const reader = new FileReader();
            reader.onload = function (ev) {
                const target = getEl(targetId);
                const text = ev.target.result || "";
                if (target) target.value = text;
                if (targetId === "input-outline-text") {
                    workflowState.originalOutlineText = text;
                }
                if (targetId === "rewrite-framework-text") {
                    workflowState.finalFramework = workflowState.finalFramework || {};
                    workflowState.finalFramework.final_text = text;
                }
                showSuccess(`已读取文件：${file.name}`);
            };
            reader.onerror = function () {
                showError("文件读取失败，请重试");
            };
            reader.readAsText(file, "UTF-8");
            fileInput.value = "";
        });
    }

    bindFileInput("upload-raw-file", "raw-novel-text");
    bindFileInput("upload-txt-file", "input-outline-text");
    bindFileInput("upload-framework-file", "rewrite-framework-text");

    getEl("rewrite-framework-text")?.addEventListener("input", function (e) {
        const text = e.target.value || "";
        workflowState.finalFramework = workflowState.finalFramework || {};
        workflowState.finalFramework.final_text = text;
    });

    getEl("chapter-editor-text")?.addEventListener("input", function (e) {
        const draft = getChapterDraft(workflowState.selectedDraftChapter);
        if (!draft) return;
        draft.text = e.target.value || "";
        draft.edited = draft.text !== (draft.generatedText || "");
        if (draft.edited && draft.status === "completed") {
            draft.localStatus = "edited";
        }
        renderChapterDraftList();
        renderChapterEditor();
        updateMergedNovelPreview();
    });

    getEl("input-outline-text")?.addEventListener("input", function (e) {
        workflowState.originalOutlineText = e.target.value || "";
    });
}

function downloadFrameworkAsTxt() {
    const text = getEl("final-framework-text").value;
    if (!text.trim()) return showError("没有可导出的内容");
    const dateStr = new Date().toLocaleDateString("zh-CN").replace(/\//g, "-");
    downloadTextAsTxt(text, `新小说框架_${dateStr}.txt`);
    showSuccess("框架已导出为 .txt 文件");
}

function downloadGeneratedNovelAsTxt() {
    const text = getEl("generated-novel-text").value;
    if (!text.trim()) return showError("没有可导出的正文内容");
    const title = (getEl("generated-novel-title").textContent || "改编新小说").trim();
    const safeTitle = title.replace(/[\\/:*?"<>|]/g, "_") || "改编新小说";
    downloadTextAsTxt(text, `${safeTitle}.txt`);
    showSuccess("小说正文已导出为 .txt 文件");
}

// ========================================
// Step 1 / 2 / 3
// ========================================
async function splitNovelStep() {
    const text = (getEl("raw-novel-text")?.value || "").trim();
    if (!text) return showError("请输入原始小说正文");

    showPageLoading("Novel Splitter 正在拆解原始小说...");
    try {
        const data = await postJSON("/api/pipeline/split", { text });
        workflowState.rawNovelText = text;
        workflowState.splitterResultText = data.split_result || "";
        getEl("input-outline-text").value = workflowState.splitterResultText;
        workflowState.originalOutlineText = workflowState.splitterResultText;
        switchToStep(2);
        showSuccess("原始小说拆解完成，请检查拆解结果");
    } catch (err) {
        showError(err.message || "原始小说拆解失败");
    } finally {
        hidePageLoading();
    }
}

async function parseOutlineStep() {
    const text = getEl("input-outline-text").value.trim();
    if (!text) return showError("请输入爆款小说拆解结果");

    showPageLoading("AI 正在解析爆款小说拆解结构 + 提取人物关系...");
    try {
        const data = await postJSON("/api/workflow/parse", { text });
        workflowState.originalOutlineText = text;
        workflowState.parsedOutline = data.parsed_outline || data;
        workflowState.relationshipData = data.relationship_data || null;
        workflowState.splitterResultText = text;
        switchToStep(3);

        if (workflowState.relationshipData?.characters?.length) {
            renderRelationshipResult(workflowState.relationshipData);
        } else {
            showError("人物关系数据为空，可能解析异常。");
            getEl("step2-graph-card").style.display = "block";
        }
    } catch (err) {
        showError(err.message || "解析失败");
    } finally {
        hidePageLoading();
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
    getEl("step2-graph-card").style.display = "block";
    renderGraph(data);
}

function confirmRelationships() {
    if (!workflowState.relationshipData) return showError("人物关系尚未生成");
    switchToStep(4);
}

// ========================================
// 推断辅助
// ========================================
function inferWorldviewFromParsed() {
    const parsed = workflowState.parsedOutline;
    if (!parsed) return null;
    const worldviewText = (parsed.worldview || "").toLowerCase();
    const envText = (parsed.environment || "").toLowerCase();
    const dict = {
        "现代": ["现代", "都市", "职场", "校园", "当代", "城市"],
        "年代": ["年代", "民国", "建国", "改革", "七十年代", "八十年代", "九十年代", "近代"],
        "古代": ["古代", "王朝", "宫廷", "江湖", "朝堂", "王府", "门阀", "古风", "宫斗", "宅斗", "皇", "侯", "府"],
        "未来": ["未来", "科幻", "末世", "星际", "赛博", "朋克", "太空", "机甲"],
        "玄幻": ["玄幻", "仙侠", "修真", "异世", "魔法", "奇幻", "神话", "修仙", "宗门"],
    };
    for (const [key, keywords] of Object.entries(dict)) {
        for (const kw of keywords) {
            if (worldviewText.includes(kw) || envText.includes(kw)) return key;
        }
    }
    return null;
}

function inferGenreFromParsed() {
    const parsed = workflowState.parsedOutline;
    if (!parsed) return null;
    const hooks = parsed.core_hooks_list || [];
    if (hooks.length > 0) {
        return typeof hooks[0] === "string" ? hooks[0] : (hooks[0].name || hooks[0].tag || String(hooks[0]));
    }
    return null;
}

function inferAudienceFromParsed() {
    const parsed = workflowState.parsedOutline;
    if (!parsed) return "";
    const text = JSON.stringify(parsed).toLowerCase();
    const femaleKeywords = ["女频", "女主", "宫斗", "宅斗", "虐恋", "甜宠", "重生女", "嫡女", "王妃", "皇后", "妾", "姐姐", "妹妹", "闺蜜", "婆婆", "后宫"];
    const maleKeywords = ["男频", "男主", "逆袭", "打脸", "升级", "争霸", "称王", "称帝", "修仙", "战神", "龙王", "兵王"];
    let femaleScore = 0;
    let maleScore = 0;
    femaleKeywords.forEach((kw) => { if (text.includes(kw)) femaleScore += 1; });
    maleKeywords.forEach((kw) => { if (text.includes(kw)) maleScore += 1; });
    if (femaleScore > maleScore) return "女频";
    if (maleScore > femaleScore) return "男频";
    return "";
}

// ========================================
// Step 4
// ========================================
function selectWorldview(el) {
    document.querySelectorAll(".worldview-option").forEach((opt) => opt.classList.remove("worldview-option--selected"));
    el.classList.add("worldview-option--selected");
    const nextWorldview = el.dataset.value;
    if (workflowState.selectedWorldview !== nextWorldview) {
        workflowState.selectedWorldview = nextWorldview;
        resetDownstreamFromWorldview();
    }
    getEl("confirm-worldview-btn").disabled = false;
}

function keepOriginalWorldview() {
    const parsed = workflowState.parsedOutline;
    if (!parsed) return showError("请先完成 Step 2 的拆解解析");
    const originalWorldviewText = parsed.worldview || "";
    if (!originalWorldviewText.trim()) return showError("原始大纲中未找到世界观信息，请手动选择");
    const matched = inferWorldviewFromParsed();
    if (!matched) return showError("无法自动识别世界观分类，请手动选择");

    workflowState.selectedWorldview = matched;
    document.querySelectorAll(".worldview-option").forEach((opt) => {
        opt.classList.remove("worldview-option--selected");
        if (opt.dataset.value === matched) opt.classList.add("worldview-option--selected");
    });

    getEl("skip-worldview-value").textContent = `识别为「${matched}」\n原文：${originalWorldviewText.slice(0, 200)}${originalWorldviewText.length > 200 ? "..." : ""}`;
    getEl("skip-worldview-info").classList.add("is-visible");
    getEl("confirm-worldview-btn").disabled = false;
    showSuccess(`已自动识别原始世界观为「${matched}」`);
}

function confirmWorldview() {
    if (!workflowState.selectedWorldview) return showError("请先选择一个世界观");
    renderGenreOptions();
    showSuccess(`已选择世界观：${workflowState.selectedWorldview}`);
    switchToStep(5);
}

// ========================================
// Step 5
// ========================================
function renderGenreOptions() {
    const container = getEl("genre-selection");
    const countEl = getEl("selected-genre-count");
    const worldviewLabel = getEl("current-worldview-label");
    const previewBox = getEl("selected-genres-preview");
    const previewTags = getEl("selected-genres-tags");

    worldviewLabel.textContent = workflowState.selectedWorldview || "未选择";
    workflowState.availableGenres = workflowState.metadata?.worldview_genre_mapping?.[workflowState.selectedWorldview] || [];
    container.innerHTML = "";

    workflowState.availableGenres.forEach((genre) => {
        const card = document.createElement("div");
        card.className = "genre-option";
        card.dataset.value = genre;
        card.innerHTML = `
            <div class="genre-option__icon">🏷️</div>
            <div class="genre-option__name">${escapeHTML(genre)}</div>
        `;
        card.addEventListener("click", () => toggleGenre(genre));
        container.appendChild(card);
    });

    countEl.textContent = `${workflowState.selectedGenres.length} / ${MAX_GENRE_SELECTION}`;
    if (workflowState.selectedGenres.length) {
        previewBox.style.display = "block";
        previewTags.innerHTML = workflowState.selectedGenres.map((genre) => `<span class="selected-tag">${escapeHTML(genre)}</span>`).join("");
    } else {
        previewBox.style.display = "none";
        previewTags.innerHTML = "";
    }
    updateGenreSelectionUI();
}

function updateGenreBtnState() {
    if (getEl("genre-btn")) {
        getEl("genre-btn").disabled = !(workflowState.selectedGenres.length > 0 && workflowState.targetAudience);
    }
}

function updateGenreSelectionUI() {
    const selectedSet = new Set(workflowState.selectedGenres);
    document.querySelectorAll(".genre-option").forEach((card) => {
        const genre = card.dataset.value;
        const isSelected = selectedSet.has(genre);
        const shouldDisable = !isSelected && workflowState.selectedGenres.length >= MAX_GENRE_SELECTION;
        card.classList.toggle("genre-option--selected", isSelected);
        card.classList.toggle("genre-option--disabled", shouldDisable);
    });

    getEl("selected-genre-count").textContent = `${workflowState.selectedGenres.length} / ${MAX_GENRE_SELECTION}`;
    updateGenreBtnState();

    if (workflowState.selectedGenres.length) {
        getEl("selected-genres-preview").style.display = "block";
        getEl("selected-genres-tags").innerHTML = workflowState.selectedGenres.map((genre) => `<span class="selected-tag">${escapeHTML(genre)}</span>`).join("");
    } else {
        getEl("selected-genres-preview").style.display = "none";
        getEl("selected-genres-tags").innerHTML = "";
    }
}

function toggleGenre(genre) {
    const before = workflowState.selectedGenres.join("|");
    const idx = workflowState.selectedGenres.indexOf(genre);
    workflowState.selectedGenres = idx >= 0 ? [] : [genre];
    if (workflowState.selectedGenres.join("|") !== before) resetDownstreamFromGenres();
    updateGenreSelectionUI();
}

function selectAudience(el) {
    document.querySelectorAll(".audience-option").forEach((opt) => opt.classList.remove("audience-option--selected"));
    el.classList.add("audience-option--selected");
    workflowState.targetAudience = el.dataset.value;
    updateGenreBtnState();
}

function keepOriginalGenre() {
    const parsed = workflowState.parsedOutline;
    if (!parsed) return showError("请先完成 Step 2 的拆解解析");

    const inferredGenre = inferGenreFromParsed();
    const inferredAudience = inferAudienceFromParsed();
    const availableGenres = workflowState.availableGenres || [];
    let matchedGenre = null;

    if (inferredGenre && availableGenres.length > 0) {
        matchedGenre = availableGenres.find((g) => g === inferredGenre) || availableGenres.find((g) => inferredGenre.includes(g) || g.includes(inferredGenre));
    }

    if (matchedGenre) workflowState.selectedGenres = [matchedGenre];
    else if (availableGenres.length > 0) workflowState.selectedGenres = [availableGenres[0]];

    if (inferredAudience) {
        workflowState.targetAudience = inferredAudience;
        document.querySelectorAll(".audience-option").forEach((opt) => {
            opt.classList.remove("audience-option--selected");
            if (opt.dataset.value === inferredAudience) opt.classList.add("audience-option--selected");
        });
    }

    updateGenreSelectionUI();

    const infoParts = [];
    if (matchedGenre) infoParts.push(`题材：${matchedGenre}`);
    else if (inferredGenre) infoParts.push(`原始题材关键词：${inferredGenre}`);
    if (inferredAudience) infoParts.push(`读者定位：${inferredAudience}`);
    else infoParts.push("读者定位：未能自动识别，请手动选择男频/女频");
    getEl("skip-genre-value").textContent = infoParts.join("\n");
    getEl("skip-genre-info").classList.add("is-visible");

    if (workflowState.selectedGenres.length > 0 && workflowState.targetAudience) showSuccess("已自动填充原始题材与读者定位");
    else showSuccess("已尝试自动填充，请检查并补充未识别项");
}

function goToBundleStep() {
    if (!workflowState.selectedWorldview) return showError("请先选择世界观");
    if (!workflowState.selectedGenres.length) return showError("请至少选择一个题材");
    if (!workflowState.targetAudience) return showError("请先选择目标读者性别");
    updateStep5Header();
    switchToStep(6);
}

// ========================================
// Step 6 合并生成
// ========================================
function keepOriginalEnvironment() {
    const parsed = workflowState.parsedOutline;
    if (!parsed) return showError("请先完成 Step 2 的拆解解析");

    const originalEnv = parsed.environment || "";
    const storySummary = parsed.story_summary || {};
    if (!originalEnv.trim() && !(parsed.worldview || "").trim()) {
        return showError("原始大纲中未找到环境信息，无法保持原样");
    }

    workflowState.environmentResult = {
        target_environment: "原始环境（保持原样）",
        environment_concept: parsed.worldview || "保持原始世界观",
        environment_description: originalEnv,
        mapping_rules: [],
        conflict_mechanism: storySummary.opening_conflict || "",
        character_environment_fit: "",
        adaptation_notes: "此环境保持原始大纲不变，未经 AI 替换。",
        selected_worldview: workflowState.selectedWorldview || inferWorldviewFromParsed() || "现代",
        selected_genres: workflowState.selectedGenres.length > 0 ? [...workflowState.selectedGenres] : [],
        selected_scenes: ["原始场景"],
        recommended_scenes: [],
        _kept_original: true,
    };

    getEl("skip-environment-value").textContent = originalEnv.slice(0, 300) + (originalEnv.length > 300 ? "..." : "");
    getEl("skip-environment-info").classList.add("is-visible");

    getEl("environment-candidates-area").style.display = "block";
    getEl("scene-recommendation-card").style.display = "none";
    getEl("character-result-card").style.display = "none";

    getEl("selected-env-name").textContent = workflowState.environmentResult.target_environment;
    getEl("env-detail-concept").value = workflowState.environmentResult.environment_concept || "";
    getEl("env-detail-description").value = workflowState.environmentResult.environment_description || "";
    getEl("env-detail-mapping").value = "";

    showSuccess("已保持原始环境与场景。接下来可直接生成合并人物结果。");
}

async function generateEnvironmentBundleStep() {
    if (!workflowState.parsedOutline || !workflowState.relationshipData) return showError("请先完成前面的步骤");
    if (!workflowState.selectedWorldview) return showError("请先选择世界观");
    if (!workflowState.selectedGenres.length) return showError("请至少选择一个题材");
    if (!workflowState.targetAudience) return showError("请先选择目标读者性别");

    const userNote = (getEl("genre-user-note")?.value || "").trim();
    const userInstruction = (getEl("character-user-note")?.value || "").trim();
    const allScenes = workflowState.metadata?.all_scenes || [];
    const scenePool = allScenes.length > 0 ? allScenes : (workflowState.metadata?.worldview_scene_mapping?.[workflowState.selectedWorldview] || []);

    showPageLoading("AI 正在一次生成候选方向、推荐场景和人物替换...");
    try {
        const data = await postJSON("/api/workflow/environment_bundle", {
            original_outline_text: workflowState.originalOutlineText,
            parsed_outline: workflowState.parsedOutline,
            relationship_data: workflowState.relationshipData,
            selected_worldview: workflowState.selectedWorldview,
            selected_genres: workflowState.selectedGenres,
            target_audience: workflowState.targetAudience,
            scene_pool: scenePool,
            user_note: userNote,
            user_instruction: userInstruction,
        });

        const candidate = data.candidate || {};
        const recommendedScenes = data.recommended_scenes || [];
        const characterResult = data.character_result || {};

        workflowState.recommendedScenes = recommendedScenes;
        workflowState.selectedScenes = recommendedScenes.length > 0 && recommendedScenes[0]?.name ? [recommendedScenes[0].name] : [];
        workflowState.characterResult = characterResult;

        getEl("environment-candidates-area").style.display = "block";
        getEl("selected-env-name").textContent = candidate.target_environment || "";
        getEl("env-detail-concept").value = candidate.environment_concept || "";
        getEl("env-detail-description").value = candidate.environment_description || "";
        getEl("env-detail-mapping").value = stringifyMappingRules(candidate.mapping_rules || []);

        renderSceneRecommendations({
            guidance: data.scene_guidance || "",
            recommended_scenes: recommendedScenes,
        });

        getEl("character-role-mapping-summary").value = characterResult.role_mapping_summary || "";
        getEl("character-bios-markdown").value = characterResult.character_biographies_markdown || "";
        getEl("character-result-card").style.display = "block";

        workflowState.environmentResult = {
            ...candidate,
            selected_worldview: workflowState.selectedWorldview,
            selected_genres: [...workflowState.selectedGenres],
            recommended_scenes: [...recommendedScenes],
            selected_scenes: [],
        };

        updateBundleConfirmButton();
        if (workflowState.selectedScenes.length > 0) {
            showSuccess("合并生成完成，已默认选中第一个推荐场景，你可以直接进入最终框架或手动切换");
        } else {
            showSuccess("合并生成完成，请检查人物结果");
        }
    } catch (err) {
        showError(err.message || "合并生成失败");
    } finally {
        hidePageLoading();
    }
}

function renderSceneRecommendations(data) {
    const card = getEl("scene-recommendation-card");
    const container = getEl("scene-selection");
    getEl("scene-guidance-text").textContent = data.guidance || "建议优先选择矛盾发生的主场景。系统会默认选中第一项，你也可以手动切换。";
    container.innerHTML = "";

    (data.recommended_scenes || []).forEach((scene) => {
        const el = document.createElement("div");
        el.className = "scene-option";
        el.dataset.value = scene.name;
        const tagHtml = scene.tag ? `<span class="scene-option__tag ${scene.from_pool === false ? "scene-option__tag--new" : ""}">${escapeHTML(scene.tag)}</span>` : "";
        el.innerHTML = `
            <div class="scene-option__name">${escapeHTML(scene.name)} ${tagHtml}</div>
            <div class="scene-option__reason">${escapeHTML(scene.reason || "")}</div>
        `;
        el.addEventListener("click", () => toggleScene(scene.name));
        container.appendChild(el);
    });

    if ((data.recommended_scenes || []).length === 0) {
        getEl("scene-guidance-text").textContent = "本次没有返回可选场景，暂时无法进入最终框架生成。请重新生成一次方向、场景和人物。";
    }

    updateSceneSelectionUI();
    card.style.display = "block";
}

function toggleScene(sceneName) {
    const idx = workflowState.selectedScenes.indexOf(sceneName);
    workflowState.selectedScenes = idx >= 0 ? [] : [sceneName];
    updateSceneSelectionUI();
    updateBundleConfirmButton();
}

function updateSceneSelectionUI() {
    const selectedSet = new Set(workflowState.selectedScenes);
    document.querySelectorAll(".scene-option").forEach((card) => {
        const scene = card.dataset.value;
        card.classList.toggle("scene-option--selected", selectedSet.has(scene));
    });
    getEl("selected-scene-count").textContent = `${workflowState.selectedScenes.length} 个`;
    if (workflowState.selectedScenes.length) {
        getEl("selected-scenes-preview").style.display = "block";
        getEl("selected-scenes-tags").innerHTML = workflowState.selectedScenes.map((scene) => `<span class="selected-tag">${escapeHTML(scene)}</span>`).join("");
    } else {
        getEl("selected-scenes-preview").style.display = "none";
        getEl("selected-scenes-tags").innerHTML = "";
    }
}

function updateBundleConfirmButton() {
    const ok = workflowState.characterResult && workflowState.selectedScenes.length > 0;
    getEl("confirm-env-btn").disabled = !ok;
}

function confirmBundleStep() {
    if (!workflowState.environmentResult) return showError("请先完成合并生成");
    if (!workflowState.selectedScenes.length) return showError("请至少选择一个场景");
    if (!workflowState.characterResult) return showError("请先生成人物结果");

    workflowState.environmentResult.environment_concept = getEl("env-detail-concept").value.trim();
    workflowState.environmentResult.environment_description = getEl("env-detail-description").value.trim();
    workflowState.environmentResult.selected_scenes = [...workflowState.selectedScenes];
    workflowState.characterResult.role_mapping_summary = getEl("character-role-mapping-summary").value.trim();
    workflowState.characterResult.character_biographies_markdown = getEl("character-bios-markdown").value;

    switchToStep(7);
    showSuccess("方向、场景和人物已确认，进入最终框架生成");
}

// ========================================
// Step 7 合并生成框架
// ========================================
function normalizeFrameworkText(text) {
    if (!text) return text;
    let t = text;
    t = t.replace(/【导语】[：:].*\n?/g, "");
    t = t.replace(/【第(一|二|三|四)阶段（(起|承|转|合)）[^】]*】\s*\n\s*【核心主题命名】\s*(.*)/g, (_, num, section, theme) => `第${num}阶段（${section}）：${theme.trim()}`);
    t = t.replace(/【第(一|二|三|四)阶段（(起|承|转|合)）[^】]*】/g, (_, num, section) => `第${num}阶段（${section}）：`);
    const cnNums = { 一: "1", 二: "2", 三: "3", 四: "4", 五: "5", 六: "6", 七: "7", 八: "8", 九: "9", 十: "10" };
    t = t.replace(/第(一|二|三|四|五|六|七|八|九|十)章[：:]?\s*/g, (_, cn) => `第${cnNums[cn] || cn}章：\n`);
    t = t.replace(/第(\d{1,2})章(?!：)/g, "第$1章：");
    t = t.replace(/【剧情】[：:]\s*/g, "- 剧情：");
    t = t.replace(/【文章情绪】[：:]\s*/g, "- 文章情绪：");
    t = t.replace(/【读者情绪】[：:]\s*/g, "- 读者情绪：");
    t = t.replace(/【本章节奏】[：:]\s*/g, "- 本章节奏：");
    t = t.replace(/\n{3,}/g, "\n\n");
    return t.trim();
}

async function generateFrameworkBundleStep() {
    if (!workflowState.originalOutlineText || !workflowState.parsedOutline || !workflowState.relationshipData || !workflowState.environmentResult || !workflowState.characterResult) {
        return showError("请先完成前面的全部步骤");
    }

    const userInstruction = getEl("framework-user-note").value.trim();

    showPageLoading("AI 正在一次生成新主线和完整框架...");
    try {
        const data = await postJSON("/api/workflow/framework_bundle", {
            original_outline_text: workflowState.originalOutlineText,
            parsed_outline: workflowState.parsedOutline,
            relationship_data: workflowState.relationshipData,
            environment_result: workflowState.environmentResult,
            character_result: workflowState.characterResult,
            user_instruction: userInstruction,
            target_audience: workflowState.targetAudience,
        });

        workflowState.storylineResult = data.storyline_result || {};
        workflowState.finalFramework = data.framework_result || {};

        const storyline = workflowState.storylineResult;
        getEl("new-story-background").value = storyline.background || "";
        getEl("new-story-opening-conflict").value = storyline.opening_conflict || "";
        getEl("new-story-protagonist-profile").value = storyline.protagonist_profile || "";
        getEl("new-story-main-events").value = storyline.main_events || "";
        getEl("new-story-ending").value = storyline.ending || "";
        getEl("new-story-summary").value = storyline.storyline_summary || "";
        getEl("storyline-result-card").style.display = "none";

        getEl("final-framework-text").value = normalizeFrameworkText(workflowState.finalFramework.final_text || "");
        getEl("framework-result-card").style.display = "block";

        setTimeout(() => renderDualGraphs(), 300);
        showSuccess("新的主线和小说框架生成完成");
    } catch (err) {
        showError(err.message || "最终框架生成失败");
    } finally {
        hidePageLoading();
    }
}

function inferNovelTitle() {
    const explicitTitle = (getEl("novel-title-input")?.value || "").trim();
    if (explicitTitle) return explicitTitle;

    const envName = workflowState.environmentResult?.target_environment || "";
    if (envName) return envName;

    const storyline = workflowState.storylineResult || {};
    const summary = storyline.storyline_summary || storyline.opening_conflict || "";
    if (summary) return summary.slice(0, 24);

    return "改编新小说";
}

function goToWritingStep() {
    const frameworkText = (getEl("final-framework-text")?.value || "").trim();
    if (!frameworkText) return showError("请先生成并确认最终框架");

    workflowState.finalFramework = workflowState.finalFramework || {};
    workflowState.finalFramework.final_text = frameworkText;
    if (getEl("rewrite-framework-text")) getEl("rewrite-framework-text").value = frameworkText;
    if (getEl("novel-title-input") && !getEl("novel-title-input").value.trim()) {
        getEl("novel-title-input").value = inferNovelTitle();
    }
    switchToStep(8);
    showSuccess("最终框架已确认，开始进入正文生成阶段");
}

async function generateNovelFromFramework() {
    const frameworkText = getCurrentFrameworkText();
    if (!frameworkText) return showError("缺少最终框架文本，请先粘贴、上传，或从第二步带入框架");

    workflowState.finalFramework = workflowState.finalFramework || {};
    workflowState.finalFramework.final_text = frameworkText;
    if (getEl("rewrite-framework-text") && getEl("rewrite-framework-text").value.trim() !== frameworkText) {
        getEl("rewrite-framework-text").value = frameworkText;
    }

    const title = (getEl("novel-title-input")?.value || "").trim();
    const model = getEl("novel-model-select")?.value || "volcengine";
    const enablePolish = !!getEl("novel-enable-polish")?.checked;

    stopWriteJobPolling();
    workflowState.chapterDrafts = [];
    workflowState.selectedDraftChapter = 1;
    workflowState.autoFollowDraftChapter = true;
    workflowState.writeJobId = "";
    workflowState.writeJobStatus = "queued";
    workflowState.writeLastNotifiedStatus = "";
    ensureChapterDrafts(10);
    renderChapterDraftList();
    renderChapterEditor();
    getEl("novel-generation-card").style.display = "block";
    getEl("generated-novel-card").style.display = "block";
    getEl("generated-novel-output-path").textContent = "生成中";
    getEl("generated-novel-text").value = "";
    getEl("generated-novel-word-count").textContent = "0 字";
    getEl("novel-job-status").textContent = "正在启动逐章生成任务";
    getEl("novel-job-progress").textContent = "0 / 10";
    getEl("novel-job-current-chapter").textContent = "—";
    updateChapterFollowButton();
    try {
        const data = await postJSON("/api/pipeline/write/start", {
            framework_text: frameworkText,
            title,
            model,
            enable_polish: enablePolish,
        });
        getEl("generated-novel-title").textContent = data.title || title || inferNovelTitle();
        startWriteJobPolling(data.job_id);
        showSuccess("已开始逐章生成正文，你可以实时查看并修改每章内容");
    } catch (err) {
        showError(err.message || "正文生成失败");
        stopWriteJobPolling();
    }
}

// ========================================
// 图谱
// ========================================
function buildGraphOption(data, colorOffset) {
    const characters = data.characters || [];
    const relationships = data.relationships || [];
    const groups = [...new Set(characters.map((c) => c.group || "未分组"))];
    const offset = colorOffset || 0;
    const groupColorMap = {};
    groups.forEach((g, i) => { groupColorMap[g] = GROUP_COLOR_POOL[(i + offset) % GROUP_COLOR_POOL.length]; });

    const nodes = characters.map((char, index) => ({
        id: char.name,
        name: char.name,
        symbolSize: Math.max(28, 48 - index * 2),
        category: groups.indexOf(char.group || "未分组"),
        itemStyle: {
            color: groupColorMap[char.group || "未分组"],
            borderColor: "#fff",
            borderWidth: 2,
            shadowBlur: 12,
            shadowColor: groupColorMap[char.group || "未分组"],
        },
        label: { show: true, fontSize: 11, color: "#fff", fontWeight: "bold" },
        _data: char,
    }));

    const links = relationships.map((rel) => ({
        source: rel.source,
        target: rel.target,
        value: rel.relation,
        lineStyle: { color: "#00d4ff", width: 1.5, opacity: 0.6, curveness: 0.2 },
        label: { show: true, formatter: rel.relation, fontSize: 9, color: "#aaa" },
    }));

    const categories = groups.map((g) => ({ name: g, itemStyle: { color: groupColorMap[g] } }));

    return {
        option: {
            backgroundColor: "transparent",
            tooltip: {
                trigger: "item",
                backgroundColor: "rgba(10, 14, 20, 0.9)",
                borderColor: "#00d4ff",
                borderWidth: 1,
                textStyle: { color: "#fff" },
            },
            legend: {
                data: groups,
                orient: "horizontal",
                bottom: 5,
                textStyle: { color: "#8899aa", fontSize: 10 },
                icon: "circle",
                itemWidth: 8,
                itemHeight: 8,
            },
            animationDuration: 1500,
            animationEasingUpdate: "quinticInOut",
            series: [{
                type: "graph",
                layout: "force",
                data: nodes,
                links,
                categories,
                roam: true,
                draggable: true,
                force: { repulsion: 400, gravity: 0.1, edgeLength: [100, 220], layoutAnimation: true },
                emphasis: { focus: "adjacency", lineStyle: { width: 3, opacity: 1 } },
                edgeSymbol: ["none", "arrow"],
                edgeSymbolSize: [4, 8],
            }],
        },
        relationships,
    };
}

function renderGraph(data) {
    const chartDom = getEl("graph-chart");
    if (!chartDom) return;
    if (graphChart) graphChart.dispose();
    graphChart = echarts.init(chartDom);
    const { option, relationships } = buildGraphOption(data, 0);
    graphChart.setOption(option);
    graphChart.on("click", function (params) {
        if (params.dataType === "node") showDetailPanel(params.data._data, relationships);
    });
}

function renderDualGraphs() {
    const originalData = workflowState.relationshipData;
    const newData = workflowState.characterResult;
    if (!originalData || !newData) return;

    const origDom = getEl("original-graph-chart");
    if (origDom) {
        if (originalGraphChart) originalGraphChart.dispose();
        originalGraphChart = echarts.init(origDom);
        const { option, relationships } = buildGraphOption(originalData, 0);
        originalGraphChart.setOption(option);
        originalGraphChart.on("click", function (params) {
            if (params.dataType === "node") showDetailPanel(params.data._data, relationships);
        });
    }

    const newDom = getEl("new-graph-chart");
    if (newDom) {
        if (newGraphChart) newGraphChart.dispose();
        newGraphChart = echarts.init(newDom);
        const { option, relationships } = buildGraphOption(newData, 0);
        newGraphChart.setOption(option);
        newGraphChart.on("click", function (params) {
            if (params.dataType === "node") showDetailPanel(params.data._data, relationships);
        });
    }
}

function showDetailPanel(character, relationships) {
    const panel = getEl("detail-panel");
    getEl("panel-title").textContent = character.name || "人物详情";
    const relatedRels = (relationships || []).filter((r) => r.source === character.name || r.target === character.name);
    let html = `
        <div class="panel-section"><div class="panel-label">描述</div><div class="panel-value">${escapeHTML(character.description || "暂无描述")}</div></div>
        <div class="panel-section"><div class="panel-label">阵营</div><div class="panel-value">${escapeHTML(character.group || "未知")}</div></div>
        <div class="panel-section"><div class="panel-label">功能位</div><div class="panel-value">${escapeHTML(character.role_function || character.original_role_slot || "未知")}</div></div>
        <div class="panel-section"><div class="panel-label">人物关系 (${relatedRels.length})</div>
    `;
    relatedRels.forEach((rel) => {
        const other = rel.source === character.name ? rel.target : rel.source;
        const dir = rel.source === character.name ? "→" : "←";
        html += `<div class="panel-relation">${dir} ${escapeHTML(other)}: ${escapeHTML(rel.relation)}</div>`;
    });
    html += "</div>";
    getEl("panel-body").innerHTML = html;
    panel.style.display = "block";
}

function closePanel() {
    getEl("detail-panel").style.display = "none";
}

// ========================================
// 示例
// ========================================
async function loadDemo() {
    try {
        const res = await fetch("/api/demo_text");
        const data = await res.json();
        if (data.error) return showError(data.error);
        getEl("input-outline-text").value = data.text || "";
        showSuccess("示例文本已加载");
    } catch {
        showError("加载示例文本失败");
    }
}

// ========================================
// 初始化
// ========================================
document.addEventListener("DOMContentLoaded", async function () {
    initParticles();
    initFileUpload();
    await loadWorkflowMetadata();

    for (let i = 2; i <= TOTAL_STEPS; i += 1) {
        const el = getEl(`stage-${i}`);
        if (el) el.style.display = "none";
    }
    getEl("stage-1").style.display = "block";

    window.addEventListener("resize", function () {
        if (graphChart) graphChart.resize();
        if (originalGraphChart) originalGraphChart.resize();
        if (newGraphChart) newGraphChart.resize();
    });
});
