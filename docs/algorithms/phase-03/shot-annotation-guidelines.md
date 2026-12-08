# CoShot 人工镜头边界标注规范

标注协议版本：`shot-annotation/v1.1`（兼容读取 `shot-annotation/v1`）

## 1. 标注对象和时间语义

标注绑定具体 `asset_id`、选中视频流和原始有符号整数 PTS。区间统一为左闭右开 `[start_pts,end_pts)`，时间基为 `time_base_num/time_base_den`。

帧身份至少由 `asset_id`、流索引、源 PTS 和显示序决定。标注工具从 FFprobe 的显示帧序列建立持久化索引，逐帧前进和后退直接操作该索引，不使用平均帧率。视频元素的 `currentTime` 只用于粗略定位，最终标记必须来自服务端返回的精确帧快照和原始整数 PTS。

## 2. 类别

| 类别 | 定义 | 必填时间字段 |
| --- | --- | --- |
| `HARD_CUT` | 前后两个独立镜头在相邻显示帧间直接切换 | `boundary_pts` = 新镜头第一显示帧 PTS |
| `FADE_IN` | 从单色/空白逐渐显现镜头 | `start_pts, end_pts` |
| `FADE_OUT` | 镜头逐渐过渡到单色/空白 | `start_pts, end_pts` |
| `DISSOLVE` | 两镜头同时混合的叠化 | `start_pts, end_pts` |
| `WIPE` | 通过移动几何边界替换画面 | `start_pts, end_pts` |
| `OTHER_GRADUAL` | 其他持续可见的编辑转场 | `start_pts, end_pts` |
| `CONTINUOUS` | 明确观察到的连续无切区间 | 可选观察区间 |
| `FLASH_NEGATIVE` | 短时曝光/白色/黑色冲击，前后为同一内容 | 可选影响区间 |
| `MOTION_NEGATIVE` | 快摇、甩镜或高速主体运动，无编辑切点 | 可选运动区间 |
| `OCCLUSION_NEGATIVE` | 前景遮挡、车身、人群或物体短时遮住画面 | 可选遮挡区间 |
| `EXPOSURE_NEGATIVE` | 连续亮度、自动曝光或低光变化 | 可选变化区间 |
| `UNCERTAIN` | 证据冲突或无法从画面可靠判断 | 已知边界或区间 |

硬切不得同时填 `start_pts/end_pts`。渐变不得用单点替代区间。负样本类别不能记录成切点。

## 3. 判断规则

1. 新镜头第一显示帧才算硬切位置，上一镜头末帧不是切点。
2. 渐变从可见变化的第一显示帧开始，到过渡结束后的第一个稳定显示帧结束。
3. 连续镜头不标硬切；“无切”观察可作为 `CONTINUOUS`。
4. 镜头内部摄像机运动不改变镜头身份。
5. 闪光、快门明暗变化和曝光跳动不自动成为切点。
6. 前景遮挡后恢复同一构图和内容时，记录遮挡负样本而非新镜头。
7. 画面看似不同但无法确认是否为独立镜头时，允许 `UNCERTAIN`，并写明冲突证据。
8. 算法预测、接触表自动排布或检测器输出不得成为 Ground Truth。
9. 时间码显示舍入不能替代源 PTS；需要用相邻帧 PTS 和真实显示帧确认。
10. 同一素材可同时包含多个类别，但不得重复提交同一观察。

## 4. 双人标注

两名标注员独立完成同一工作包：

- `ANNOTATOR_A` 不得查看 `ANNOTATOR_B` 已填结果；
- 每轮锁定同一 `asset_id`、SHA-256、流、时间基和标注版本；
- 完成行使用 `annotation_status=COMPLETE`；
- 未完成草稿不得参与统计；
- 修改真实行必须更新 `updated_at_utc` 和证据说明，禁止删除失败观察。

建议工作顺序：

1. 先看整片建立镜头结构；
2. 用接触表定位疑似边界；
3. 回到播放器逐帧确认；
4. 对 VFR/非零起点保留实际 PTS；
5. 最后检查负样本区间和不确定项。

## 5. JSONL 字段

每行必须包含：

```text
annotation_id, asset_id, source_work_id, annotation_version,
annotator_id, annotation_role, annotation_status, boundary_type,
boundary_pts, start_pts, end_pts, time_base_num, time_base_den,
frame_identity_version, frame_index, pts, presentation_time_us,
presentation_time, start_frame_index, start_time_us, start_time,
end_frame_index, end_time_us, end_time, end_boundary_mode,
confidence, annotator_certainty, evidence_notes,
created_at_utc, updated_at_utc
```

`confidence` 在本阶段没有校准概率含义，人工数据始终写 `null`。主观确定度使用 `CERTAIN/PROBABLE/UNCERTAIN` 的 `annotator_certainty`，不能把 0.9 解释为 90% 正确概率。

`frame_identity_version` 固定为 `coframe.frame-index/v1`。原始整数 PTS 与 `time_base_num/time_base_den` 是可恢复的权威时间；`presentation_time` 和微秒字段用于可读展示及交叉校验。`end_boundary_mode` 为 `BOUNDARY_FRAME` 时，结束帧 PTS 就是右开端点；为 `LAST_INCLUDED_FRAME` 时，`end_pts` 是右开端点，结束帧索引指向其前最后一个显示帧。

示例硬切：

```json
{"annotation_status":"COMPLETE","boundary_type":"HARD_CUT","frame_index":90,"pts":46080,"boundary_pts":46080,"presentation_time_us":3000000,"presentation_time":"00:00:03.000000","start_pts":null,"end_pts":null,"time_base_num":1,"time_base_den":15360}
```

示例渐变：

```json
{"annotation_status":"COMPLETE","boundary_type":"DISSOLVE","boundary_pts":null,"start_frame_index":90,"start_pts":46080,"start_time_us":3000000,"start_time":"00:00:03.000000","end_frame_index":120,"end_pts":61440,"end_time_us":4000000,"end_time":"00:00:04.000000","end_boundary_mode":"BOUNDARY_FRAME","time_base_num":1,"time_base_den":15360}
```

示例不代表真实素材结论，只用于字段形状。

## 6. 差异和仲裁

差异工具默认硬切容差 100 ms，渐变 IoU 阈值 0.5。报告至少给出：

- 双方匹配数；
- 单方独有边界/区间；
- 硬切时间误差；
- 渐变 IoU；
- 按素材和类别的差异；
- 最终一致率。

仲裁由第三名技术人员执行，记录双方标注 ID、证据帧、最终类别、最终 PTS/区间、理由和时间。无法达成高确定结论时保留 `UNCERTAIN`，不能用多数投票掩盖证据不足。

## 7. 标注辅助工具

`scripts/shot_dataset.ps1 serve --host 127.0.0.1 --port 8765` 启动回环页面，支持：

- 选择允许的素材；
- 视频播放、暂停、时间定位；
- 基于 FFprobe 实际显示帧序列的前后步进；
- 基于 FFmpeg 原始 PTS 的精确帧快照；
- 单点硬切和渐变起止 PTS 记录；
- 负样本/不确定项证据说明；
- 客户端导出 JSONL。

页面不会把记录上传服务器，也不会自动生成算法预测。每次逐帧操作由服务端从真实显示帧索引中取索引，FFmpeg 通过原始整数 PTS 解码目标帧，`showinfo` 再次核验解码 PTS。导出前服务端逐行校验帧索引、PTS、时基和可读时间，校验通过后才允许下载 JSONL。

VFR 不均匀间隔、非零起始 PTS 和 B 帧重排均按 FFprobe 的显示序列处理。若任何原始 PTS 缺失、重复或非单调，整段索引拒绝使用并返回明确错误，不进行静默修正。视频元素仍用于粗略浏览，不能单独作为精确标注依据。

联系表按素材生成 4×3 帧网格并写时间提示，只用于定位候选，不直接作为标签。

## 8. 完成度和盲测隔离

`annotation_workpacket.json` 统计总项、完成项和比例。只有双方 `COMPLETE` 且差异已仲裁的资产才计入可用标注。

训练/验证标签和盲测标签分目录保存。盲测标签在冻结前不得由调参人员读取；揭盲后如需修改方法，必须另建新盲测版本，不能对同一盲测集反复拟合。
