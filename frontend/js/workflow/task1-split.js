// 此文件由 frontend/js/main.js 按任务域拆分而来；保持原 index.html 页面风格、DOM 与交互不变。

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

