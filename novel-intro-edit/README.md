# novel-intro-edit

第四步「导语优化 / 导语重编辑」后端模块。

## 目录说明

```text
novel-intro-edit/
├── README.md
└── intro_editor/
    ├── routes.py              # Flask Step 4 API 注册
    ├── editor.py              # 三段编辑流程：首句生成、结构重组、逐句润色
    ├── llm_client.py          # LLM 调用封装
    ├── memory_manager.py      # 技能库和案例库读取
    ├── prompts.py             # 导语编辑提示词
    ├── examples.json          # 导语编辑 few-shot 示例
    └── skills/
        ├── first_sentence.json
        ├── structure.json
        └── sentence_rewrite.json
```

## 后端接入

`backend/app.py` 会把本目录加入 `sys.path`，然后通过：

```python
from intro_editor.routes import init_intro_edit_routes
```

注册第四步接口：

```text
POST /api/workflow/step4/intro/generate_first
POST /api/workflow/step4/intro/restructure
POST /api/workflow/step4/intro/polish
POST /api/workflow/step4/intro/run_all
POST /api/workflow/step4/save
GET  /api/workflow/step4/load
```

其中导语编辑能力放在本目录；任务草稿持久化仍复用 `backend/services/workflow_state/`，避免重复维护任务状态和 MySQL / 文件存储逻辑。

## 统一接口

如果外部系统不需要前端三段交互，可以直接调用：

```text
POST /api/workflow/step4/intro/run_all
```

最小请求体：

```json
{
  "original_intro_text": "原始导语文本"
}
```

可选字段：

- `selected_first_sentence`: 直接指定第一句，不走自动选中候选
- `candidate_index`: 未指定第一句时，从候选列表中选第几个，默认 `0`
- `selected_skills`: 传给逐句润色阶段的技能名列表
- `genre`
- `style`

返回内容同时包含：

- `candidates`
- `selected_candidate`
- `selected_first_sentence`
- `restructured_text`
- `polished_text`
- `changes`
- `sentence_changes`
