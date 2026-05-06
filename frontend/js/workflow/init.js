// 此文件由 frontend/js/main.js 按任务域拆分而来；保持原 index.html 页面风格、DOM 与交互不变。

// ========================================
// 章节编辑器事件
// ========================================
function initChapterEditorEvents() {
    const editor = getEl("chapter-editor-text"); if (!editor) return;
    editor.addEventListener("input", () => {
        const draft = getChapterDraft(workflowState.selectedDraftChapter); if (!draft) return;
        draft.text = editor.value; draft.edited = true;
        draft.savedAt = null;
        if (getEl("chapter-editor-word-count")) getEl("chapter-editor-word-count").value = `${countDraftChars(draft.text)} 字`;
        renderChapterDraftList(); updateMergedNovelPreview(); renderChapterEditor();
        if (typeof scheduleCurrentChapterAutosave === "function") scheduleCurrentChapterAutosave();
    });
}

// ========================================
// DOMContentLoaded
// ========================================
document.addEventListener("DOMContentLoaded", async () => {
    initParticles();
    initFileUpload();
    initTaskSidebarInteractions();
    initChapterEditorEvents();
    await loadWorkflowMetadata();
    renderHistoryReferencePanel();
    renderHistoryReferenceStatus();
    await loadHistoricalReferenceDates({ preserveSelection: false, silent: true });
    hideRelationshipResult();
    switchToStep(1);

    // OAuth 登录状态检查
    checkAuthStatus().then((status) => {
        if (status.logged_in) {
            console.log('[OAuth] 已登录:', status.user?.userName);
        } else if (status.oauth_enabled) {
            console.log('[OAuth] 未登录，OAuth 已启用，API 调用时将自动跳转登录');
        } else {
            console.log('[OAuth] OAuth 未启用（开发模式）');
        }
    });
    try {
        await loadCurrentUser();
        await loadTaskSidebarList({ autoSelectLatest: true });
        if (!workflowState.currentTaskId) startNewTaskDraft();
    } catch (err) {
        renderTaskSidebar();
        showError(err.message || "初始化任务导航失败");
        startNewTaskDraft();
    }
});
