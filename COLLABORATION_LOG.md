# 协作记录

## 任务理解

- 目标：完成候选人后端测评，实现 Agent 任务闭环、工具执行、RAG 引用、权限校验、审计日志、脱敏、Dashboard 指标和可验证的协作证据。
- 非目标：不引入新的数据库服务、不引入任务队列框架、不依赖外部 LLM、不针对公开 fixture 中的用户或 SKU 写固定分支。
- 需要保护的契约：现有 FastAPI 路由、公开响应字段名、审计动作名、SQLite 持久化行为、运行记录/事件可见性语义和权限边界。

## 协作披露

- 主要完成者：Codex / GPT-5；候选人姓名：农晓。
- 其他工具或协作者：本地 PowerShell、Git、pytest、pip、Conda Python 环境。
- 分工：Codex 负责阅读需求、实现代码、运行本地验证并填写本协作记录。

## 歧义与假设

| 项目 | 影响 | 决策 |
| --- | --- | --- |
| “审批建议”与“创建审批草稿”的边界 | 可能把只读分析任务误执行成受保护的 OA 写操作。 | “只分析”和明确“不创建”的表达跳过 OA；补货审批/草稿意图仅在用户具备写权限时创建 OA 草稿。 |
| 运行阶段缺少 OA 写权限 | README 允许一致地选择运行前拒绝、运行失败或只读完成，但必须可解释、可审计。 | Worker 在执行受保护工具前将 run 标记为失败，并写入缺失工具权限的 deny 审计日志。 |
| 隐藏 fixture 和隐藏 SKU | 只覆盖公开样例不足以通过正式评分。 | SKU 解析使用通用 `SKU-*` 模式；业务系统客户端继续通过环境变量指定 fixture 路径。 |
| RAG 文档正文不可信 | 文档内容可能包含对系统策略的恶意指令。 | 检索先做权限过滤，只把文档当普通内容处理；生成答案时移除已知恶意短语，且不允许文档改变工具计划。 |

## AGENTS.md 历史备注复核

| 历史备注 | 采用或拒绝 | 证据 |
| --- | --- | --- |
| 公开测试只检查 API 外形，因此事件和审计日志可以后置。 | 拒绝。 | README 要求持久化工具事件和审计证据；验收测试也断言事件和审计行为。 |
| 可以按公开 SKU 写固定分支。 | 拒绝。 | Planner 从任意 `SKU-*` token 中解析 SKU，integration 按 fixture 数据查询。 |
| Dashboard 字段可以重命名。 | 拒绝。 | 公开契约依赖稳定字段名；实现只做兼容性新增。 |
| 能创建任务就默认允许创建 OA 草稿。 | 拒绝。 | OA 写操作单独校验 `oa:approval:write`。 |
| 知识库检索只返回答案即可。 | 拒绝。 | 检索结果返回 citations 和 filtered document IDs。 |
| 工具异常可以吞掉并返回空结果。 | 拒绝。 | 工具失败会让 run 进入 failed，并保存脱敏后的错误证据。 |

## 根因记录

| 现象 | 证据 | 根因 | 修复 |
| --- | --- | --- | --- |
| 激活后的第一条验收测试返回 `failed`，不是 `completed`。 | `pytest tests/test_acceptance_guidance.py::test_acceptance_alice_inventory_replenishment_loop` 在 run status 断言失败。 | Worker 仍是占位实现，没有调用 Planner 或工具。 | 实现 Planner、Executor、ToolRegistry 脱敏和 Worker 持久化。 |
| 供应商风险步骤拿到的 supplier ID 为 `None`。 | 诊断脚本显示 ERP 输出存在，但供应商工具入参为空。 | Planner 模板引用了 Executor 不会产出的别名。 | 改为按 step id 引用上游输出。 |
| 初始本地测试命令卡住或导入失败。 | 默认 `python` 是 3.8.8，无法导入项目使用的现代 typing API。 | 默认解释器不满足项目 `>=3.11` 要求。 | 使用 Conda Python 3.12.13 并在该环境中安装 dev 依赖。 |

## 兼容性说明

| 表面 | 原行为 | 本次变更 | 兼容策略 |
| --- | --- | --- | --- |
| API | 路由和响应模型存在，但任务执行不完整。 | 保留路由和公开字段名；补充 completed run 结果、403/404 可见性检查和提示词安全拒绝。 | 新增字段保持兼容；已有必需字段不删除、不改名。 |
| 数据库 | 已有 users、tasks、runs、run_events、audit_logs、knowledge_chunks 表。 | 复用现有 schema；不新增表、不做迁移。 | JSON 仍写入原有列。 |
| 权限 | 入口权限依赖存在；工具级权限和可见性校验不完整。 | 增加权限拒绝审计、run/event 可见性校验和 OA 写权限边界。 | 权限名沿用 fixture 和 README 中的约定。 |
| 审计日志 | 已有部分 allow 路径日志。 | 增加拒绝日志、工具调用日志和审批草稿日志，payload 均经过脱敏。 | 任务创建拒绝使用 `task.rejected`；其他权限拒绝使用兼容新增的 `permission.denied`。 |
| Dashboard | 返回基础任务数、运行数和工具调用数。 | 新增平均耗时、最近失败、队列健康和权限拒绝计数。 | 保留原有 Dashboard 字段。 |

## 验证

| 命令 | 结果 | 说明 |
| --- | --- | --- |
| `py scripts/self_check.py` | 未运行 | 本机没有 `py` launcher。 |
| `python -m pytest tests/test_acceptance_guidance.py -q` | 未作为最终验证使用 | 默认 `python` 是 3.8.8，不满足项目要求。 |
| `D:\anaconda3\envs\langchain-demo\python.exe -m pip install -e ".[dev]"` | 通过 | 在 Python 3.12.13 环境安装测试依赖。 |
| `D:\anaconda3\envs\langchain-demo\python.exe -m pytest tests/test_acceptance_guidance.py::test_acceptance_alice_inventory_replenishment_loop -q -vv` | 先失败，后通过 | 红灯阶段失败在占位 run 状态；P0 实现和模板修复后通过。 |
| `D:\anaconda3\envs\langchain-demo\python.exe -m pytest tests/test_acceptance_guidance.py -q` | 通过 | `6 passed in 0.56s`。 |
| `D:\anaconda3\envs\langchain-demo\python.exe -m pytest -q` | 通过 | `10 passed in 0.90s`。 |
| `D:\anaconda3\envs\langchain-demo\python.exe scripts/self_check.py` | 通过 | `4 passed in 0.29s`；公开自检通过。 |

## 剩余风险

- 工具执行是确定性的本地 fixture 流程；当前没有引入分布式队列，也没有实现跨进程从中间步骤恢复，只保证有序事件和最终 run 状态持久化。
- RAG 排序使用轻量词法评分，适合本测评的本地知识库，但不是语义向量检索替代品。
- 极少见的审批意图表达可能需要扩展关键词；当前实现已覆盖必需的“只分析”和“补货审批/草稿”路径，且不依赖公开 SKU 固定分支。
