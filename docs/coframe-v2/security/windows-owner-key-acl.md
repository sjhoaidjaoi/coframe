# Windows 下 owner key 的实际权限边界（R00.2.5-T02-R2）

- 日期：2026-12-12
- 主机：`LAPTOP-78BR211V`，用户 `wangiii`，Windows 10.0.26200 x64，Node v24.22.2
- 证据：`.tools/r00.2.5-t02-r2/logs/windows-acl.txt`
- 结论：**LOCAL_TRUSTED_OPERATOR_ONLY**。本地原型**不具备**操作系统级 owner key 隔离，不得对外宣称生产级权限隔离。

## 1. owner key 约定路径

| 项 | 值 |
| --- | --- |
| 默认路径 | `%USERPROFILE%\.coframe\owner-key.json`（本机 `C:\Users\wangiii\.coframe\owner-key.json`） |
| 实现 | `workbench/src/principal.mjs`：`writeOwnerKey` 写入后 best-effort `chmod 0o600`；`loadOwnerKey` 拒绝仓库内路径 |
| 当前状态 | 该文件**尚未创建**；本报告中没有任何 key 内容、keyId 或签名 |

## 2. 实测 ACL（2026-12-12）

逐级检查 `C:\` → `C:\Users\wangiii` → `Desktop` → 仓库 → `.tools/...`，使用 `Get-Acl` 读取真实 DACL：

| 路径 | 关键 ACE |
| --- | --- |
| `C:\Users\wangiii` | DACL 受保护（`AreAccessRulesProtected=True`）；`Everyone Allow FullControl`（显式）、SYSTEM、Administrators、`wangiii`、两个 capability SID（仅 Traverse） |
| `C:\Users\wangiii\Desktop` | `Everyone Allow FullControl`（继承）、`CodexSandboxUsers Allow ReadAndExecute`（显式）、`wangiii Allow FullControl` |
| `C:\Users\wangiii\Desktop\coframe` | `Everyone Allow FullControl`（继承）、`CodexSandboxUsers Allow Modify`（显式）、`wangiii Allow FullControl`；另有一条 `Everyone Deny DeleteSubdirectoriesAndFiles` |

## 3. 结论

1. `Everyone` 在用户目录、桌面和仓库上拥有 `FullControl`，且部分为继承权限。
2. 存在 `CodexSandboxUsers` 组 ACE（仓库上为 `Modify`，桌面上为 `ReadAndExecute`）。
3. 同一 Windows 用户账户下的任意进程（包括由该账户启动的 Codex/AI 进程）都能读取 `%USERPROFILE%\.coframe\owner-key.json`；`chmod 0600` 在 Windows 上只是 best-effort，**不是** ACL 隔离证明。
4. 因此权限模型只能成立为：
   - 能证明的安全性质：不持有 owner key 的调用方无法伪造恢复授权（HMAC-SHA256 + 计划摘要绑定 + 单次 nonce + 有效期）；
   - 不能证明的安全性质：同一 Windows 账户下的进程无法读取 owner key。
5. 不得声称“Codex 进程无法访问 owner key”，除非有真实操作系统隔离证据（独立账户、独立 ACL 边界或独立主机）。

## 4. 影响与后续

- 恢复写操作仍只允许 owner 管理入口，AI 入口在拿锁之前就 fail-closed（`RECOVERY_REQUIRES_OWNER`）。
- 生产级隔离需要：专用低权限账户运行 AI/Codex、owner key 放在该账户不可读的路径（ACL 显式拒绝）、或使用 OS keystore / 硬件密钥。以上均未在本阶段实现，列为已知风险。
- 该假设同时写入 `docs/coframe-v2/acceptance/R00.2.5-T02-acceptance.md` §6.4 与 `R00.2.5-T02-status.json -> task_r2_recovery_authorization.windows_acl`。
