# CoFrame Phase 03.1 最终工程验收报告

日期：2026-12-06（Asia/Shanghai）

## 最终状态

```text
PHASE_03_1_ENGINEERING_STATUS=PASS
PHASE_03_1_STATUS=PASS_WITH_APPROVED_SCOPE
HUMAN_GROUND_TRUTH=DEFERRED_NOT_CLOSED
FORMAL_BLIND_EVALUATION=DEFERRED_NOT_CLOSED
PHASE_03_2_READINESS=READY_FOR_OWNER_APPROVAL
PHASE_03_2_AUTHORIZATION=NOT_GRANTED
```

这是负责人授权的限定工程验收。独立人工 Ground Truth、完整盲测、自然视频 Precision/Recall/F1、真实低端设备和长期稳定性未被标记为通过。

## 实际公开素材抽样

使用 17 个独立来源组、38059 个显示帧，总时长 23.49 分钟。素材来自已授权的 Phase 03.1.1.5 补充验证集与 GT-02 已下载候选，复用既有隔离文件，没有新增网络下载。

共得到 432 个硬切、2 个渐变和 191 个不确定主决策。这些是算法输出计数，不是自然视频准确率。

| 素材 | 来源组 | 时长 | 帧数 | 硬切 | 渐变 | 不确定 | 编辑预测/分钟 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `pub-commons-bangkok-night-market` | `public:pub-commons-bangkok-night-market` | 134.800s | 3370 | 52 | 0 | 15 | 23.15 |
| `pub-commons-beach-volleyball` | `public:pub-commons-beach-volleyball` | 72.134s | 1082 | 0 | 0 | 0 | 0.00 |
| `pub-commons-fish-market` | `public:pub-commons-fish-market` | 57.066s | 1712 | 16 | 0 | 13 | 16.82 |
| `pub-commons-golf-swing` | `public:pub-commons-golf-swing` | 13.813s | 414 | 0 | 0 | 0 | 0.00 |
| `pub-commons-hoian-market` | `public:pub-commons-hoian-market` | 314.833s | 9445 | 20 | 0 | 34 | 3.81 |
| `pub-commons-maasai-market` | `public:pub-commons-maasai-market` | 31.998s | 959 | 0 | 0 | 3 | 0.00 |
| `pub-commons-taipei-night-market` | `public:pub-commons-taipei-night-market` | 185.400s | 4635 | 124 | 1 | 82 | 40.45 |
| `pub-commons-tirana-traffic` | `public:pub-commons-tirana-traffic` | 12.840s | 321 | 0 | 0 | 0 | 0.00 |
| `pub-usarmy-apsan-campus` | `public:pub-usarmy-apsan-campus` | 60.026s | 1799 | 15 | 0 | 2 | 14.99 |
| `pub-usnavy-umgc-commencement` | `public:pub-usnavy-umgc-commencement` | 60.026s | 1799 | 16 | 0 | 5 | 15.99 |
| `fireworks-original` | `cand-atsme-fireworks-2014` | 33.666s | 1010 | 3 | 1 | 13 | 7.13 |
| `iisc` | `cand-lshyamal-iisc-drive-2024` | 85.566s | 2567 | 0 | 0 | 0 | 0.00 |
| `chapel-official-derivative` | `cand-tbryantku-msstate-chapel-2015` | 38.238s | 1146 | 11 | 0 | 0 | 17.26 |
| `worsleys-official-derivative` | `cand-schwede-worsleys-2014` | 22.360s | 559 | 0 | 0 | 0 | 0.00 |
| `italy-official-derivative` | `cand-dreamduo-italy-2020` | 270.400s | 6760 | 175 | 0 | 24 | 38.83 |
| `boat-trip` | `cand-erikaguetti-istanbul-boat` | 7.100s | 213 | 0 | 0 | 0 | 0.00 |
| `india-waterfall` | `cand-gvignesh493-india-waterfall-2020` | 8.933s | 268 | 0 | 0 | 0 | 0.00 |

## 工程门禁

| 门禁 | 结果 | 证据 |
| --- | --- | --- |
| 全部显示帧处理 | `PASS`，38059 帧 | `engineering-results.json` |
| PTS、帧号、流索引、时基身份 | `PASS` | 每个决策与冻结帧索引逐项相等 |
| 镜头区间完整分区 | `PASS` | 首帧为 0、末帧覆盖 EOF、无重叠/倒序 |
| CoShot 当前源码与配置绑定 | `PASS` | `phase031-final-engineering.json` |
| 无切点视频保持单镜头 | `PASS_WITH_SAMPLES` | 8 个零编辑决策素材，其中 4 个仅产生运动/遮挡非编辑证据 |
| 子进程释放 | `PASS` | 运行后无 FFmpeg/FFprobe 残留 |
| CFR/VFR 时间契约 | `PASS` | 本抽样均为量化 CFR；VFR 由既有精确 PTS 控制测试覆盖 |
| 损坏/不支持输入拒绝 | `PASS` | `test_shot_baseline_input.py` 目标回归 |
| 自然视频 P/R/F1 | `NOT_APPLICABLE` | 无完整独立人工标签 |

## 目视检查

接触表和时间线位于 `.tools/phase-03-1-final-engineering/visual-review/`。所有画面判断均标记为 `AI_ASSISTED_ENGINEERING_CHECK_NOT_GROUND_TRUTH`。

- Taipei、Bangkok、Fish Market、Italy、US Army 和 US Navy 的高预测密度已目视确认对应不同场景、机位或剪辑镜头，不是普遍性过分割。
- Beach Volleyball、Golf Swing、Tirana Traffic 和 India Waterfall 无主编辑决策；IISc、Worsleys、Boat Trip 仅出现运动类非编辑证据。
- 运动、普通闪光和遮挡样本未出现大面积硬切误报。
- fireworks-original 的 19.9–20.4 秒强曝光脉冲仍产生 3 个可疑硬切候选，已登记为 `ALG-FIREWORKS-FLASH-01`，Phase 13 验证修复。

## 评分器最后核查

- `EVAL-FROZEN-BINDING-01`：发现并修复；CoShot 运行必须匹配最终算法源码、base config 和 fusion config 哈希。
- `EVAL-NATIVE-IDENTITY-01`：发现并修复；原生预测帧必须与冻结索引中的 frame index、PTS、stream index、time base、首 PTS、source/relative time 全部一致。
- `EVAL-ZERO-BOUNDARY-MACRO-01`：未发现实现错误；补充 no-boundary FP、`NOT_APPLICABLE` 与 macro 排除未定义组反向测试。

## 测试与静态检查

| 检查 | 最终结果 |
| --- | --- |
| CoShot、输入安全、评分器定向身份汇总 | 146 通过、1 跳过、0 失败 |
| 评分器最终定向 | 33 通过 |
| 静态分析 | Ruff check、Ruff format、Mypy（禁用 `import-untyped`）通过 |
| `git diff --check` | 通过，仅既有 CRLF 提示 |

首次受限沙箱运行保留了 31 个硬链接夹具权限失败及 2 个额外旧帧索引测试失败；普通 Windows 重跑后，一个合成回归发生一次临时文件替换权限失败，单例重跑通过。所有历史失败日志均保留，没有被删除或改写。

## 安全与数据边界

- 只处理既有隔离公开素材；未下载新文件，未读取 `blind_test`，未调用外部视觉 API。
- 使用锁定的 FFmpeg/FFprobe，固定参数数组，文件协议/格式白名单、单线程、超时和输出上限。
- 原始媒体只读并在解码前后校验 SHA-256；公共归档不包含原始视频、接触表或私人路径。
- FFmpeg 完整静态依赖漏洞核查仍为 `OPEN/BLOCKED`，因此不得开放不可信用户媒体服务。
- 正式项目成员权限与授权撤回仍在 Phase 08。

## 延期登记

统一登记表 `docs/acceptance/phase-03-1-2-4-deferred-issues.json` 已更新，当前 41 项；延期项使用 `DEFERRED_NOT_CLOSED`，未改成 CLOSED 或 PASS。Phase 12 和 Phase 13 开始前必须重新读取并逐项验收。

## Phase 03.2 启动条件

`READY_FOR_OWNER_APPROVAL` 只表示限定工程前置条件已就绪。负责人批准前不得启动 Phase 03.2。批准后仍须将 CoShot 区间视为 `PROVISIONAL_SHOT_OUTPUT`，过滤 UNKNOWN/短边界，保持源 PTS 可追溯，并不得宣称生产级镜头准确率。

## Git 与归档

Git HEAD 保持 `4d28cb4ff2765bd31e2f1fbe842c2aecdcf7a6ef`。本收尾没有 commit、push、reset、clean 或 stash。新 R7-R2 归档保留 R5/R6，公共包不含原始媒体，本地复核包只额外包含许可公开素材的衍生接触表。R7 与 R7-R1 作为交付前审计修订保留，不作为最终包。
