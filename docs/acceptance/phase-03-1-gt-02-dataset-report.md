# CoFrame Phase 03.1-GT-02 数据集准备报告

日期为 2026-12-06（Asia/Shanghai）。按负责人补充授权执行候选下载与核验，完成非盲评分适配定向回归。A 已开始实际标注，真实独立人工真值等待提交、仲裁和回执。

## 候选与数据泄漏检查

原七组完成来源和许可复核，LMU、Tec 和 NPS 三组因权利范围未充分佐证而未下载。本轮共隔离下载并核验 9 个发布版本，含 5 个发布原件及 4 个官方转码。每份实际文件保存 SHA-256 和精确逐帧索引，许可记录绑定原版本或官方父版本。四个原版本和烟花竖裁版遇到 HTTP 429 或不完整传输，转码按其实际字节和时序登记。保存 12 个来源的发布元数据、11 份来源页修订及 5 份 Creative Commons 法律文本。Rotunda 来源页修订请求返回 429，保留发布元数据快照。

9 份候选逐一与 68 份明确获准的非盲参考素材比对，包含 train 30、validation 11、真实补充验证 10、合成控制 8 和公开历史调参素材 9。精确重复和候选间近重复均未命中。Moravia 与两份非盲参考出现 pHash 疑似命中，保留待核。Rotunda 为方形延时作品，列入备选。其余 7 组可提交数据管理员复核。负责人批准至少 12 个独立自然真实组，已冻结部分仍按原汇总为 5 组，正式新增为 **0**。管理员盲侧去重和批准冻结之后再确认是否达标。

9 份实际文件为 WebM，7 横、1 竖、1 方。9 份实际 PTS 均符合固定帧率经容器时间基量化的规律，原生拍摄竖屏和 VFR 仍缺证据。真实切点、渐变、连续无切点及困难负例的正式覆盖需由获授权人员逐项确认。合成控制集独立保留。[来源、许可与去重清单](phase-03-1-gt-02-sources-license-dedup.md) · [冻结与分项授权申请](phase-03-1-gt-02-blind-freeze-access-request.md)

## 非盲标注支持

通过 R1 原工作包验证 16 个素材的源文件身份、源 SHA-256、冻结索引和时间基，共核查 66,828 个显示帧。train 12 项、validation 4 项，历时按原工作包范围为 2,239.661229 秒。A 会话已启动，B 工作包通过核对并等待 A 的提交交接。

本机 A 页面与授权列表再次返回 HTTP 200，沿用此前核验通过的媒体 Range 请求、精确源帧 PTS 和 PNG 摘要。负责人确认 A 已开始，收件目录中 A、B、仲裁和负责人四个角色各 0 份文件，浏览器私人草稿进度未知。[执行指南](phase-03-1-gt-02-annotation-runbook.md) · [实际进度](phase-03-1-gt-02-annotation-progress.md) · [机器可读验证结果](phase-03-1-gt-02-dataset-validation.json)

## 仲裁与非盲评分准备

离线评分入口要求 R1 v2 完整封存、外部可信 manifest 摘要和独立负责人回执摘要。核对原工作包、素材及索引身份、源 PTS 和有理数时间基。硬切、渐变与 EOF 使用冻结的一对一匹配和阈值，VFR 困难负样本计实际观测窗口并集。Candidate 和 Final 分开，train 和 validation 分开，同时报告来源组、无切点误报和模型不确定率。CoShot 与 B1–B4 通过同一评分入口消费既有预测。

以合成封存和已授权非盲夹具执行 `tests/test_gt_scoring.py`、`tests/test_exact_matching.py`、`tests/test_phase03124_scoring.py` 和 `tests/test_phase031_gt01_r1.py`，pytest 退出 0，58 项通过，0 失败、0 跳过。覆盖缺封存、缺回执、摘要篡改、素材或标签身份错配、右开 EOF、VFR 分母、无切点误报、划分隔离及统一协议。Ruff 格式、静态检查和 Mypy 通过。正式人工指标为 `NOT_RUN`。[评分实现](../../evaluation/src/coframe_evaluation/shot_dataset/gt_scoring.py) · [校验入口](../../evaluation/src/coframe_evaluation/shot_dataset/gt_scoring_inputs.py) · [测试](../../tests/test_gt_scoring.py) · [JUnit](evidence/phase-03-1-gt-02/scoring-junit.xml) · [统一缺陷登记](phase-03-1-2-4-deferred-issues.json)

## Android 原始证据归档

归档 13 份原始证据，逐件核对源与副本 SHA-256。覆盖修复前后 debug 及修复后 release 依赖图、三份 SBOM、三份 OSV 原始 JSON、修复版 Maven POM、debug 构建与 lint 合并日志、两份单元测试 XML 和 lint SARIF。原结论由证据交叉验证：旧 debug 144 坐标中命中 Guava 公告，修复后 debug 144 与 release 139 坐标均无 OSV 匹配，原 debug 单元测试为 5/5。本轮复用已有扫描，未重新扫描。

原始日志含本机环境信息，原字节归档在工作区 `.tools` 下，由索引记录原件、归档路径和摘要。FFmpeg 完整静态依赖核查保持 `OPEN/BLOCKED`。使用受控已授权本地素材，服务限于本机回环。[原始证据归档索引](evidence/phase-03-1-gt-02/android-security-archive.json) · [R1 安全核查](phase-03-1-gt-01-r1-final-security.md)

## 本轮停止点

负责人继续安排 A 完整标注并私下交回正式导出，随后安排 B 独立标注、第三人裁决和独立核验。请另行指定并授权数据管理员完成冻盲去重并只回传判定。确认自然覆盖和准入后审批新冻结版本，盲测人工访问与一次正式盲测运行各自书面授权。

```text
PHASE_03_1_STATUS=PARTIAL
PHASE_03_2_AUTHORIZATION=NOT_GRANTED
BLIND_TEST_ACCESS=NOT_GRANTED
BLIND_MEDIA_FREEZE=NOT_GRANTED
BLIND_HUMAN_ANNOTATION_ACCESS=NOT_GRANTED
BLIND_INFERENCE_AUTHORIZATION=NOT_GRANTED
HUMAN_GROUND_TRUTH=NOT_RUN
```
