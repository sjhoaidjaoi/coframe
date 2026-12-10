# 上游来源登记表

更新日期：2026-12-09

| 项目 | 固定版本 | 获取日期 | 主许可证 | 包管理/工具链 | R00.1 / R00.2 用途 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| FreeCut | `5ceeeb388eef5423640b7db157706274bf1b8165`，2026-10-29 | 2026-12-09 | MIT | Node.js 22+、npm 11+、`package-lock.json` v3、npm 11.8.0 | R00.1 首选产品底座；R00.2 唯一权威可写时间线（经 `window.freecut.editProject` 驱动） | 已部署、构建、编辑和导出 |
| OpenCut | `e668010778568641babef2cc40be4703ae6916d6`，2026-09-24 | 2026-12-09 | MIT | proto/moon、Rust、TypeScript、Bun | 重写方向与插件/API/MCP 参考 | 仅源码预审 |
| OpenCut Classic | `cf5e79e919144200294fb9fed22a222592a0aeea`，2026-05-17 | 2026-12-09 | MIT | Bun 1.2.18、Next 16、Rust/WASM | R00.1 命令历史/动作层参考；R00.2 仅引用 `MediaTime`（120,000 ticks/s）与帧率常量作外部对照 | 已归档，不直接合并 |
| MakeMyClip Editor | `a64efe20dab55a426213d4cc2e1a76776e10020f`，2026-12-06 | 2026-12-09 | MIT | Node.js 24+、pnpm 12.16.1、TypeScript、FFmpeg | R00.1 Agent 工具/op log/undo 参考；R00.2 借鉴 op log 分离与 `expectedRev` CAS 语义（CoFrame 侧重新实现） | 源码预审，不直接双编辑器合并 |

## FreeCut

- 官方仓库：<https://github.com/walterlow/freecut>
- 隔离目录：`.tools/freecut-upstream`
- 实际版本：`0.0.0`，产品自称 Beta。
- 锁文件安装包数：425。
- 生产构建：成功，`dist` 共 605 个文件、约 197,725,496 bytes。
- 浏览器要求：Chrome/Edge 113+；WebGPU、WebCodecs、OPFS、File System Access。
- 状态：真实运行和真实 MP4 导出通过；上游官方 lifecycle final profile 回归仍失败。

## OpenCut

- 官方仓库：<https://github.com/OpenCut-app/OpenCut>
- 关键结论：新仓库正在重写，`apps/web/src/routes/editor.tsx` 当前显示 “Coming soon”。
- Editor API、插件、MCP、headless 和 scripting 是计划项，不是已实现能力。
- Rust `MediaTime` 以 120,000 ticks/second 表示时间，适合作为整数时间基参考。

## OpenCut Classic

- 官方仓库：<https://github.com/OpenCut-app/opencut-classic>
- README 明确标记归档，不再维护。
- 已实现 `CommandManager`、`Command`、`BatchCommand`、选择恢复、时间线快照、迁移和动作层。
- `apps/web/src/core/managers/commands.ts` 维护 undo/redo 栈；大量时间线命令实现真实逆操作。
- 适合借鉴，不建议作为 CoFrame 第二正式工作台。

## R00.2 复用边界（新增）

R00.2 的源码级审计结论见 [`r002.1-fusion-matrix.md`](r002.1-fusion-matrix.md)，逐文件归属见 [`r002.4-originality-matrix.md`](r002.4-originality-matrix.md)。要点：

- FreeCut 直接运行，未修改其时间线 schema、动作语义、渲染管线与 UI；
- MakeMyClip 与 OpenCut Classic 的源码**未被复制**，只借鉴设计语义；
- CoFrame 自研代码全部位于 `workbench/` 与 `scripts/r00_2/`，合计 3,104 行；
- 不引入第二套编辑器（ADR-014）。

## MakeMyClip Editor

- 官方仓库：<https://github.com/MakeMyClip/editor>
- 关键目录：
  - `src/tools/`：单工具 schema/handler；
  - `src/timeline/`：CompositionDoc、结构化 op、compile、op log；
  - `src/mcp/`：Timeline 读取、编辑、撤销、Redo、转写、导出工具；
  - `src/session/`：操作日志和快照；
  - `src/ffmpeg/`：参数数组和安全的 FFmpeg 调用。
- `applyOpsTracked` 对每个 op 生成逆操作，并把整个 batch 作为一个 undo 单元。
- `composition.json` 与 `composition-ops.json` 分离，revision 和 CAS 用于人/Agent 共同编辑。
- 已知限制：CompositionDoc 有意只支持单一主视频层和有限 compositing；不能直接承担 FreeCut 的全部专业效果。

## 获取与复现

R00.1 可复现 FreeCut 部署入口：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/r00_1/setup_freecut.ps1
```

脚本固定 commit、执行 `npm ci` 和生产构建。`.tools/` 被 Git 忽略，不把上游源码、依赖或二进制写入提交。
