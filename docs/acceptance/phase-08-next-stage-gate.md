# Phase 08 启动门禁

```text
PHASE_06_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_07_STATUS=OWNER_REVIEW_REQUIRED
PHASE_07_1_STATUS=OWNER_REVIEW_REQUIRED
PHASE_07_OWNER_VISUAL_ACCEPTANCE=PENDING_REVIEW
PHASE_08_AUTHORIZATION=NOT_GRANTED
```

Phase 07.1 已根据负责人观看反馈完成故事、节奏、效果、音乐和质量检查增强，
但负责人尚未观看新版并确认明显改善，因此不得启动 Phase 08。

## 1. 负责人审查条件

负责人需实际完成：

1. 审查 [Phase 07.1 工程报告](phase-07-1-report.md)、状态 JSON、统一缺陷登记和
   公共审查 ZIP；
2. 在本机负责人页面播放市场旅行、轻快、舒缓、校园和原声/音乐对照；
3. 检查故事节拍、真实叠化、色彩、动态推拉、标题、字幕、波形、质量报告和
   实际时间线；
4. 核对真实公开衍生件、项目自产测试音乐、字体许可和“不代表独立手机”
   的实验分类；
5. 给出真实观看结论：明显改善、部分改善或未改善；不得由算法自动填写。

## 2. Phase 08 允许范围（授权后）

Phase 08 只处理用户、Project、成员、邀请、素材权限、上传、授权、撤回和审计，
并把当前本地 `media_scope` 迁移为正式项目级权限模型。

Phase 08 不得自动扩展为：

- Android 完整产品页面；
- DeltaEdit 多轨编辑；
- 正式商业渲染和分享；
- 社交平台、直播、支付或文生视频；
- 用未授权私人媒体做演示或外部模型实验。

## 3. 必须携带的限制

- 自然独立多手机同事件素材和人工准确率：`NOT_RUN`；
- 旅行数据为同一公开录像的三个窗口，不是独立设备；
- 真实用户叙事质量与满意度：`NOT_RUN`；
- 校园 ASR 仍有低可信错误：`OPEN`；
- Android Media3 真机成片播放：`NOT_RUN`；
- 生产级渲染、高级效果和完整 Media3/FFmpeg 预览一致性：后续阶段；
- FFmpeg 正式发行和 H.264/AAC 分发许可审计：`OPEN`；
- 已逻辑撤回成片的物理删除/保留策略：必须由 Phase 08 项目授权体系落实；
- 公共审查包不包含 MP4、原始素材、私人转写、字体二进制、模型权重或密钥。

## 4. 解除门禁

只有负责人明确给出 Phase 07.1 `PASS` 或书面 `PASS_WITH_APPROVED_SCOPE`，并把
`PHASE_08_AUTHORIZATION` 更新为 `APPROVED`，才可开始 Phase 08。
