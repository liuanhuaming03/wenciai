// 此文件由 frontend/js/main.js 按任务域拆分而来；保持原 index.html 页面风格、DOM 与交互不变。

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
        workflowState.blueprint = {};
        workflowState.chapterPlan = [];
        ensureChapterDrafts(data.chapter_count || 10); renderChapterDraftList(); renderChapterEditor();
        getEl("novel-generation-card").style.display = "block";
        startWriteJobPolling(jobId); showSuccess("正文生成任务已启动，章节将依次生成");
    } catch (err) { showError(err.message || "正文生成启动失败"); }
    finally { hidePageLoading(); }
}

function scheduleCurrentChapterAutosave() {
    if (!workflowState.writeJobId) return;
    if (workflowState.chapterAutosaveTimer) clearTimeout(workflowState.chapterAutosaveTimer);
    workflowState.chapterAutosaveTimer = setTimeout(() => saveCurrentChapterDraft(false), 900);
}

async function saveCurrentChapterDraft(manual = false) {
    const draft = getChapterDraft(workflowState.selectedDraftChapter);
    if (!draft || !workflowState.writeJobId) {
        if (manual) showError("当前还没有可保存的章节任务");
        return;
    }
    try {
        const data = await postJSON("/api/pipeline/write/chapter/save", {
            job_id: workflowState.writeJobId,
            chapter: draft.chapter,
            text: draft.text || "",
        });
        draft.savedAt = data.saved_at || draft.savedAt;
        draft.savedTextPath = data.saved_text_path || draft.savedTextPath || "";
        draft.wordCount = Number(data.word_count || draft.wordCount || 0);
        draft.edited = true;
        renderChapterEditor();
        updateMergedNovelPreview();
        if (manual) showSuccess(`第${draft.chapter}章已保存`);
    } catch (err) {
        showError(err.message || "章节保存失败");
    }
}

async function regenerateCurrentChapter() {
    const draft = getChapterDraft(workflowState.selectedDraftChapter);
    if (!draft || !workflowState.writeJobId) return showError("当前还没有可重生成的章节");
    if (!confirm(`将重新生成第${draft.chapter}章，并清空它之后章节的当前正文内容。确定继续吗？`)) return;
    showPageLoading(`正在准备重生成第${draft.chapter}章...`);
    try {
        const data = await postJSON("/api/pipeline/write/chapter/regenerate", {
            job_id: workflowState.writeJobId,
            chapter: draft.chapter,
        });
        workflowState.writeJobStatus = data.status || "running";
        startWriteJobPolling(workflowState.writeJobId);
        showSuccess(`第${draft.chapter}章已进入重生成队列`);
    } catch (err) {
        showError(err.message || "章节重生成失败");
    } finally {
        hidePageLoading();
    }
}

function downloadGeneratedNovelAsTxt() {
    const text = getMergedNovelDraftText();
    if (!text) return showError("还没有可导出的正文");
    const title = getEl("generated-novel-title")?.textContent || inferNovelTitle() || "改编新小说";
    downloadTextAsTxt(text, `${title}.txt`); showSuccess("正文已导出为 .txt 文件");
}
