from pathlib import Path

root = Path("frontend")
main_path = root / "js" / "main.js"
text = main_path.read_text(encoding="utf-8")

m_step1 = "// ========================================\n// Step 1: AI 拆解"
m_step2 = "// ========================================\n// Step 2: 进入改编工作流"
m_step7 = "// ========================================\n// Step 7: AI重写 / 正文生成"
m_graph = "// ========================================\n// 人物关系图谱渲染 (保留)"
m_names = "// ========================================\n// 批量姓名替换"
m_init = "// ========================================\n// 章节编辑器事件"

i_step1 = text.index(m_step1)
i_step2 = text.index(m_step2)
i_step7 = text.index(m_step7)
i_graph = text.index(m_graph)
i_names = text.index(m_names)
i_init = text.index(m_init)

header = "// 此文件由 frontend/js/main.js 按任务域拆分而来；保持原 index.html 页面风格、DOM 与交互不变。\n\n"

parts = {
    "common.js": text[:i_step1],
    "task1-split.js": text[i_step1:i_step2],
    "task2-adapt.js": text[i_step2:i_step7] + "\n\n" + text[i_graph:i_names] + "\n\n" + text[i_names:i_init],
    "task3-write.js": text[i_step7:i_graph],
    "init.js": text[i_init:],
}

workflow_dir = root / "js" / "workflow"
workflow_dir.mkdir(parents=True, exist_ok=True)

for old_file in workflow_dir.glob("*.js"):
    old_file.unlink()

for filename, content in parts.items():
    (workflow_dir / filename).write_text(header + content.lstrip(), encoding="utf-8")

index_path = root / "index.html"
html = index_path.read_text(encoding="utf-8")

old_variants = [
    '''    <script src="js/main.js"></script>''',
    '''    <script src="js/workflow/core.js"></script>
    <script src="js/workflow/split.js"></script>
    <script src="js/workflow/adapt.js"></script>
    <script src="js/workflow/write.js"></script>
    <script src="js/workflow/graph.js"></script>
    <script src="js/workflow/names.js"></script>
    <script src="js/workflow/init.js"></script>''',
]

new = '''    <script src="js/workflow/common.js"></script>
    <script src="js/workflow/task1-split.js"></script>
    <script src="js/workflow/task2-adapt.js"></script>
    <script src="js/workflow/task3-write.js"></script>
    <script src="js/workflow/init.js"></script>'''

for old in old_variants:
    if old in html:
        html = html.replace(old, new)

if new not in html:
    raise RuntimeError("index.html 中未找到可替换的 script 标签")

index_path.write_text(html, encoding="utf-8")
