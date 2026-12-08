# CoFrame Phase 03.1.0 验收报告

日期：2026-12-03（Asia/Shanghai）

## 1. 执行摘要

负责人授权：

```text
PHASE_03_0=PASS
PHASE_03_1_OWNER_AUTHORIZATION=APPROVED
PHASE_03_1_IMPLEMENTATION=STARTED
CURRENT_SUBPHASE=03.1.0
```

本阶段建立了逐文件许可审查、合法公开与授权真实素材清单、媒体完整性与 PTS 审计、25 段可控合成视频、人工标注规范与模板、双人差异/仲裁工具、回环标注辅助页、来源组划分和冻结评价协议。

正式检测算法、固定阈值检测器、PySceneDetect 基线、运动补偿、闪光抑制和渐变识别均未实现。Phase 03.1.1 未启动。

## 2. 仓库检查

| 项 | 结果 |
| --- | --- |
| 分支 | `main` |
| 起始 HEAD | `4d28cb4ff2765bd31e2f1fbe842c2aecdcf7a6ef` |
| 起始工作区 | 干净 |
| Phase 02 历史归档 | `165377f0057326a1d9c5b004b6cbb41657303d98` 可追溯 |
| Phase 03.0 历史归档 | 起始 HEAD 与授权值一致 |
| 数据库迁移 | 未新增或修改 |
| Phase 02 媒体核心代码 | 未修改 |
| Git 提交/推送 | 未执行，只保留待审工作区 |

最终文件差异、敏感扫描和退出码在第 11、12 节及本机自动检查记录中更新。

## 3. 公开素材获取结果

配置审查 32 个公开候选，许可状态均为 `ACCEPTED`；首批实际新增 17 段，总公开正式资产 23 段。

实际新增：

- Wikimedia Commons：Tehran 城市步行与 University of Alabama campus tour；
- Blender Foundation：Tears of Steel 720p；
- NASA Image and Video Library：14 个逐文件 NASA 自有视频。

已有 6 个 Phase 02.4 公开原件按 SHA-256 复用，没有重复下载。15 个 Wikimedia 候选因站点返回 HTTP 429 和 600 秒 `Retry-After` 未进入正式集。逐文件作者、许可、来源、SHA-256 与下载状态见 [许可报告](phase-03-1-0-license-report.md)。

## 4. 授权审查结果

| 状态 | 数量 | 范围 |
| --- | ---: | --- |
| `ACCEPTED` | 52 | 正式清单中的 27 个真实/公开视觉资产 + 25 个合成件 |
| `PENDING_REVIEW` | 4 | AutoShot/SHOT、ClipShots、Waseda graduation、VTA night rail |
| `REJECTED` | 1 | BBC Planet Earth 媒体原件 |

另有 3 个团队文件具有内部授权但原件身份为 `UNKNOWN`，在内容读取前排除，不计入 `ACCEPTED`。许可通过不等于人物隐私或第三方权利已解决。

## 5. 自采素材复用

Phase 02 记录 7 个唯一 SHA-256、3 个匿名设备。正式纳入 4 个 `OWNER_CONFIRMED_ORIGINAL`，覆盖 `PHONE_A` 与 `PHONE_B`，每个设备内的文件作为同一来源组。

`phone-c-01`、`phone-c-02`、`extra-long` 因原件身份未确认，保持 `UNVERIFIED_ORIGINAL`，未读取内容、未计算新哈希、未进入统计和划分。原始对象保持只读，没有复制或覆盖。

## 6. 媒体技术检查

锁定 FFmpeg/FFprobe 9.1 的实际结果：

| 指标 | 结果 |
| --- | ---: |
| 真实/公开正式资产 | 27 |
| 完整解码通过 | 27 |
| 音轨完整解码失败 | 0 |
| 视频编码分布 | H.264 21、VP9 2、AV1 2、VP8 2 |
| 音频编码分布 | AAC 19、Opus 5、MP3 1 |
| CFR / VFR / UNKNOWN | 22 / 5 / 0 |
| 有音轨资产 | 25 |
| 竖屏显示资产 | 3 |
| 非零旋转资产 | 2 |
| 解码帧总数 | 123,076 |
| 媒体总时长 | 4,261.898 秒 |
| 最长素材 | 734.167 秒 |
| 完全重复 SHA-256 组 | 0 |
| 感知相似复核候选 | 1，仅 `REVIEW_ONLY`，未自动合并 |

审计前后所有正式文件 SHA-256 不变。输出位于本机 `metadata/probe_results.jsonl`、`hashes.jsonl`、`duplicate_report.json` 和 `media_validation_report.md`。

## 7. 合成测试集

生成器版本 `coframe-synthetic-shot-generator/v1`，共 25 段、19,390,968 字节。全部使用 H.264 MP4、30 fps、`1/15360` 视频时基，并在实际输出帧 PTS 上验证：

- 硬切 12；
- FADE_IN 2；
- FADE_OUT 2；
- DISSOLVE 5；
- WIPE 2；
- OTHER_GRADUAL 1；
- 闪光负样本事件 2；
- 曝光变化事件 2；
- 运动/抖动负样本事件 4；
- 遮挡负样本事件 1；
- 连续镜头事件 1。

每段记录随机种子、输入、FFmpeg 参数数组、输出 SHA-256 和精确时间。3 个开发期无效生成尝试保留在本机 `synthetic/_invalid_attempts/`，未进入正式清单，也没有删除来掩盖失败。

## 8. 人工标注准备

- 标注协议：`shot-annotation/v1`；
- 真实工作包：27 个资产；
- 双人槽位：`ANNOTATOR_A`、`ANNOTATOR_B`；
- 接触表：27 张；
- 开发/盲测真实模板分目录；
- 合成精确参考标签按开发/盲测分目录；
- 差异工具硬切默认容差 100 ms，渐变 IoU 0.5；
- 仲裁模板、schema 和完成度统计已生成；
- 回环辅助页支持播放、粗略定位、基于真实显示帧 PTS 的前后步进、单点/区间记录和 JSONL 导出。
- 52 个正式资产的逐帧索引已生成；`currentTime` 不再用于确定帧身份或最终 PTS。

真实人工标注完成度为 0/27。模板是工作项，不是 Ground Truth；不能用算法预测或自动检测结果填充。

VFR 精确帧修复与验证见 [R1 修复报告](phase-03-1-0-r1-vfr-frame-accuracy-report.md)。

## 9. 数据集划分

固定种子 `20261203`，按来源组和派生关系划分：

| 划分 | 资产数 | 比例 |
| --- | ---: | ---: |
| train | 30 | 57.7% |
| validation | 11 | 21.2% |
| blind_test | 11 | 21.2% |

52 个资产、47 个保守来源组、52 个 SHA-256 身份通过泄漏检查。没有来源组、完全相同文件或已知派生父子跨集合。真实盲测标签和合成盲测参考位于独立 `blind_labels/`。

## 10. 评测体系

冻结版本：`shot-eval-v1.0.0`。

- 硬切主容差 100 ms，敏感性 50/250 ms；
- 渐变主 IoU 0.5，敏感性 0.25/0.75；
- 硬切和渐变分别匹配、分别报告；
- 负样本报告每有效分钟假阳性及分类误报；
- 性能报告 Processing Time、FPS、Real-time Factor、CPU、峰值内存和长视频资源；
- bootstrap 1000 次，按来源组完整重抽样；
- 盲测集禁止反复调参。

完整规则见 [评测协议](../algorithms/phase-03/shot-evaluation-protocol.md)。

## 11. 自动化测试

最终自动复检通过本机 `scripts/check_phase0310.ps1` 执行并保存每条命令、退出码、stdout/stderr 和 16 项数据检查。最终汇总写入本机 `reports/automated_checks.json` 与 `automated_checks.md`。

数据集定义验证覆盖：

1. 数据清单 Schema；
2. 许可字段完整性；
3. SHA-256；
4. 重复文件；
5. FFprobe 元数据；
6. 完整解码；
7. PTS 与有理时基；
8. 显示帧索引完整性；
9. 标注 Schema；
10. v1.1 标注帧身份；
11. 划分成员；
12. 同源泄漏；
13. 合成已知边界；
14. 数据集统计；
15. Git 敏感信息；
16. 文档链接。

最终实跑结果：

| 命令/检查 | 退出码 | 结果 |
| --- | ---: | --- |
| Ruff format check | 0 | 21 个目标 Python 文件已格式化 |
| Ruff check | 0 | 全部通过 |
| Mypy strict（新版数据包） | 0 | 18 个源文件无问题 |
| Phase 03.1.0 + R1 单元测试 | 0 | 29 passed，0 failed |
| 数据集验证 | 0 | 16/16 checks passed |
| 文档与需求追踪 | 0 | 92 个 Markdown、118 个需求 ID、0 warning、0 failure |
| 完整 Python 回归 | 0 | 125 passed、27 skipped、1 warning、0 failed |
| 回环标注页冒烟 | 0 | 27 个资产 API、视频 128 字节 Range、真实 PTS、PNG 和 JSONL 校验 9/9 通过 |
| `git diff --check` | 0 | 无空白错误 |

统一脚本共 12/12 条命令退出 0，16/16 项数据验证通过。

27 个跳过项全部是既有 MySQL 集成测试，因本次未设置 `COFRAME_RUN_MYSQL_TESTS=1` 而跳过。本阶段没有数据库迁移或数据库代码变化；Phase 02 的 MySQL 验收仍以历史独立归档证据为准，不把跳过项写成通过。

过程中记录的真实失败尝试：

- 首次在受限沙箱内运行完整 pytest，10 分钟无结果后安全中止；
- 沙箱外首次完整复跑为 110 passed、27 skipped、1 setup error，原因是系统用户 Temp 目录权限被拒绝；
- 改用工作区内 `--basetemp` 后最终为 111 passed、27 skipped、0 failed；
- 合成生成开发期有 3 个 FFmpeg 参数/时轴失败，修正后 25/25 通过，失败产物保留而非删除。

## 12. 文件变更

新增工程包括：

- `evaluation/src/coframe_evaluation/shot_dataset/`：数据准备、下载、审计、真实显示帧索引、精确帧预览、标注、划分、验证和回环标注工具；
- `evaluation/configs/`：32 个公开候选、首批获取选择、冻结评价配置；
- `evaluation/templates/`：标注与仲裁示例；
- `evaluation/README.md`：数据工具边界和入口；
- `scripts/shot_dataset.ps1`、`scripts/check_phase0310.ps1`、`scripts/run_phase0310_checks.py`；
- `tests/test_shot_dataset.py`、`tests/test_frame_index.py`；
- 本报告及许可报告、数据规格、标注规范、评测协议；
- R1 VFR 真实 PTS 逐帧定位修复报告；
- 路线图、需求追踪、README 与长期指令的阶段状态。

工作区共修改 8 个既有文件并新增 34 个文件：`AGENTS.md`、`README.md`、`evaluation/README.md`、研发路线、需求追踪、Phase 03 总体设计、Phase 03 子阶段路线和 `pyproject.toml` 为修改项；其余为本报告所列文档、3 份配置、17 个数据工具模块、2 个模板、3 个脚本和 2 个测试文件。完整 `git status --short`、`git diff --stat`、`git diff --name-only` 和 `git diff --check` 保存在本机自动检查记录中。

完整工作区文件清单：

```text
修改：
AGENTS.md
README.md
docs/11-development-roadmap.md
docs/14-requirements-traceability.md
docs/algorithms/phase-03/implementation-roadmap.md
docs/algorithms/phase-03/overview.md
evaluation/README.md
pyproject.toml

新增：
docs/acceptance/phase-03-1-0-license-policy.md
docs/acceptance/phase-03-1-0-license-report.md
docs/acceptance/phase-03-1-0-report.md
docs/acceptance/phase-03-1-0-r1-vfr-frame-accuracy-report.md
docs/algorithms/phase-03/shot-annotation-guidelines.md
docs/algorithms/phase-03/shot-dataset-specification.md
docs/algorithms/phase-03/shot-evaluation-protocol.md
evaluation/configs/evaluation_config.yaml
evaluation/configs/initial_acquisition_selection.json
evaluation/configs/shot_public_media_candidates.json
evaluation/src/coframe_evaluation/shot_dataset/__init__.py
evaluation/src/coframe_evaluation/shot_dataset/annotations.py
evaluation/src/coframe_evaluation/shot_dataset/cli.py
evaluation/src/coframe_evaluation/shot_dataset/discovery.py
evaluation/src/coframe_evaluation/shot_dataset/download.py
evaluation/src/coframe_evaluation/shot_dataset/frames.py
evaluation/src/coframe_evaluation/shot_dataset/jsonio.py
evaluation/src/coframe_evaluation/shot_dataset/media.py
evaluation/src/coframe_evaluation/shot_dataset/models.py
evaluation/src/coframe_evaluation/shot_dataset/paths.py
evaluation/src/coframe_evaluation/shot_dataset/registries.py
evaluation/src/coframe_evaluation/shot_dataset/reporting.py
evaluation/src/coframe_evaluation/shot_dataset/split.py
evaluation/src/coframe_evaluation/shot_dataset/synthetic.py
evaluation/src/coframe_evaluation/shot_dataset/toolchain.py
evaluation/src/coframe_evaluation/shot_dataset/validation.py
evaluation/src/coframe_evaluation/shot_dataset/viewer.py
evaluation/templates/shot_annotation.example.json
evaluation/templates/shot_arbitration.example.json
scripts/check_phase0310.ps1
scripts/run_phase0310_checks.py
scripts/shot_dataset.ps1
tests/test_frame_index.py
tests/test_shot_dataset.py
```

## 13. 未完成事项

- 27 个真实/公开资产的真实硬切、渐变和困难负样本人工标注尚未完成；
- 当前真实硬切 0/100、真实渐变 0/30、真实困难负样本窗口 0/60；
- 15 个 Wikimedia 候选因限流尚未获取，不进入正式集；
- 3 个团队文件因原件身份未确认而排除；
- AutoShot/SHOT、ClipShots、BBC Planet Earth 等第三方数据集媒体未取得允许纳入的完整许可链；
- 合成件只证明工具和边界基础设施，不能证明真实算法效果；
- 正式镜头检测算法、基线和资源性能均未运行；
- 盲测标签尚不存在，真实盲测不可开始。

## 14. 最终状态

工程、许可登记、媒体审计、合成数据、标注工具、划分和评测冻结为可审查候选；真实人工标注量和数据规模目标未完成，因此本阶段总状态为：

```text
PHASE_03_1_0_STATUS=PARTIAL
DATASET_TARGET_STATUS=PARTIAL
ALGORITHM_IMPLEMENTATION=NOT_STARTED
```

只有负责人审查并通过后，才能把 Phase 03.1.0 标记 `PASS`。

## 15. 下一阶段门禁

Phase 03.1.1 未启动。负责人必须单独审查并授权，且应先决定真实人工标注、盲测范围、限流素材是否继续获取以及 `PARTIAL` 指标是否允许进入下一子阶段。
