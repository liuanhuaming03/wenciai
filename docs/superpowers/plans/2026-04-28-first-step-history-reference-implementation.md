# First Step History Reference Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move the relationship graph into the first step footer and wire the existing history reference experience into the `part2_edit` static frontend without leaving the user on a standalone relationship stage.

**Architecture:** Reuse the existing history reference and parse APIs, but simplify the frontend flow so relationship extraction becomes a first-step result panel rather than a blocking intermediate stage. Keep backend changes minimal and only add server routes/compatibility if the `part2_edit` backend is missing fields or endpoints already assumed by the frontend.

**Tech Stack:** Static HTML/CSS/JavaScript frontend, Flask backend, existing relationship graph rendering stack, browser-based manual verification.

---

### Task 1: Audit current frontend flow and define minimal DOM changes

**Files:**
- Modify: `/Users/anan/PycharmProjects/wenciai/frontend/index.html`
- Modify: `/Users/anan/PycharmProjects/wenciai/frontend/js/main.js`
- Modify: `/Users/anan/PycharmProjects/wenciai/frontend/css/style.css`

- [ ] **Step 1: Inspect the current stage markup and graph container usage**

Run:
```bash
rg -n "stage-1|stage-2|stage-3|step2-graph-card|history-reference" /Users/anan/PycharmProjects/wenciai/frontend/index.html
```
Expected: references to the history reference toggle, the current graph card, and the stage sections.

- [ ] **Step 2: Identify the step-transition logic that currently treats the graph as an intermediate step**

Run:
```bash
rg -n "parseOutlineStep|renderRelationshipResult|confirmRelationships|switchToStep\(" /Users/anan/PycharmProjects/wenciai/frontend/js/main.js
```
Expected: the functions controlling parse success, graph rendering, and world-selection transitions.

- [ ] **Step 3: Confirm the styling hooks that can be reused for a first-step footer result card**

Run:
```bash
rg -n "graph-container|stats-bar|relationship-summary-box|history-reference" /Users/anan/PycharmProjects/wenciai/frontend/css/style.css
```
Expected: existing graph and history-reference styles that can be reused with minimal visual churn.

### Task 2: Move relationship-result presentation into the first-step footer

**Files:**
- Modify: `/Users/anan/PycharmProjects/wenciai/frontend/index.html`
- Modify: `/Users/anan/PycharmProjects/wenciai/frontend/css/style.css`

- [ ] **Step 1: Add a hidden first-step relationship result section after the first-step content**

Insert markup under the first-step section that includes:
```html
<div class="stage-card relationship-result-card" id="step1-relationship-card" style="display:none;">
  <div class="relationship-result-card__header">
    <div>
      <div class="relationship-result-card__title">人物关系图</div>
      <div class="relationship-result-card__desc">解析完成后，会在这里展示当前拆解稿的人物关系与阵营结构。</div>
    </div>
    <span class="history-reference-badge">自动生成</span>
  </div>
  <div class="graph-container">
    <div id="graph-chart" class="graph-chart"></div>
  </div>
  <div class="stats-bar">...</div>
  <div class="relationship-summary-box">...</div>
</div>
```
Expected: graph DOM remains reusable, but is relocated to stage 1 footer.

- [ ] **Step 2: Remove the old blocking confirmation button from the standalone graph stage**

Delete the old stage-3 primary action:
```html
<button class="btn btn-primary" onclick="confirmRelationships()">...</button>
```
Expected: no UI path should require explicit relationship confirmation before worldview selection.

- [ ] **Step 3: Add CSS for the first-step footer card while preserving current style language**

Add rules like:
```css
.relationship-result-card {
  margin-top: 24px;
}
.relationship-result-card__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 20px;
}
.relationship-result-card__title {
  font-size: 28px;
  font-weight: 700;
  color: #2dd6ff;
}
.relationship-result-card__desc {
  margin-top: 8px;
  color: rgba(220, 232, 255, 0.72);
}
```
Expected: relationship results read as a natural first-step appendix rather than a separate page.

### Task 3: Rewire the parse flow so first-step results render without blocking the user

**Files:**
- Modify: `/Users/anan/PycharmProjects/wenciai/frontend/js/main.js`

- [ ] **Step 1: Update parse success handling to render relationship results into the first-step footer**

Adjust `parseOutlineStep()` so the success path follows this shape:
```javascript
workflowState.originalOutlineText = text;
workflowState.parsedOutline = data.parsed_outline || data;
workflowState.relationshipData = data.relationship_data || null;
workflowState.splitterResultText = text;

if (workflowState.relationshipData?.characters?.length) {
  renderRelationshipResult(workflowState.relationshipData);
} else {
  hideRelationshipResult();
  showError("人物关系数据为空，可能解析异常。");
}

switchToStep(4);
showSuccess("爆款小说拆解解析完成，已直接进入世界观选择");
```
Expected: relationship rendering happens as a result panel, not as the reason to pause on stage 3.

- [ ] **Step 2: Add a dedicated helper to hide/reset the first-step relationship result panel**

Add a helper like:
```javascript
function hideRelationshipResult() {
  const card = getEl("step1-relationship-card");
  if (card) card.style.display = "none";
}
```
Expected: empty or invalid parses do not leave stale graph UI hanging around.

- [ ] **Step 3: Update `renderRelationshipResult()` to target the new first-step card**

Modify it to use:
```javascript
getEl("step1-relationship-card").style.display = "block";
```
instead of toggling the old stage-3 card.
Expected: the graph appears at the page footer of step 1 as soon as relationship data is available.

- [ ] **Step 4: Make `confirmRelationships()` a harmless compatibility shim or remove callers entirely**

Use either:
```javascript
function confirmRelationships() {
  switchToStep(4);
}
```
or remove the function if no DOM references remain.
Expected: no dead control path points users back through a removed interaction.

### Task 4: Keep history reference in the first-step header and align it with the new flow

**Files:**
- Modify: `/Users/anan/PycharmProjects/wenciai/frontend/index.html`
- Modify: `/Users/anan/PycharmProjects/wienciai/frontend/js/main.js`
- Modify: `/Users/anan/PycharmProjects/wenciai/frontend/css/style.css`

- [ ] **Step 1: Verify the history-reference trigger remains in the first-step header row**

The first-step header should include both:
```html
<button ... id="history-reference-toggle">历史爆款参考</button>
<div class="stage-badge">当前步骤</div>
```
Expected: the entry sits visually in the title area rather than as a body-level card.

- [ ] **Step 2: Ensure history-reference actions only fill the parse input and do not auto-render the graph**

Keep the fill handlers limited to populating:
```javascript
getEl("input-outline-text").value = selectedReference.previewText;
workflowState.originalOutlineText = selectedReference.previewText;
```
Expected: the graph still appears only after the user actually runs the parse action.

- [ ] **Step 3: Preserve the existing collapse/expand interaction and adjust spacing if the panel overlaps stage content**

Update the relevant layout rules so the expanded reference console feels anchored beneath the first-step header and above the main content.
Expected: no overlap with the first-step textarea or clipped footer content.

### Task 5: Verify backend compatibility for history reference and parse responses

**Files:**
- Inspect: `/Users/anan/PycharmProjects/wenciai/backend/app.py`
- Inspect: `/Users/anan/PycharmProjects/wenciai/backend/services/adapter/llm_extractor.py`
- Inspect: `/Users/anan/PycharmProjects/wenciai/backend/services/splitter/novel_splitter.py`

- [ ] **Step 1: Confirm history-reference routes exist in the backend**

Run:
```bash
rg -n "history_reference|/api/history_reference" /Users/anan/PycharmProjects/wenciai/backend/app.py
```
Expected: dates/books/detail handlers already exist or are clearly absent.

- [ ] **Step 2: Confirm the parse endpoint returns `relationship_data`**

Run:
```bash
rg -n "relationship_data|parsed_outline|/api/workflow/parse" /Users/anan/PycharmProjects/wenciai/backend/app.py
```
Expected: frontend assumptions match the actual payload structure.

- [ ] **Step 3: If either piece is missing, add the minimal adapter route rather than redesigning the backend**

Use small compatibility wrappers in `backend/app.py` that return the shape:
```python
return jsonify({
    "parsed_outline": parsed_outline,
    "relationship_data": relationship_data,
})
```
Expected: frontend receives the same shape regardless of older branch implementation details.

### Task 6: Test the updated first-step flow end-to-end

**Files:**
- Test manually in browser against `/Users/anan/PycharmProjects/wenciai/frontend`
- Optionally verify backend endpoints in `/Users/anan/PycharmProjects/wenciai/backend/app.py`

- [ ] **Step 1: Run quick static and backend sanity checks**

Run:
```bash
python3 -m py_compile /Users/anan/PycharmProjects/wenciai/backend/app.py
node --check /Users/anan/PycharmProjects/wenciai/frontend/js/main.js
```
Expected: no syntax errors.

- [ ] **Step 2: Start the local app and load the updated page**

Run the branch’s normal local server command and open the UI in a browser.
Expected: the first-step header shows the history-reference trigger on the right.

- [ ] **Step 3: Verify the no-data state**

Open the first step before parsing anything.
Expected: the footer relationship result card is absent.

- [ ] **Step 4: Verify the history-reference happy path**

Use the history-reference panel to pick a sample, fill the parse input, and run parse.
Expected:
- history panel still behaves normally
- the graph appears at the bottom of step 1
- the flow state enters worldview selection

- [ ] **Step 5: Verify manual paste behavior**

Paste a valid split result directly into the parse input and run parse.
Expected: same graph/result behavior as the history-reference path.

- [ ] **Step 6: Commit implementation changes**

```bash
git add /Users/anan/PycharmProjects/wenciai/frontend/index.html \
        /Users/anan/PycharmProjects/wenciai/frontend/js/main.js \
        /Users/anan/PycharmProjects/wenciai/frontend/css/style.css \
        /Users/anan/PycharmProjects/wenciai/backend/app.py
git commit -m "move relationship graph into first step"
```
