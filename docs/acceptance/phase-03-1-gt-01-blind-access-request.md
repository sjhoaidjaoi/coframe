# CoFrame Phase 03.1-GT-01 盲测访问与评测授权申请

日期：2026-12-06

当前状态：

```text
NONBLIND_ANNOTATION_TOOL=READY
HUMAN_GROUND_TRUTH=NOT_RUN
BLIND_TEST_ACCESS=NOT_GRANTED
PHASE_03_2_AUTHORIZATION=NOT_GRANTED
```

本申请只请求负责人批准后续步骤，不表示盲测已经执行。

## 一、需要批准的数据问题

原始冻结条件要求“12 个以上盲测源”，即至少 12 个盲测源，不是“多于 12 个”。

现有 blind_test：

- 11 个资产，10 个来源组；
- 其中自然真实视频 6 个资产，5 个来源组；
- 其余 5 个资产为合成视频，5 个来源组。

因此：

- 若协议允许合成盲测源计入：至少还需要 2 个新的独立来源组；
- 若原词按资产而非来源组计数：至少还需要 1 个新资产；
- 若盲测必须由自然真实视频组成：至少还需要 7 个新的独立自然来源组。

请负责人明确：

- [ ] 合成 blind 资产是否计入人工自然真值的最小来源数；
- [ ] 是否批准补充自然真实 blind 数据，使至少 12 个隔离来源组可用；
- [ ] 新补充数据的目标数量、许可和采集范围；
- [ ] 新数据集版本名及冻结日期。

本申请建议采用更严格的自然真实解释：至少 12 个自然真实来源组，现有 5 组之外新增 7 组。该建议不擅自替代冻结协议，最终由负责人书面决定。

## 二、请求批准的标注访问

- [ ] 批准 `ANNOTATOR_A` 和 `ANNOTATOR_B` 在互不可见的条件下对 blind 数据独立标注。
- [ ] 批准仅向两名标注员和指定仲裁人员显示 blind 媒体、帧导航和空白标注页。
- [ ] 禁止向标注员显示 CoShot、B1–B4、AI 参考或任何模型预测。
- [ ] 禁止把已用于调参、阈值搜索、失败分析或人工修正的素材移入 blind。
- [ ] 源作品、SHA-256、来源组和派生关系不得跨 split。

## 三、请求批准的冻结时序

1. 负责人批准 blind 数据来源和最低来源组数量。
2. 数据管理员冻结媒体 SHA-256、逐帧索引和来源组清单。
3. A/B 独立完成标注并提交 JSONL 及摘要回执。
4. 第三人只处理差异项并形成不可变仲裁记录。
5. 冻结标签、标注版本、比较和仲裁 SHA-256。
6. 冻结 CoShot 源码、配置、运行环境和指标脚本。
7. 在此之后，才允许运行一次正式 blind 推理和评分。
8. 如果方法在揭盲后修改，必须创建新的 blind 版本，不得在原盲测集上反复拟合。

## 四、请求批准的评测

- [ ] 批准用冻结 `coframe.coshot/v0.2.3` 或负责人指定的新版本执行一次 blind 运行。
- [ ] 按 `shot-eval-v1.0.0` 报告硬切 ±100 ms 主指标及 ±50/±250 ms 敏感性。
- [ ] 按 `shot-eval-v1.0.0` 报告渐变 IoU 0.5 主指标及 0.25/0.75 敏感性。
- [ ] 分别报告 FADE_IN、FADE_OUT、DISSOLVE、WIPE、OTHER_GRADUAL。
- [ ] 报告 TP、FP、FN、Precision、Recall、F1、端点误差、不确定率和困难负样本 FPPM。
- [ ] 按 source group bootstrap 1000 次，种子 `20261203`，同时报告 micro/macro。
- [ ] 保留所有失败、拒答和不确定案例；不得用总体均值隐藏运动叠化等失败。

## 五、访问和隐私边界

- 不访问 no-grant 状态的私人素材。
- 不把原始视频、关键帧、音频、转写或标签上传到外部模型/扫描服务。
- 标注页仅绑定回环地址，不开放局域网或公网。
- blind 标签、逐素材差异和中间裁决只对授权人员可见。
- 发布包只含合法且脱敏的聚合指标、脚本、许可记录和必要失败摘要。

## 六、申请结论

请求代码：

```text
REQUEST_GT01_BLIND_DATASET_REVISION=APPROVAL_REQUIRED
REQUEST_GT01_TWO_INDEPENDENT_ANNOTATORS=APPROVAL_REQUIRED
REQUEST_GT01_BLIND_LABEL_ACCESS=APPROVAL_REQUIRED
REQUEST_GT01_ONE_FROZEN_BLIND_EVALUATION=APPROVAL_REQUIRED
```

获得上述批准前，不得读取或评测 blind_test，也不得把 Phase 03.1/03.1.2.4 或 Phase 03.2 标记为通过/已授权。
