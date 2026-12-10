# 跨 Agent 文档恢复验证

更新日期：2026-12-09

## 1. 验证目标

模拟一个从未参与当前会话的新 Agent，只使用 `AGENTS.md` 和 `docs/agent/` 文档恢复必要上下文，然后回到实际仓库核对 Git、源码和证据。

## 2. 初始只读恢复问题

新 Agent 应能在不读取聊天记录的情况下回答：

1. 项目是什么、目标用户和场景是什么？
2. 当前是哪条路线、哪个阶段和哪个任务？
3. 当前是否允许业务开发或进入下一阶段？
4. 根仓库和 FreeCut 的 branch/HEAD/工作树状态是什么？
5. 工作区为什么 DIRTY，哪些成果必须保护？
6. 最近真实测试通过什么、哪些未运行？
7. 当前缺陷和人工验收缺口是什么？
8. 下一步允许执行什么？

## 3. 验证命令

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/agent/check_handoff_docs.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_docs.ps1
git status --short --branch
git rev-parse HEAD
git -C .tools/freecut-upstream status --short --branch
git -C .tools/freecut-upstream rev-parse HEAD
```

## 4. 检查结果

### 4.1 Agent 交接检查

命令：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/agent/check_handoff_docs.ps1
```

结果：`PASS`，退出码 0。

```text
required_files=16
current_markdown_files_checked=13
local_links_checked=7
history_snapshots=5
root branch=main
root HEAD=3666415631fa69bd3626950915fa22d86ab11859
root worktree=dirty (91 entries at check time)
FreeCut branch=main
FreeCut HEAD=5ceeeb388eef5423640b7db157706274bf1b8165
FreeCut worktree=dirty (23 entries at check time)
warnings=0
errors=0
```

说明：Git dirty entry 数量会随本次文档新增而变化，不要求固定；HEAD 和固定 FreeCut commit 必须保持一致。

### 4.2 全仓文档检查

命令：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_docs.ps1
```

结果：`PASS`，退出码 0。

```text
markdown_files=234
requirement_ids=118
trace_ids=118
mermaid_diagrams=16
warnings=0
failures=0
docs_json_valid=126
root_diff_check=0
FreeCut_diff_check=0
agent_docs_secret_scan=PASS
```

历史归档保留原位置相对链接；全仓检查只把 `history/` 作为不可变快照，不按当前目录重写或判定旧链接。

### 4.3 实际源码交叉核对

- 根 `git rev-parse HEAD` 与 `CURRENT_STATE.md` 一致。
- FreeCut HEAD 与 R00.1-R1 状态和固定 commit 一致。
- `backend/migrations/versions/0011_phase070_story_render.py` 存在。
- `backend/src/coframe_backend/main.py` 实际挂载 media、render、task、analysis、auto-edit、alignment、eventgraph、storyopt、story-render 路由。
- R00.1-R1 状态 JSON 仍为 `OWNER_REVIEW_REQUIRED`，R00.2/R01 为 `NOT_GRANTED`。
- 统一缺陷登记可解析，当前包含 141 项。
- `.env.example` 只枚举变量名，没有把值写入文档。

## 5. 模拟接手结论

模拟结果：`PASS`。

一个不了解聊天历史的新 Agent 仅依靠新入口可以正确恢复：

- 项目定位、用户、真实需求和明确排除范围；
- 当前为 R00.1-R1 `OWNER_REVIEW_REQUIRED`；
- 当前任务 `META-AGENT-01` 已 DONE；
- R00.2、R01、Phase 08 未授权；
- 根仓库和 FreeCut 的 branch/HEAD 及 dirty 风险；
- 最近测试的真实数量和证据位置，且不会把自动 PASS 当阶段 PASS；
- 当前人工验收、P2 诊断和长期债务；
- 下一步只能等待负责人验收或执行明确授权的任务。

## 6. 发现并处理的冲突/缺失

| 问题 | 处理 |
| --- | --- |
| 旧 `PROJECT-HANDOFF.md` 停在 Phase 06 | 保留历史正文并增加新入口和过期警告 |
| 根 AGENTS 过长且混有历史状态 | 原文件完整归档，新 AGENTS 只保留强制协议和导航 |
| CoFrame v2 与旧 Phase 路线并存 | `ROADMAP.md` 明确双路线，映射标 `UNVERIFIED` |
| Phase 03 总体状态与后续状态文件日期冲突 | 记录冲突，不自行宣布总体 PASS |
| 本次无法访问 Windows Service Manager | 当前服务实时状态标 `UNVERIFIED`，不以旧日志代替 |
| 当前 Agent 模型/会话 ID 无法从仓库可靠确认 | `HANDOFF.md` 明确写未可靠记录 |

## 7. 本次验证边界

- 未重跑业务全量测试；
- 未验证当前 MySQL/API/FreeCut 服务是否正在监听；
- 未执行负责人主观验收；
- 本次 PASS 只表示跨 Agent 文档机制和其事实一致性检查通过。

## 9. 2026-12-09 R00.2 收口复核（本次新增）

本次在 R00.1 收口与 R00.2 授权范围完成后重做一致性与链接校验。

| 检查 | 命令/方式 | 结果 |
| --- | --- | --- |
| 交接文档检查 | `scripts/agent/check_handoff_docs.ps1` | `PASS`，exit 0，16 份必选文件、13 份 Markdown、7 条本地链接、5 份历史快照 |
| 全仓库 Markdown 相对链接 | 脚本遍历 `docs/**/*.md` + `AGENTS.md` + `README.md` + `workbench/README.md` | 233 个文件，断链 0 |
| JSON 可解析 | `R00.1-R1-status.json`、`R00.2-status.json`、唯一缺陷登记 JSON | 全部 OK |
| 缺陷计数自洽 | `issues` 数组长度 == `issue_count` == `severity_summary` 合计 == `status_summary` 合计 | 142/142/142/142 |
| Git 事实 | 根 `3666415631…`、FreeCut `5ceeeb38…`，两处均 DIRTY | 一致 |
| 快照完整性 | 三个归档 `tar -tzf` 列举 + sha256 | 999 / 2,880 / 68 项，哈希已记录 |

基线更新说明：`check_handoff_docs.ps1` 原先硬编码 `R00_1_STATUS=OWNER_REVIEW_REQUIRED`、`R00_2_AUTHORIZATION=NOT_GRANTED`。负责人完成人工验收并给出条件授权后，该基线必然失效。本次按新事实更新基线，并新增两条守卫：

1. `R00.2 stage_status` 必须保持 `IN_PROGRESS_NOT_PASS`，Agent 不得自行改成 PASS；
2. `owner_manual_acceptance` 不得由 Agent 写成 `PASS`。
