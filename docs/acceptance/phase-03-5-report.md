# CoFrame Phase 03.5 CoSense 工程验收报告

2026-12-07，Asia/Shanghai

```text
PHASE_03_4_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_03_5_AUTHORIZATION=APPROVED
PHASE_03_5_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_03_6_AUTHORIZATION=APPROVED
PHASE_03_6_STATUS=OWNER_REVIEW_REQUIRED
```

负责人后续审查公共 R2 后给出条件授权。上列后半状态由
[Phase 03.6 状态](phase-03-6-status.json)接管；Phase 03.5 原实验边界和
下列未验证科研事项保持不变。

CoAudio v0.1.1 入场修复通过。CoSense v0.1 已实现传统视觉及融合匹配、
MobileNetV2 本机视觉语义与 Whisper 本机普通话转写，输出带版本、精确源帧、
质量引用、局部时间和可用性的纯数据结果。历史 CoAudio v0.1 和 R4 归档照原
SHA-256 校验。 [CoAudio 修复记录](phase-03-5-coaudio-entry-repair.md) · [算法设计](../algorithms/phase-03/cosense-algorithm-design.md)

## 视觉基线和真实素材

17 部授权公开视频流式处理 38,059 帧，使用 CoQuality 修复版复验签出的
540 个正式质量关联关键帧。536 帧有真实 ORB 描述子，231 个视觉结果因
上游风险、质量或空 ORB 标记为部分可用。保留了 453 个镜头或转场证据行，
其中 4 个无关键帧的区间仍带原因。先前 Phase 03.3 归档的 536 是该版历史
正式质量关联数，本轮来源为后续 v0.1.1 修复复验的 540 帧。

控制实验以 10 个真实来源的各一张关键帧为画廊。每源生成相同像素、降
分辨率、裁剪、旋转、曝光变化、模糊和极低纹理 7 个有来源关系的查询。
70 个查询、700 个比较，正例为已知变换的来源，其他资产为源关系负例。
拒绝歧义率以 `CONFLICTING_EVIDENCE` 占总比较数计，受控画廊为 0%，
另有人工构造几何冲突测试验证该分支。10 个极低纹理正例被 CoSense 拒绝。

| 方法 | Precision | Recall | Recall@1 | Recall@3 | mAP |
| --- | ---: | ---: | ---: | ---: | ---: |
| pHash | 100.0% | 57.1% | 75.7% | 84.3% | 82.1% |
| HSV | 100.0% | 70.0% | 95.7% | 98.6% | 97.3% |
| ORB | 100.0% | 85.7% | 87.1% | 90.0% | 89.9% |
| CoSense | 100.0% | 85.7% | 97.1% | 100.0% | 98.6% |

外部真实双视角使用 Middlebury 2014 Adirondack、Piano 两个标定场景。
同场景的两对均为 `POSSIBLE_SHARED_CONTENT`，有 148、153 个空间内点。
跨场景的两个负对均为证据不足。该证据覆盖真实静态视差，项目自然多人同
事件录像的准确率仍未验证。 [真实双视角发布资料](https://vision.middlebury.edu/stereo/data/scenes2014/)

## 本机视觉语义和中文 ASR

- MobileNetV2 在 17 个批次共 52 张精确关联的真实关键帧上，生成 52 个
  1000 维 L2 分类语义嵌入与 52 组前五类原始 logit，104 项可用。批次
  计入进程加载耗时 0.75–1.20 s，合计 15.05 s，采样峰值工作集 95.66 MiB。
  完整视觉工程用时 126.04 s。首轮中间张量不可导出，保留 104 项不可用
  的记录，改用公开模型的 1000 类输出并复验。
- Whisper tiny multilingual q5_1，通过包含模型加载器修复的 v1.9.5
  本机构建，6 段合法真实普通话均有转写，108 个参考字符。NFKC、大小写
  与去标点归一后 CER 38.89%，替换 40、删除 1、插入 1，缺失转写 0。
  36.68 s 音频推理 5.44 s，实时率 0.148，含对照的采样峰值工作集
  141.01 MiB。纯静音误转写 0/1；加入高斯噪声、合成背景音及跨处理窗口
  三项均产生实际片段结果。有真实片段时间戳，无独立边界参考，时间戳
  准确率为 `NOT_EVALUATED`。初轮标准输入未开启输出模式，保留结果。
  编码环境为 Windows AMD64、32 逻辑处理器、Python 3.12.16、两线程推理。
  CER 字符差异计入简繁差异，六条训练分片只用于工程验证。
  [许可与模型审查](phase-03-5-model-review.md)

## 可复现检查

| 检查 | 实际结果 |
| --- | --- |
| CoAudio 修复回归与独立指纹核查 | 定向 71 通过。重新冻结并运行 17 个源、17 个受控文件；原受控预期 14/15，变速对照正确拒绝输出可靠偏移。两个命令退出 0 |
| CoSense 和历史相关测试 | 97 通过，0 失败，0 跳过；退出 0。保留初轮取消错误回归 JUnit |
| 正式入场、正式视觉、静态双视角、真实中文、证据独立核查 | 执行退出 0。已按证据来源区分实验，并校验原始摘要和锁定权重 |
| Ruff 检查、格式、mypy | 限定修改范围执行，结果记录见工程证据 |
| 全仓完整运行（Phase 03.6 补验） | 修复 `scenedetect==0.7.3` 依赖与 Windows 工作区 basetemp 后，624 项分组完成：623 通过、1 跳过、0 失败。历史失败与重跑记录保留 |
| 手动验收 | 工程侧复核状态、样本与输出关联、失败例和公开内容边界。负责人验收待办 |

本地复现命令使用已有授权素材和以下冻结输入。没有资源时适配器返回明确
的不可用状态；完整阶段复验需要原上游工程档与 [模型清单](phase-03-5-model-review.md)。

```powershell
.venv/Scripts/python.exe scripts/run_phase035_cosense.py .tools/phase-03-5-cosense/engineering-replay
.venv/Scripts/python.exe scripts/run_phase035_asr.py .tools/phase-03-5-cosense/asr-replay
.venv/Scripts/python.exe scripts/run_phase035_stereo.py .tools/phase-03-5-cosense/stereo .tools/phase-03-5-cosense/stereo-replay.json
.venv/Scripts/python.exe -m pytest -q tests/test_cosense.py tests/test_coaudio.py tests/test_coquality.py tests/test_coquality_integration.py tests/test_cokey.py tests/test_cokey_integration.py tests/test_phase0310_checks.py
.venv/Scripts/python.exe scripts/finalize_phase035_cosense.py --verify-only
```

## 交付和门禁

源码位于 `algorithms/src/{coaudio,cosense}` 与
`evaluation/src/coframe_evaluation/{coaudio,cosense}`。冻结配置位于
`evaluation/configs/coaudio/frozen-v011.json` 和 `evaluation/configs/cosense/frozen.json`。
工程入口、基线、原始 JUnit 和公共包内已脱敏副本按证据类型归档。
公共包内含 SHA-256 名录和状态，无原始媒体、语音文本、向量正文、模型权重
或本机路径。

待负责人决定范围的事项包括自然多人跨视角、自然中文准确率与中英混合、
可信时间戳真值和桌面以外资源。Worker、MySQL、缓存与撤回传播按下一阶段
门禁等待书面授权。FFmpeg 完整静态依赖及发行许可保持 `OPEN/BLOCKED`。
 [统一缺陷表](phase-03-1-2-4-deferred-issues.json) · [Phase 03.6 门禁](phase-03-6-next-stage-gate.md)
