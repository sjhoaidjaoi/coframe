# CoFrame 仓库清理报告（2026-12-11）

> 本次清理只处理**可重新生成、且不含研发证据**的产物。所有判断均基于实际内容、引用关系与 Git 跟踪状态，
> 不依据文件名、大小、修改时间或未跟踪状态单独判断。**未执行** `git clean -fdx`、`git reset --hard` 等不可逆操作。

## 1. 清理范围与口径

- 工作目录：仓库根 `C:\Users\wangiii\Desktop\coframe`
- 扫描方式：全仓库递归（含 `.git`、`.venv`、`.tools`、`media_data`）
- 清理前：**138,183 个文件 / 49,839.76 MB**
- 清理后：见 §5（同一口径重扫）

## 2. 分类结论

| 类别 | 含义 | 本次处理 |
| --- | --- | --- |
| KEEP | 必须保留 | 全部保留，未改动 |
| CLEAN | 已确认可安全清理 | 删除（见 §3） |
| IGNORE | 保留本地但不入库 | 保留；`.gitignore` 收紧（见 §4） |
| ARCHIVE | 有历史价值，建议归档 | 保留本地，不入库（见 §4） |
| REVIEW | 用途不明确，需负责人确认 | 列出但**未删除**（见 §6） |

## 3. 实际删除（CLEAN）

| 路径 | 文件数 | 占用 | 判定依据 |
| --- | ---: | ---: | --- |
| `.mypy_cache/` | 18 | 33.61 MB | mypy 静态检查缓存，`.gitignore` 第 14 行已忽略，可任意重建 |
| `.ruff_cache/` | 291 | 0.20 MB | ruff 缓存，`.gitignore` 第 15 行已忽略，可任意重建 |
| `.tools/__pycache__/` | 1 | 0.02 MB | Python 字节码缓存，`.gitignore` 第 11 行已忽略 |
| **合计** | **310** | **33.83 MB** | 均为工具缓存，不参与运行、不构成证据 |

删除前已逐项确认：以上路径**均未被 Git 跟踪**（`git ls-files` 中不存在），删除后无代码引用变化。

`.pytest_cache/`（0 字节空目录）删除时被当前文件沙箱拒绝（`Access is denied`，属环境限制），
目录本身为空、已被 `.gitignore` 忽略，**保持原状**，不影响任何功能。

## 4. 保留并收紧忽略规则（IGNORE / ARCHIVE）

### 4.1 保留的本地产物（不入库）

| 路径 | 大小 | 类别 | 说明 |
| --- | ---: | --- | --- |
| `GT-01-review.zip` | 11.39 MB | ARCHIVE | GT-01 阶段审阅包，历史验收证据，不得删除 |
| `docs.zip` | 3.98 MB | ARCHIVE | 2026-11-30 文档快照，历史证据 |
| `CoFrame-R00.2-R1-final-repair-review.zip` | 3.27 MB | ARCHIVE | R00.2-R1 定向修复审阅包 |
| `phase-03-1-1-5-r1-acceptance.zip` | 0.71 MB | ARCHIVE | Phase 03.1.1.5-R1 验收包 |
| `CoFrame-R00.2-R1-acceptance-closure-review.zip` | 0.43 MB | ARCHIVE | R00.2-R1 收口审阅包 |
| `GT-01-R1-review.zip` | 0.16 MB | ARCHIVE | GT-01-R1 审阅包 |
| `CoFrame-GT-02-review.zip` | 0.06 MB | ARCHIVE | GT-02 审阅包 |
| `.tools/`（含上游仓库 `dist/` 188.6 MB、`node_modules/` 1,107.6 MB） | ≈1.3 GB | IGNORE | 本地工具与集成证据区，含真实执行工作区与渲染产物，**不得删除** |
| `.venv/`、`media_data/`、`media_data_test/`、`datasets/` | 大 | IGNORE | 本地依赖与媒体数据，不入库 |
| `.workbuddy/` | 小 | IGNORE | 本地 Agent 工作记忆目录，属其他工具，不触碰 |

### 4.2 本次新增/收紧的忽略规则

```gitignore
/*.zip              # 根目录阶段性审阅/归档压缩包一律不入库（docs/references 下官方材料不受影响）
node_modules/
.pnpm-store/
*.tsbuildinfo
.eslintcache
```

原有规则已覆盖 `.env*`、`secrets/`、`*.pem|key|p12`、`.venv/`、`.tools/`、`media_data*/`、`datasets/`、
`*.mp4|mov|mkv|avi|wav|m4a|aac`、`logs/`、`*.log`、`tmp/`、`.workbuddy/` 等敏感与大体积内容，未发现缺口。

## 5. 清理后结果

- 删除文件：310 个（其中 3 个目录实际存在于磁盘），释放 **33.83 MB**
- 清理后全仓库重扫（同一口径）：**137,876 个文件 / 49,805.94 MB**（清理前 138,183 / 49,839.76 MB，差 307 文件 / 33.82 MB）
- Git 跟踪文件数：1,020（清理前后一致，未被清理影响）
- 敏感文件核查：`.env`、`.env.test` 均被忽略且未入库；仓库中无密钥、Token、数据库文件

## 6. 仍需负责人确认（REVIEW，未删除）

1. `.tools/freecut-upstream/node_modules/`（1.1 GB）与 `dist/`（188.6 MB）：可重新 `pnpm install`/`pnpm build` 生成，
   但重建耗时且上游固定版本构建参数需确认，**建议保留**；若要回收空间需负责人同意。
2. 根目录 8 个审阅 ZIP（合计约 20 MB）：属历史验收证据，当前策略为“保留本地、不入库”。
   若负责人认为其中部分已被正式验收文档完整吸收，可另行决定归档到仓库外。
3. `docs.zip`（2026-11-30 文档快照）：与当前 `docs/` 差异较大，属历史证据，建议归档至仓库外长期保存后再删除本地副本。

## 7. 对正常运行的影响

**无。** 本次只删除工具缓存；未修改任何源码、配置、锁文件、迁移、测试、验收证据或上游目录。
清理后 `node --version`、`workbench` 命令层与既有测试的启动路径均未改变（详见
`docs/maintenance/ENGINEERING_SYNC_20261211.md` 的验证记录）。
