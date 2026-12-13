# MVP-02.1-R2 独立审核证据包

- 任务：缓存身份绑定与重复语义分析修复
- 分支：`fix/mvp-02.1-provider-safety-r1`
- R2 起点：`3ac6b9e102a41b4044c0a178d46e950097eee6f7`
- R2 代码提交：`d7cb8878ff44d543a87e652829920896eec5193e`
- R1 基线：`66e29e4dd56964b26b09c3a81b1b91ce4c0e386c`
- 采集时间：2026-12-13（Asia/Shanghai）
- 最终阶段状态：`MVP_02_1_STATUS=IN_PROGRESS_NOT_PASS`；`REAL_MODEL_TEST=NOT_RUN`；`MVP_02_2=NOT_GRANTED`；`MAIN_MERGE=NOT_GRANTED`

## 结果摘要

| 项目 | 结果 |
| --- | --- |
| 原 382 项回归 | 全部保留 |
| 全量测试 | 393 / 393 PASS，0 FAIL，0 SKIP，exit 0 |
| 新增 A10–A15 / B10–B14 | 11 / 11 PASS |
| Provider 安全定向测试 | 48 / 48 PASS |
| 全量耗时 | 194064.3078 ms（wall 195647 ms） |
| 第一次全量运行 | 391 / 393；2 项为旧证据 ID 固定断言，修正断言后复跑 393 / 393 |
| 真实模型请求 | 0（NOT_RUN / BLOCKED） |
| 外部视频/音频/关键帧外发 | 0 |
| `git diff --check` | PASS（源码与文档；历史 `git-diff.patch` 证据单独说明） |
| `scripts/check_docs.ps1` | FAIL，exit 1；仅 3 条历史文档断链，无 R2 新增失败 |
| `main` 合并 / 强推 | 未执行 |
| 远程推送 | 未完成；未声称远程分支已创建，详见 `POST-COMMIT.md` |
| 本地提交 | 代码提交 `d7cb887`；证据提交见 `POST-COMMIT.md` |

## 权威证据

- `logs/full-suite-npm-test-20261213-195051.log`：最终全量回归（393 项，exit 0）
- `logs/full-suite-npm-test-20261213-194632.log`：第一次全量回归（391/393，保留失败证据）
- `logs/check-docs-after-r2-docs-20261213-1957.log`：最终文档检查（3 条历史断链）
- `logs/check-docs-baseline-66e29e4-20261213-195032.log`：基线临时工作树检查（18 条）
- `logs/check-docs-current-20261213-195032.log`：当前检查（3 条）
- `logs/git-diff-check-20261213-1956.log`：源码与文档 diff 检查
- `REPRODUCTION.md`：跨项目缓存、重复分析、A07 与文档基线的修复前后证据
- `source/`：修改后的完整相关源码
- `tests/`：新增安全测试、修正后的 A07 及受影响契约/服务测试
- `MVP-02.1-R2-status.json`：R2 机器可读状态快照
- `project-docs/`：更新后的项目状态与交接文档快照（以 `.md.txt` 保存，避免仓库文档链接检查器扫描证据副本）
- `git-diff.patch`：R2 代码提交的完整补丁
- `git-status.txt`：证据打包前工作树状态
- `git-proof.txt`：分支、HEAD、提交与远程信息
- `SHA256SUMS.txt`：证据文件校验和
- `CoFrame-MVP-02.1-R2-independent-review.zip`：独立审核包
- `ZIP-SHA256.txt`：审核包 SHA-256

## 口径说明

- 自动化工程通过不等于阶段 PASS，也不等于负责人人工验收。
- 未调用任何真实多模态模型，未设置真实 API Key；Provider 测试全部使用 Mock Fetch 或本地测试服务。
- 恶意缓存测试断言 `fetchCount === 0`；合法重分析测试断言实际请求发生，且传送的是当前项目的合法关键帧。
- 重复证据检测未被关闭；修复的是当前模型证据 ID 的生成方式和旧结果清理边界。
- 历史 OPEN 风险未关闭，历史报告原始结论未修改。
- 1080p `HEBTU-Campus-V1` 仍为 `DATASET_BLOCKED`，720p 仅用于本地功能验收。
- `logs/` 被 `.gitignore` 忽略；日志随本 ZIP 交付，不依赖 Git 跟踪。
