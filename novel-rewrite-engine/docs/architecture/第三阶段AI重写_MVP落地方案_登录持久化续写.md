# 第三阶段 AI 重写 MVP 落地方案：登录、持久化、续写

修改的地方总结：大的叫task；分环节叫step3_taskid；4.4 checkpoint_path 可以删掉

本文档把当前第三阶段小说生成部分收敛成一个最小可跑通 MVP，目标是：

- 用户能登录
- 第三步生成任务可持久化
- 页面刷新后还能继续看进度
- 用户回家后重新登录还能继续
- 每章只保留两份稿子：
  - AI 生成稿
  - 用户编辑后的最终稿

当前文档基于这两套真实结构整理：

- 独立生成器仓库：
  - `generators/novel_generator_v18.py`
  - `outputs/chapter_blueprints/*`
  - `outputs/generated_novels/checkpoint/*`
  - `outputs/generated_novels/references/*`
  - `outputs/generated_novels/result/*`
- merged 仓库后端接入链：
  - `backend/app.py`
  - `backend/services/rewrite_engine/bridge.py`
  - `novel-rewrite-engine/scripts/backend_generate.py`

---

## 1. MVP 范围

当前阶段先只做这 5 张表：

1. `users`
2. `projects`
3. `write_jobs`
4. `chapters`
5. `chapter_versions`

这样已经足够支撑：

- 用户登录
- 第三步任务状态持久化
- 刷新后继续查看
- 回家后重新登录继续查看
- 每章只保留两份内容版本

---

## 2. 当前第三步真实产物落盘位置

第三步生成器当前真实落盘位置如下：

### 2.1 最终正文

路径：

```text
outputs/generated_novels/result/*.txt
```

### 2.2 已完成章节断点

路径：

```text
outputs/generated_novels/checkpoint/*_checkpoint.txt
```

说明：

- 当前是整本已完成章节拼接后的断点文本
- 不是每章一个独立 checkpoint 文件

### 2.3 蓝图与章节规划

路径：

```text
outputs/chapter_blueprints/*_blueprint.json
```

内容包含：

- `blueprint`
- `chapters`

也就是：

- 故事蓝图
- 10 章章节规划

### 2.4 每章 references / scene card / RAG 轨迹聚合

路径：

```text
outputs/generated_novels/references/*_references.json
outputs/generated_novels/references/*_references.md
```

其中 JSON 里已经聚合了每章的：

- `scene_card`
- `query_labels`
- `group_items`
- `per_source`
- `diagnostics`

### 2.5 当前没有独立持久化的运行态

当前这些状态在独立生成器里主要还是运行内存，不是独立长期存储：

- 每章 `prev_summary`
- 每章生成前后的多个中间版本
- 当前任务进度

在 merged 仓库里，这部分主要体现在 `backend/app.py` 的：

- `WRITE_JOBS`
- `job["chapters"]`
- `job["status"]`
- `job["current_stage"]`

这意味着：

- 浏览器简单刷新时，如果后端进程没停，还有机会继续查
- 一旦服务重启或换设备重新访问，纯内存任务态就会丢

所以 MVP 最关键的第一件事，就是把 `WRITE_JOBS` 迁到数据库。

---

## 3. MVP 数据模型总览

### 3.1 `users`

用途：

- 登录
- 绑定用户自己的项目、任务和编辑内容

### 3.2 `projects`

用途：

- 一部小说 / 一个改编项目
- 保存第三步最终框架输入
- 作为所有章节和任务的聚合根

### 3.3 `write_jobs`

用途：

- 一次第三步生成任务
- 替代后端内存里的 `WRITE_JOBS`

### 3.4 `chapters`

用途：

- 当前项目下每一章的当前状态
- 存 AI 稿、用户稿、summary、checkpoint

### 3.5 `chapter_versions`

用途：

- 每章只保留两份版本
- `ai_draft`
- `user_edited`

这样可以避免日志无限增长。

---

## 4. 五个表的详细字段设计与代码映射

这一节不再给 SQL，而是专门说明：

- 每张表要有哪些字段
- 每个字段在当前项目中对应什么真实对象
- 它来源于哪段代码或哪类文件产物

### 4.1 `users`

用途：

- 登录
- 绑定用户自己的项目、任务和编辑内容

建议字段：

| 字段名 | 类型建议 | 含义 | 当前项目对应位置 |
|---|---|---|---|
| `user_id` | bigint | 用户主键 | 当前项目里还没有，需要新增 |
| `username` | varchar(64) | 登录用户名 | 当前项目里还没有，需要新增 |
| `password_hash` | varchar(255) | 密码哈希 | 当前项目里还没有，需要新增 |
| `nickname` | varchar(64) | 显示昵称 | 当前项目里还没有，需要新增 |
| `status` | tinyint | 用户状态：正常/禁用 | 当前项目里还没有，需要新增 |
| `created_at` | datetime | 创建时间 | 当前项目里还没有，需要新增 |
| `updated_at` | datetime | 更新时间 | 当前项目里还没有，需要新增 |

说明：

- 这张表是纯新增表，当前第三步生成器和当前 merged 后端都还没有用户体系。
- 因为你们现在只做 MVP，所以这张表只承担最基本的登录绑定作用。

### 4.2 `projects`

用途：

- 一部小说 / 一个改编项目
- 保存第三步最终框架输入
- 作为所有章节和任务的聚合根

Step3_task，状态值

建议字段：

| 字段名 | 类型建议 | 含义 | 当前项目对应位置 |
|---|---|---|---|
| `project_id` | bigint | 项目主键 | 当前项目里还没有，需要新增 |
| `user_id` | bigint | 所属用户 | 未来关联 `users.user_id` |
| `title` | varchar(255) | 项目标题 / 小说标题 | 来自 [generators/novel_generator_v18.py:2834](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:2834) 的 `title` 入参 |
| `source_outline_text` | longtext | 第三步最终框架输入 | 来自 merged 仓库 [backend/app.py:227](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:227) 的 `framework_text` |
| `blueprint_path` | varchar(500);存文本 | 本项目最新蓝图文件路径 | 来自 [generators/novel_generator_v18.py:3076](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:3076) 到 [3078](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:3078) |
| `reference_json_path` | varchar(500)（路径不用存） | 最新 references JSON 路径 | 来自 [generators/novel_generator_v18.py:3083](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:3083) 到 [3092](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:3092) |
| `result_path` | varchar(500) | 最终正文文件路径 | 来自 [generators/novel_generator_v18.py:3079](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:3079) 到 [3082](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:3082) |
| `current_status` | varchar(32) | 项目当前状态：draft/running/completed/failed | 参考 merged 仓库 [backend/app.py:186](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:186)、[242](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:242)、[292](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:292)、[334](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:334) |
| `created_at` | datetime | 创建时间 | 当前项目里还没有，需要新增 |
| `updated_at` | datetime | 更新时间 | 当前项目里还没有，需要新增 |

说明：

- `projects` 是你们后面“用户回家再回来还能接着看”的核心入口。
- 同一个用户可以有多个项目，一本小说对应一个 `project_id`。

### 4.3 `write_jobs`

用途：

- 一次第三步生成任务
- 替代当前 merged 仓库后端内存里的 `WRITE_JOBS`

最直接的代码来源是：

- [backend/app.py:182](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:182) `create_write_job_record()`
- [backend/app.py:204](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:204) `upsert_job_chapter()`
- [backend/app.py:227](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:227) `run_write_job()`

建议字段：

| 字段名 | 类型建议 | 含义 | 当前项目对应位置 |
|---|---|---|---|
| `job_id` | bigint 或 varchar(64) | 任务主键 | merged 仓库当前是 [backend/app.py:185](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:185) 的 `job_id` |
| `project_id` | bigint | 所属项目 | 当前项目里还没有，需要新增 |
| `user_id` | bigint | 所属用户 | 当前项目里还没有，需要新增 |
| `title` | varchar(255) | 本次任务标题 | merged 仓库 [backend/app.py:187](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:187) |
| `model_name` | varchar(64) | 本次模型名 | merged 仓库 [backend/app.py:188](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:188) |
| `enable_polish` | tinyint/bool | 是否开启润色 | merged 仓库 [backend/app.py:189](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:189) |
| `status` | varchar(32) | queued/running/completed/error/paused | merged 仓库 [backend/app.py:186](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:186) 及后续状态流转 |
| `current_stage` | varchar(128) | 当前阶段描述 | merged 仓库 [backend/app.py:192](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:192)、[243](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:243)、[248](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:248)、[260](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:260)、[272](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:272)、[288](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:288)、[293](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:293) |
| `current_chapter` | int | 当前正在生成的章节号 | merged 仓库 [backend/app.py:193](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:193)、[271](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:271)、[287](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:287) |
| `chapter_count` | int | 总章节数 | merged 仓库 [backend/app.py:194](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:194)、[253](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:253) |
| `completed_chapters` | int | 已完成章节数 | merged 仓库 [backend/app.py:195](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:195)、[286](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:286)、[304](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:304) |
| `output_path` | varchar(500) | 最终正文文件路径 | merged 仓库 [backend/app.py:197](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:197)、[295](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:295)、[323](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:323) |
| `novel_text` | longtext | 最终全文缓存 | merged 仓库 [backend/app.py:198](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:198)、[296](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:296)、[324](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:324) |
| `word_count` | int | 最终全文字数 | merged 仓库 [backend/app.py:199](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:199)、[297](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:297)、[325](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:325) |
| `error_message` | text | 失败原因 | merged 仓库 [backend/app.py:200](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:200)、[335](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:335) |
| `created_at` | datetime | 任务创建时间 | merged 仓库 [backend/app.py:190](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:190) |
| `updated_at` | datetime | 最近更新时间 | merged 仓库 [backend/app.py:191](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:191)、[238](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:238)、[337](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:337) |
| `started_at` | datetime | 实际开始生成时间 | 当前项目里还没有，需要新增 |
| `finished_at` | datetime | 实际完成时间 | 当前项目里还没有，需要新增 |

说明：

- 这张表最重要，因为它直接决定“刷新后还能不能接着查状态”。
- 现在这些信息都在内存里，MVP 就是把这些字段完整迁进数据库。

### 4.4 `chapters`

用途：

- 当前项目下每一章的当前状态
- 这是“继续生成”和“回家后继续编辑”的核心表

字段来源分两部分：

- merged 仓库运行态章节字段：
  - [backend/app.py:204](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:204) 到 [224](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:224)
- 独立生成器真实产物字段：
  - [generators/novel_generator_v18.py:2661](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:2661) 到 [2686](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:2686)
  - [generators/novel_generator_v18.py:2895](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:2895) 到 [3055](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:3055)

建议字段：

| 字段名 | 类型建议 | 含义 | 当前项目对应位置 |
|---|---|---|---|
| `chapter_id` | bigint | 章节主键 | 当前项目里还没有，需要新增 |
| `project_id` | bigint | 所属项目 | 当前项目里还没有，需要新增 |
| `job_id` | bigint | 来源任务 | 当前项目里还没有，需要新增 |
| `chapter_no` | int | 章节序号 | merged 仓库 [backend/app.py:211](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:211) 的 `chapter`；独立生成器 [generators/novel_generator_v18.py:2671](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:2671) |
| `chapter_title` | varchar(255) | 章节标题 | 当前第三步代码里没有稳定单独标题，可先留空 |
| `plot` | text | 章节剧情规划 | merged 仓库 [backend/app.py:213](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:213)、[257](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:257)；独立生成器 [generators/novel_generator_v18.py:2672](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:2672) |
| `emotion` | varchar(255) | 章节情绪 | merged 仓库 [backend/app.py:214](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:214)、[258](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:258)；独立生成器 [generators/novel_generator_v18.py:2673](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:2673) |
| `hook` | text | 本章钩子 | merged 仓库 [backend/app.py:215](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:215)、[259](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:259)；独立生成器 [generators/novel_generator_v18.py:2674](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:2674) |
| `status` | varchar(32) | pending/generating/completed/edited | merged 仓库 [backend/app.py:212](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:212)、[266](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:266)、[278](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:278) |
| `budget` | int | 本章预算字数 | merged 仓库 [backend/app.py:216](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:216)、[270](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:270)；独立生成器 [generators/novel_generator_v18.py:2897](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:2897) |
| `ai_draft_text` | longtext | AI 生成后的当前稿 | merged 仓库 [backend/app.py:217](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:217)、[282](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:282)；独立生成器 [generators/novel_generator_v18.py:3029](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:3029) |
| `user_final_text` | longtext | 用户编辑后的最终稿 | 当前项目里还没有，需要新增 |
| `summary_json` | json | 本章摘要，供下一章衔接 | merged 仓库 [backend/app.py:220](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:220)、[285](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:285)；独立生成器 [generators/novel_generator_v18.py:3031](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:3031) 到 [3050](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:3050) |
| `checkpoint_path`（或许可以与ai_draft合并） | varchar(500) | 当前整本断点文件路径 | merged 仓库 [backend/app.py:219](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:219)、[284](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:284)；独立生成器 [generators/novel_generator_v18.py:2646](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:2646) 到 [2654](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:2654) |
| `scene_card_json` | json | 本章场景卡 | 来自独立生成器 [generators/novel_generator_v18.py:2678](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:2678)；当前 merged 仓库还没单独接这层 |
| `word_count_ai` | int | AI 稿字数 | merged 仓库 [backend/app.py:218](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:218)、[283](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:283)；独立生成器 [generators/novel_generator_v18.py:3025](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:3025) |
| `word_count_final` | int | 用户最终稿字数 | 当前项目里还没有，需要新增 |
| `created_at` | datetime | 创建时间 | 当前项目里还没有，需要新增 |
| `updated_at` | datetime | 更新时间 | 当前项目里还没有，需要新增 |

说明：

- 这张表就是你后面“刷新后继续生成”和“用户回家再来还能继续改”的真正基础。
- 如果只做 MVP，不一定要把 `scene_card_json` 放进第一版，但我建议预留。

### 4.5 `chapter_versions`（最后再加）

用途：

- 每章只保留两份版本
- 避免每次编辑都无限追加日志

”保存“；每章自动保存

建议字段：

| 字段名 | 类型建议 | 含义 | 当前项目对应位置 |
|---|---|---|---|
| `version_id` | bigint | 版本主键 | 当前项目里还没有，需要新增 |
| `chapter_id` | bigint | 所属章节 | 当前项目里还没有，需要新增 |
| `version_type` | varchar(32) | `ai_draft` / `user_edited` | 当前项目里还没有，需要新增 |
| `content` | longtext | 版本正文内容 | `ai_draft` 来自 [backend/app.py:282](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:282) 或 [generators/novel_generator_v18.py:3029](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/novel_generator_v18.py:3029)；`user_edited` 未来来自前端保存接口 |
| `operator_user_id` | bigint | 操作者用户 ID | 当前项目里还没有，需要新增 |
| `created_at` | datetime | 版本生成时间 | 当前项目里还没有，需要新增 |

保存策略：

- 每章最多只保留两类：
  - 一条 `ai_draft`
  - 一条 `user_edited`
- 如果用户再次修改，不新增第三条，而是覆盖 `user_edited` 那条。

---

## 5. 五个表和当前项目真实代码的对应关系

为了方便你们后面落库，这里用一句话把关系再压缩一下：

### 5.1 `users`

- 当前代码里还没有，需要作为新登录系统的起点新增。

### 5.2 `projects`

- 对应“一个用户的一本书 / 一个第三步重写项目”。
- 核心内容来自：
  - 第三步输入框架文本
  - 蓝图文件路径
  - references 文件路径
  - 最终正文路径

### 5.3 `write_jobs`

- 直接对应 merged 仓库 [backend/app.py:182](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:182) 到 [200](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:200) 的任务字典结构。

### 5.4 `chapters`

- 直接对应 merged 仓库 [backend/app.py:204](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:204) 到 [224](/Users/xiaoruan/Desktop/wenciai_part2_edit/backend/app.py:224) 的章节字典结构。
- 再补上独立生成器里真实已经产出的：
  - summary
  - checkpoint
  - scene_card

### 5.5 `chapter_versions`

- 当前项目里还是未来新增逻辑。
- 但它的数据来源已经非常明确：
  - AI 生成稿来自当前第三步生成完成时
  - 用户编辑稿来自未来章节保存接口

---

## 6. 第三步继续生成的接口设计

### 6.1 创建第三步生成任务

`POST /api/projects/{project_id}/write-jobs`

用途：

- 用户点击“开始生成”
- 创建一条 `write_jobs`
- 初始化任务状态
- 启动后台线程或任务

请求示例：

```json
{
  "model_name": "volc",
  "enable_polish": true
}
```

返回示例：

```json
{
  "job_id": 1001,
  "project_id": 2001,
  "status": "queued"
}
```

### 6.2 查询任务状态

`GET /api/write-jobs/{job_id}`

用途：

- 页面刷新后重新拉任务状态
- 前端轮询这个接口

返回示例：

```json
{
  "job_id": 1001,
  "project_id": 2001,
  "status": "running",
  "current_stage": "正在生成第 4 章",
  "current_chapter": 4,
  "chapter_count": 10,
  "completed_chapters": 3,
  "chapters": [
    {
      "chapter_no": 1,
      "status": "completed",
      "word_count_ai": 986
    },
    {
      "chapter_no": 2,
      "status": "completed",
      "word_count_ai": 1032
    }
  ]
}
```

### 6.3 继续生成

`POST /api/write-jobs/{job_id}/resume`

用途：

- 后端重启后继续
- 用户回家重新登录后继续
- 从未完成章节继续跑

请求示例：

```json
{
  "from_chapter": 4
}
```

说明：

- `from_chapter` 可选
- 不传时后端自动推断

返回示例：

```json
{
  "job_id": 1001,
  "status": "running",
  "resume_from_chapter": 4
}
```

### 6.4 获取项目章节列表

`GET /api/projects/{project_id}/chapters`

用途：

- 用户重新登录后查看整本书当前状态
- 编辑器加载章节目录

### 6.5 保存用户编辑稿

`POST /api/chapters/{chapter_id}/save-edit`

用途：

- 用户修改章节后保存
- 覆盖当前最终稿
- 同时保留一份 `user_edited` 版本

请求示例：

```json
{
  "content": "这里是用户编辑后的章节正文"
}
```

---

## 7. Flask 后端接口伪代码

下面这版伪代码按你们当前 merged 仓库风格来写，贴近 `backend/app.py + services/rewrite_engine/bridge.py` 的组织方式。

```python
from flask import Flask, jsonify, request, g
from sqlalchemy.orm import Session

from db import SessionLocal
from models import User, Project, WriteJob, Chapter, ChapterVersion
from services.auth import verify_password, create_login_token, login_required
from services.rewrite_runner import start_write_job_async, resume_write_job_async
from services.chapter_service import upsert_chapter_version

app = Flask(__name__)


@app.before_request
def bind_db_session():
    g.db = SessionLocal()


@app.teardown_request
def close_db_session(exc):
    db = getattr(g, "db", None)
    if db:
        if exc:
            db.rollback()
        db.close()


@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.get_json() or {}
    username = str(data.get("username") or "").strip()
    password = str(data.get("password") or "").strip()

    user = g.db.query(User).filter(User.username == username).first()
    if not user or not verify_password(password, user.password_hash):
        return jsonify({"message": "用户名或密码错误"}), 401

    token = create_login_token(user_id=user.user_id)
    return jsonify({
        "token": token,
        "user": {
            "user_id": user.user_id,
            "username": user.username,
            "nickname": user.nickname,
        }
    })


@app.route("/api/projects", methods=["POST"])
@login_required
def create_project():
    data = request.get_json() or {}
    title = str(data.get("title") or "").strip() or "未命名项目"
    source_outline_text = str(data.get("source_outline_text") or "").strip()

    project = Project(
        user_id=g.current_user.user_id,
        title=title,
        source_outline_text=source_outline_text,
        current_status="draft",
    )
    g.db.add(project)
    g.db.commit()
    g.db.refresh(project)

    return jsonify({
        "project_id": project.project_id,
        "title": project.title,
        "status": project.current_status,
    })


@app.route("/api/projects/<int:project_id>/write-jobs", methods=["POST"])
@login_required
def create_write_job(project_id: int):
    data = request.get_json() or {}
    model_name = str(data.get("model_name") or "volc").strip() or "volc"
    enable_polish = bool(data.get("enable_polish", True))

    project = (
        g.db.query(Project)
        .filter(Project.project_id == project_id, Project.user_id == g.current_user.user_id)
        .first()
    )
    if not project:
        return jsonify({"message": "项目不存在"}), 404

    job = WriteJob(
        project_id=project.project_id,
        user_id=g.current_user.user_id,
        status="queued",
        current_stage="排队中",
        chapter_count=10,
        completed_chapters=0,
        model_name=model_name,
        enable_polish=enable_polish,
    )
    g.db.add(job)
    g.db.commit()
    g.db.refresh(job)

    project.current_status = "running"
    g.db.commit()

    start_write_job_async(
        job_id=job.job_id,
        project_id=project.project_id,
        user_id=g.current_user.user_id,
    )

    return jsonify({
        "job_id": job.job_id,
        "project_id": project.project_id,
        "status": job.status,
    })


@app.route("/api/write-jobs/<int:job_id>", methods=["GET"])
@login_required
def get_write_job_status(job_id: int):
    job = (
        g.db.query(WriteJob)
        .filter(WriteJob.job_id == job_id, WriteJob.user_id == g.current_user.user_id)
        .first()
    )
    if not job:
        return jsonify({"message": "任务不存在"}), 404

    chapters = (
        g.db.query(Chapter)
        .filter(Chapter.project_id == job.project_id)
        .order_by(Chapter.chapter_no.asc())
        .all()
    )

    return jsonify({
        "job_id": job.job_id,
        "project_id": job.project_id,
        "status": job.status,
        "current_stage": job.current_stage,
        "current_chapter": job.current_chapter,
        "chapter_count": job.chapter_count,
        "completed_chapters": job.completed_chapters,
        "chapters": [
            {
                "chapter_id": ch.chapter_id,
                "chapter_no": ch.chapter_no,
                "status": ch.status,
                "word_count_ai": ch.word_count_ai,
                "word_count_final": ch.word_count_final,
            }
            for ch in chapters
        ],
    })


@app.route("/api/write-jobs/<int:job_id>/resume", methods=["POST"])
@login_required
def resume_write_job(job_id: int):
    data = request.get_json() or {}
    manual_from_chapter = data.get("from_chapter")

    job = (
        g.db.query(WriteJob)
        .filter(WriteJob.job_id == job_id, WriteJob.user_id == g.current_user.user_id)
        .first()
    )
    if not job:
        return jsonify({"message": "任务不存在"}), 404

    chapters = (
        g.db.query(Chapter)
        .filter(Chapter.project_id == job.project_id)
        .order_by(Chapter.chapter_no.asc())
        .all()
    )

    if manual_from_chapter:
        resume_from = int(manual_from_chapter)
    else:
        completed = [
            ch.chapter_no
            for ch in chapters
            if ch.status in ("completed", "edited")
        ]
        resume_from = (max(completed) + 1) if completed else 1

    if resume_from > 10:
        return jsonify({
            "job_id": job.job_id,
            "status": "completed",
            "message": "10章均已完成，无需继续生成",
        })

    job.status = "running"
    job.current_stage = f"准备从第 {resume_from} 章继续生成"
    g.db.commit()

    resume_write_job_async(
        job_id=job.job_id,
        project_id=job.project_id,
        user_id=g.current_user.user_id,
        from_chapter=resume_from,
    )

    return jsonify({
        "job_id": job.job_id,
        "status": "running",
        "resume_from_chapter": resume_from,
    })


@app.route("/api/projects/<int:project_id>/chapters", methods=["GET"])
@login_required
def get_project_chapters(project_id: int):
    project = (
        g.db.query(Project)
        .filter(Project.project_id == project_id, Project.user_id == g.current_user.user_id)
        .first()
    )
    if not project:
        return jsonify({"message": "项目不存在"}), 404

    chapters = (
        g.db.query(Chapter)
        .filter(Chapter.project_id == project.project_id)
        .order_by(Chapter.chapter_no.asc())
        .all()
    )

    return jsonify({
        "project_id": project.project_id,
        "chapters": [
            {
                "chapter_id": ch.chapter_id,
                "chapter_no": ch.chapter_no,
                "status": ch.status,
                "has_ai_draft": bool(ch.ai_draft_text),
                "has_user_final": bool(ch.user_final_text),
            }
            for ch in chapters
        ]
    })


@app.route("/api/chapters/<int:chapter_id>/save-edit", methods=["POST"])
@login_required
def save_chapter_edit(chapter_id: int):
    data = request.get_json() or {}
    content = str(data.get("content") or "")

    chapter = (
        g.db.query(Chapter)
        .join(Project, Project.project_id == Chapter.project_id)
        .filter(Chapter.chapter_id == chapter_id, Project.user_id == g.current_user.user_id)
        .first()
    )
    if not chapter:
        return jsonify({"message": "章节不存在"}), 404

    chapter.user_final_text = content
    chapter.word_count_final = len("".join(content.split()))
    chapter.status = "edited"

    upsert_chapter_version(
        db=g.db,
        chapter_id=chapter.chapter_id,
        version_type="user_edited",
        content=content,
        operator_user_id=g.current_user.user_id,
    )

    g.db.commit()

    return jsonify({
        "chapter_id": chapter.chapter_id,
        "status": chapter.status,
        "word_count_final": chapter.word_count_final,
    })
```

---

## 8. SQLAlchemy / PyMySQL 落库代码骨架

下面这版骨架按你们 merged 仓库未来最自然的目录来设计：

```text
backend/
  db/
    __init__.py
    base.py
    session.py
    models.py
    repositories.py
```

### 8.1 `backend/db/base.py`

```python
from sqlalchemy.orm import declarative_base

Base = declarative_base()
```

### 8.2 `backend/db/session.py`

```python
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

DB_USER = os.getenv("MYSQL_USER", "root")
DB_PASSWORD = os.getenv("MYSQL_PASSWORD", "123456")
DB_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
DB_PORT = os.getenv("MYSQL_PORT", "3306")
DB_NAME = os.getenv("MYSQL_DB", "wenciai_mvp")

DATABASE_URL = (
    f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    "?charset=utf8mb4"
)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=3600,
    future=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    future=True,
)
```

### 8.3 `backend/db/models.py`

```python
from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text, JSON, func, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    nickname: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[DateTime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[DateTime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)


class Project(Base):
    __tablename__ = "projects"

    project_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    source_outline_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    blueprint_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    reference_json_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    current_status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    created_at: Mapped[DateTime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[DateTime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    user = relationship("User")


class WriteJob(Base):
    __tablename__ = "write_jobs"

    job_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.project_id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    current_stage: Mapped[str | None] = mapped_column(String(128), nullable=True)
    current_chapter: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chapter_count: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    completed_chapters: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    model_name: Mapped[str | None] = mapped_column(String(64), nullable=True, default="volc")
    enable_polish: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    output_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[DateTime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[DateTime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[DateTime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[DateTime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    project = relationship("Project")
    user = relationship("User")


class Chapter(Base):
    __tablename__ = "chapters"
    __table_args__ = (
        UniqueConstraint("project_id", "chapter_no", name="uk_chapters_project_no"),
    )

    chapter_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.project_id", ondelete="CASCADE"), nullable=False)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("write_jobs.job_id", ondelete="SET NULL"), nullable=True)
    chapter_no: Mapped[int] = mapped_column(Integer, nullable=False)
    chapter_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    plot: Mapped[str | None] = mapped_column(Text, nullable=True)
    emotion: Mapped[str | None] = mapped_column(String(255), nullable=True)
    hook: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    ai_draft_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_final_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    checkpoint_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    word_count_ai: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    word_count_final: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[DateTime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[DateTime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    project = relationship("Project")
    job = relationship("WriteJob")


class ChapterVersion(Base):
    __tablename__ = "chapter_versions"
    __table_args__ = (
        UniqueConstraint("chapter_id", "version_type", name="uk_versions_chapter_type"),
    )

    version_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey("chapters.chapter_id", ondelete="CASCADE"), nullable=False)
    version_type: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    operator_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[DateTime] = mapped_column(DateTime, server_default=func.now(), nullable=False)

    chapter = relationship("Chapter")
    operator = relationship("User")
```

### 8.4 `backend/db/repositories.py`

```python
from sqlalchemy.orm import Session

from .models import Chapter, ChapterVersion, Project, WriteJob


def upsert_project_chapter(
    db: Session,
    *,
    project_id: int,
    chapter_no: int,
    job_id: int | None = None,
) -> Chapter:
    chapter = (
        db.query(Chapter)
        .filter(Chapter.project_id == project_id, Chapter.chapter_no == chapter_no)
        .first()
    )
    if chapter:
        if job_id is not None:
            chapter.job_id = job_id
        return chapter

    chapter = Chapter(
        project_id=project_id,
        job_id=job_id,
        chapter_no=chapter_no,
        status="pending",
    )
    db.add(chapter)
    db.flush()
    return chapter


def upsert_chapter_version(
    db: Session,
    *,
    chapter_id: int,
    version_type: str,
    content: str,
    operator_user_id: int | None = None,
) -> ChapterVersion:
    row = (
        db.query(ChapterVersion)
        .filter(
            ChapterVersion.chapter_id == chapter_id,
            ChapterVersion.version_type == version_type,
        )
        .first()
    )
    if row:
        row.content = content
        row.operator_user_id = operator_user_id
        return row

    row = ChapterVersion(
        chapter_id=chapter_id,
        version_type=version_type,
        content=content,
        operator_user_id=operator_user_id,
    )
    db.add(row)
    db.flush()
    return row


def mark_job_running(db: Session, job: WriteJob, stage: str, current_chapter: int | None = None) -> None:
    job.status = "running"
    job.current_stage = stage
    job.current_chapter = current_chapter
    db.flush()


def mark_job_completed(db: Session, job: WriteJob, output_path: str) -> None:
    job.status = "completed"
    job.current_stage = "整本正文生成完成"
    job.current_chapter = None
    job.output_path = output_path
    db.flush()


def sync_project_status(db: Session, project: Project, status: str) -> None:
    project.current_status = status
    db.flush()
```

### 8.5 初始化建表

```python
from db.base import Base
from db.session import engine
from db import models  # noqa: F401

Base.metadata.create_all(bind=engine)
```

---

## 9. 第三步任务运行时如何落库

建议把你们现在后端进度回调事件直接映射到数据库更新：

### 9.1 `started`

- 更新 `write_jobs.status = running`
- 更新 `write_jobs.current_stage = 正在准备蓝图与章节规划`

### 9.2 `plan_ready`

- 初始化 10 条 `chapters`
- 写入每章：
  - `plot`
  - `emotion`
  - `hook`

### 9.3 `chapter_started`

- `chapters.status = generating`
- `write_jobs.current_chapter = n`
- `write_jobs.current_stage = 正在生成第 n 章`

### 9.4 `chapter_completed`

- 更新 `chapters.ai_draft_text`
- 更新 `chapters.summary_json`
- 更新 `chapters.checkpoint_path`
- 更新 `chapters.word_count_ai`
- `chapters.status = completed`
- `upsert chapter_versions(ai_draft)`

### 9.5 用户保存编辑稿

- 更新 `chapters.user_final_text`
- 更新 `chapters.word_count_final`
- `chapters.status = edited`
- `upsert chapter_versions(user_edited)`

### 9.6 `completed`

- 更新 `write_jobs.status = completed`
- 更新 `write_jobs.output_path`
- 更新 `projects.current_status = completed`

---

## 10. 刷新后继续、回家后继续的核心规则

必须做到这 3 条：

1. 前端持有 `project_id` 和 `job_id`
2. 后端所有任务进度写数据库，不只写内存
3. 恢复时通过 `chapters` 判断“已完成到第几章”

恢复规则建议：

- 查当前项目下所有章节
- 找 `status in ('completed', 'edited')` 的最大 `chapter_no`
- 下一章就是继续起点
- 如果 10 章都完成，则直接返回 `completed`

---

## 11. 最小落地顺序

建议按这个顺序推进：

1. 先建这 5 张表
2. 补用户登录
3. 把 `WRITE_JOBS` 迁成数据库表 `write_jobs`
4. 把每章生成结果迁到 `chapters`
5. 做 `resume` 接口
6. 做用户编辑保存接口
7. 最后再考虑把蓝图、scene card、reference trace 独立拆表

---

## 12. 结论

对你们现在这个阶段来说，最小可跑通 MVP 不需要把第三步所有产物都高度范式化。

最稳的做法是：

- 用 `users` 解决登录
- 用 `projects` 聚合一本书
- 用 `write_jobs` 保存任务态
- 用 `chapters` 保存每章当前内容
- 用 `chapter_versions` 只保留两份版本

这样就能同时满足：

- 登录
- 刷新后继续看
- 回家后重新登录继续
- 每章只保留两份稿子
- 后续再逐步扩展数据库结构
