# CoFrame Phase 03.2 CoKey 最终工程验收报告

日期：2026-12-06（Asia/Shanghai）

## 状态与授权

负责人已审查 Phase 03.1 R7-R2 并正式批准：

```text
PHASE_03_1_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_03_2_AUTHORIZATION=APPROVED
```

本轮完成 CoKey `coframe.cokey/v0.1` 的自主实现、冻结配置、四类基线、消融、真实公开素材实验、独立关键帧身份验证及本地可视化。

```text
PHASE_03_2_STATUS=OWNER_REVIEW_REQUIRED
PHASE_03_3_AUTHORIZATION=NOT_GRANTED
COKEY_ENGINEERING_GATES=PASS_WITH_RECORDED_LIMITATIONS
HUMAN_KEYFRAME_CONTENT_EVALUATION=DEFERRED_NOT_CLOSED
```

本报告不使用自然视频 Precision/Recall/F1 描述关键帧质量。独立人工内容单元覆盖、冗余判断和主观技术质量仍属 Phase 13。

## 实现范围

CoKey 位于 `algorithms/src/cokey/`，包括：

- `contracts.py`：版本化输入、关键帧、覆盖、冗余、质量、预算和结果契约；
- `features.py`：32×32 灰度、HSV 直方图、边缘网格、pHash 和临时质量代理；
- `selector.py`：有界候选、自适应预算、全局分配、确定性覆盖优化及基线；
- 精确 `FrameIdentity` 身份、左闭右开区间和上游 `PROVISIONAL_SHOT_OUTPUT` 透传。

冻结配置为 `evaluation/configs/cokey/frozen.json`：

- 源码 SHA-256：`88896a9b0c2ce03fdbbd3f85841d33fbf41333a2ad8d8413a1cf921c13a4436f`；
- 配置 SHA-256：`3bc24c69c41d9f75eb021a19ebe0369b93c9107e41e7f5e51cc475ec7a1c4ea4`；
- 每镜头最多 120 候选、1–5 关键帧；
- 普通 shot 两端各 100 ms 保护窗；
- 内容、质量、时间、冗余权重为 `0.50/0.20/0.18/0.12`；
- 最终自然实验后未重新调参。

数学目标、复杂度、失败条件和基线定义见 [CoKey 算法设计](../algorithms/phase-03/cokey-algorithm-design.md)。

## 真实公开素材实验

复用 Phase 03.1 的 17 个合法公开独立来源组，没有下载新视频，没有访问 `blind_test`：

- 38,059 个显示帧全部流式处理；
- 4,965 个有界候选；
- 453 个 CoShot 区间：451 个普通 shot、2 个 transition；
- 10 个短于 100 ms 的区间全部保留显式标记；
- 102 个区间邻近上游不确定证据；
- 单镜头候选峰值 120；
- 特征缓存估算总量 6,514,080 bytes，单素材最大 1,629,504 bytes；
- 当前进程工作集约 65.4 MB 增至 82.1 MB；解码与特征提取合计 143.99 秒；
- 无 FFmpeg/FFprobe 残留。

覆盖优先预算为每个区间至少 1 帧，并为每个素材增加最多 24 帧复杂度预算；总硬预算 543 帧。

| 指标 | CoKey |
| --- | ---: |
| 输出关键帧 | 537 |
| 硬预算满足 | PASS |
| 普通 shot 覆盖 | 448 / 451，99.33% |
| 时间覆盖均值 | 0.7166 |
| 内容覆盖均值 | 0.6442 |
| 平均视觉冗余 | 0.3913 |
| 临时质量均值 | 0.9391 |
| transition 关键帧 | 2 |
| 纯选择耗时 | 1.205 秒 |
| 解码与特征提取耗时 | 143.99 秒 |

3 个未覆盖区间均位于素材开头的近黑画面，全部具名返回 `NO_VALID_CANDIDATE`，没有生成虚假关键帧：

- `pub-usarmy-apsan-campus` frames `[0,15)`；
- `pub-usarmy-umgc-commencement` frames `[0,15)`；
- `italy-official-derivative` frames `[0,14)`。

同一固定样本的 24 帧/素材受限预算实验输出 167 帧，硬预算满足，但仅覆盖 166/451 个普通 shot；286 个未覆盖区间均显式记录，验证了预算不足路径。

## 基线与消融

所有方法复用同一视频、同一 4,965 候选和同一镜头分配。中点基线实际为每镜头 1 帧；其余等预算基线使用 CoKey 的镜头预算。

| 方法 | 关键帧 | 普通 shot 覆盖 | 内容覆盖 | 时间覆盖 | 冗余 | 临时质量 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| CoKey 自适应 | 537 | 99.33% | 0.6442 | 0.7166 | 0.3913 | 0.9391 |
| 均匀采样 | 537 | 99.33% | 0.5861 | 0.5563 | 0.3498 | 0.9052 |
| 聚类最近真实帧 | 537 | 99.33% | 0.6407 | 0.8444 | 0.4061 | 0.9451 |
| 质量 Top-K | 537 | 99.33% | 0.6003 | 0.6898 | 0.5684 | 0.9556 |
| 中点 | 450 | 99.33% | 0.5790 | 0.9854 | 不适用 | 0.9473 |

CoKey 相对均匀采样提高内容覆盖 `5.81` 个百分点，临时质量提高 `3.40` 个百分点；其内容覆盖与聚类基线基本持平，且未达到“相对最强基线提高约 5 个百分点”的候选目标。该差异没有通过查看自然结果后调参掩盖。

消融结果：

- 移除质量项：内容覆盖 `0.6444`，质量降至 `0.9348`；质量分支主要影响质量而非覆盖。
- 移除多样性/冗余项：冗余从 `0.3913` 升至 `0.4012`，内容覆盖仅增加 `0.0012`。
- 固定 1 帧：内容覆盖降至 `0.5822`。
- 固定 2 帧：内容覆盖 `0.6440`，与自适应接近，但输出帧数增至 540 且冗余升至 `0.4320`。

受控合成内容组实验使用 6 个已知内容组、60 个候选和 4 帧预算：

- CoKey、均匀和聚类均覆盖 4/6 个已知组；
- 质量 Top-K 仅覆盖 2/6，冗余为 `0.7483`；
- CoKey 临时质量 `0.8000`，高于均匀/聚类的 `0.6000`；
- 中点仅覆盖 1/6。

合成组标签只用于工程回归，不是独立人工 Ground Truth。

## 时间与数据完整性

独立验证脚本重读全部 17 个原始帧索引和 537 个 CoKey 关键帧：

- 537/537 帧身份精确匹配 `frame_index`、PTS、流、时基、首 PTS、source/relative time 和 duration；
- 537/537 位于对应 `[start,end)` 区间；
- 每个镜头 rank 连续且 `rank <= shot_budget <= 5`；
- 每个素材满足全局硬预算；
- 9 类方法共 153 个关键帧输出文件可解析；
- 所有结果保持 `PROVISIONAL_SHOT_OUTPUT`。

验证结果：[verification.json](../../.tools/phase-03-2-cokey/run-r3/verification.json)。

## 测试与检查

| 检查 | 实际结果 |
| --- | --- |
| CoKey 单元与真实解码取消集成 | 21/21 通过，0 失败，0 跳过 |
| Ruff check / format | 通过 |
| Mypy 10 个生产/驱动文件 | 通过，禁用第三方 `import-untyped` 告警 |
| Python AST 解析 | 12/12 通过 |
| 冻结源码与配置绑定 | 通过 |
| `git diff --check` | 通过，仅既有 CRLF 提示 |

测试覆盖单帧、极短镜头、重复帧、相同特征、同分、缺质量、全部低质量、预算零/不足/超量、非法区间、CFR/VFR、非零首 PTS、EOF、摘要和 PTS 错误、transition/不确定边界、确定性、长镜头候选上限，以及真实解码取消后的 FFmpeg 释放。

原始 JUnit：[cokey-final.junit.xml](../../.tools/phase-03-2-cokey/cokey-final.junit.xml)。

## 可视化检查

每素材 CoKey 接触表、三组等候选基线对照和全部关键帧坐标位于：

- `.tools/phase-03-2-cokey/run-r3/visual-review/`
- `.tools/phase-03-2-cokey/run-r3/assets/*/keyframes-*.jsonl`

CoKey 在沙滩排球长镜头选取时间分布帧，在 Fish Market 多镜头中覆盖摊位、鱼种和人物动作，在 Chapel/Italy 多镜头中覆盖校园与旅行场景。对比图显示均匀基线倾向固定间隔，质量 Top-K 更容易集中在少数高亮区域。

消防烟花素材仍包含高曝光帧，Hoian 等素材存在运动模糊帧；临时质量代理不能完整判断运动模糊、复杂曝光或语义代表性。所有目视判断标记为 `AI_ASSISTED_ENGINEERING_CHECK_NOT_GROUND_TRUTH`。

## 安全与边界

- 固定锁定 FFmpeg/FFprobe，参数数组、文件协议/格式白名单、单线程、超时和输出上限；
- 原始媒体只读，不向外部模型发送视频或关键帧；
- 不开放公网或不可信上传服务；
- FFmpeg 完整静态依赖漏洞审计继续为 `OPEN/BLOCKED`；
- 未开始 Phase 03.3、Worker 集成、MySQL 特征表或 Android 页面。

## 当前限制与延期

- 独立人工内容单元覆盖、冗余和主观技术质量：Phase 13，`DEFERRED_NOT_CLOSED`；
- CoKey 相对聚类基线的内容覆盖目标：Phase 13，`DEFERRED_NOT_CLOSED`；
- 正式 QualityWindow/InvalidInterval：Phase 03.3；
- 真实低端设备与长时稳定性：Phase 12；
- CoKey TaskService/Worker 集成：Phase 03.6；
- 项目成员权限和授权撤回：Phase 08。

## Phase 03.3 门禁

Phase 03.3 可以申请消费当前 Keyframe 契约，但负责人批准前不得启动。入场时必须：

1. 将当前 `PROVISIONAL` 质量视为可替换代理；
2. 继续保留上游不确定性和未覆盖原因；
3. 所有质量窗口、无效区间与关键帧继续引用真实源 PTS；
4. 发布正式质量结果时必须生成新的 Keyframe/feature 版本，不覆盖本阶段版本；
5. 不把 CoKey 的自身覆盖目标当作用户语义真值。

## Git 保护

本阶段没有执行 commit、push、reset、clean 或 stash。Git HEAD 为
`4d28cb4ff2765bd31e2f1fbe842c2aecdcf7a6ef`。
