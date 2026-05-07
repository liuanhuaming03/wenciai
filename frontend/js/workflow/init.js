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
    // 第一步：先检查认证状态，未登录且 OAuth 启用时立即跳转
    const status = await checkAuthStatus();
    if (status.oauth_enabled && !status.logged_in) {
        redirectToOAuthLogin();
        return;
    }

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

    try {
        await loadCurrentUser();
        await loadTaskSidebarList({ autoSelectLatest: true });
        if (!workflowState.currentTaskId) startNewTaskDraft();
    } catch (err) {
        renderTaskSidebar();
        showError(err.message || "初始化任务导航失败");
        startNewTaskDraft();
    }

    // 启动认证心跳轮询
    startAuthHeartbeat();
});
