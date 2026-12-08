# CoShot 镜头边界数据集规格

版本：`phase-03-1-0-20261203`

本文件冻结 Phase 03.1.0 的数据边界；不代表 Phase 03.1.1 检测算法已开始。

## 1. 目标与数据边界

数据集服务真实手机素材上的硬切、渐变、困难负样本和性能评测。正式数据分为：

| 数据组 | 定义 | 允许用途 |
| --- | --- | --- |
| `AUTHORIZED_REAL` | 通过 Phase 02 当前授权、原件身份和内部使用范围复核的团队素材 | 内部训练、验证、盲测 |
| `PUBLIC_REAL` | 逐文件许可通过的真人/环境/事件视频 | 内部训练、验证、盲测及许可允许的研究 |
| `PUBLIC_ANIMATION` | 逐文件许可通过的开放动画 | 补充剪辑结构，不冒充真人拍摄 |
| `PUBLIC_VISUALIZATION` | NASA 等数据可视化或非摄像视频 | 补充图形变化，不冒充手机原片 |
| `SYNTHETIC` | FFmpeg/Python 可控生成件 | 验证精确边界、PTS 和边界工具 |

合成件始终单列，不能用其数量补齐真实硬切、真实渐变或真实困难负样本目标。

## 2. 目录和提交规则

本机大体积目录：

```text
.tools/phase-03-1-0-dataset/
  raw/public/
  raw/self/
  synthetic/
  metadata/
  annotations/
    contact_sheets/
    frame_indexes/
    frame_previews/
    blind_labels/
  splits/
  evaluation/
  reports/
```

媒体、联系表、盲测标签和逐文件私人授权信息均由 `.tools/` 规则排除出 Git。`raw/self/` 只保存来源引用和受控映射，不复制已有原件。

仓库内保留：

- `evaluation/configs/shot_public_media_candidates.json`：公开候选的脱敏许可元数据；
- `evaluation/configs/evaluation_config.yaml`：冻结评价配置；
- `evaluation/templates/`：标注和仲裁模板；
- `evaluation/src/coframe_evaluation/shot_dataset/`：数据准备和审计代码；
- `docs/`：规范、验收和来源报告。

## 3. 核心标识

`asset_id` 标识一个具体文件，`source_work_id` 标识原始作品或受控来源组，`sha256` 标识精确内容。`device_id` 只用于团队素材匿名设备分组。

以下对象必须进入同一泄漏防护组：

- 同一视频切出的片段；
- 原件、代理、转封装、去音轨和转码；
- 同一电影的相邻片段；
- 相同 SHA-256；
- 同一次拍摄会话且可能重叠的 B-roll；
- 合成脚本、随机种子和场景配置的派生。

已知 `derived_from` 必须形成可解析来源链。

## 4. 数据清单

正式清单使用 `coframe.shot-dataset/v1`，至少包含：

```text
asset_id, source_work_id, title, author, source_page_url, download_url,
license, license_url, attribution, acquisition_time_utc, original_filename,
relative_path, file_size, sha256, download_status, rights_status,
sample_class, original_status, source_selector, device_id, derived_from,
alias_count, content_tags, rights_notes
```

`rights_status` 只允许 `ACCEPTED/PENDING_REVIEW/REJECTED`。正式清单只接纳 `ACCEPTED`；待审项单独登记。

团队原件 `source_selector=SELF_AUTHORIZED_ROOT` 只允许映射到已导入内容地址对象。发现脚本在读取前验证当前授权、原件状态、匿名设备 ID 和文件存在性；缺失或未知项进入复核清单。

## 5. 媒体完整性

每个真实候选必须使用项目锁定的 FFmpeg/FFprobe 9.1 执行：

1. 文件大小与 SHA-256；
2. 容器和视频流探测；
3. 视频完整解码；
4. 每条音轨完整解码；
5. 分辨率和旋转/SAR；
6. 原始有理数时间基；
7. 实际显示帧 PTS；
8. CFR/VFR 分类；
9. 重复/非单调 PTS；
10. 与登记哈希前后一致性。

完整解码失败、时间戳异常、原件哈希变化或授权失效的资产不得进入划分。VFR 保留真实 PTS，不能用 `frame_index / average_fps` 推算。

标注工具的帧索引由 FFprobe 显示帧序列生成，保存原始 `pts`、`best_effort_timestamp`、有理数时基、显示序、持续时间、关键帧和图像类型。任何原始 PTS 缺失、重复或非单调会使该资产索引明确失败，不补值、不重排。逐帧导航和边界记录使用该索引；FFmpeg 通过目标整数 PTS 解码预览帧并核验实际解码 PTS。`video.currentTime` 仅用于粗略 seek。

完全相同文件只由 SHA-256 判定。低成本 dHash 只产生近重复复核候选，不能自动合并原件或来源组。

媒体工具只接收固定参数数组，stdout/stderr 单次最多 64 MiB；公开下载只允许 HTTPS 和 `download.blender.org`、`upload.wikimedia.org`、`images-assets.nasa.gov` 三个已审查主机，重定向后再次核验主机。

## 6. 合成数据

生成器版本：`coframe-synthetic-shot-generator/v1`。

每段记录：

- 随机种子；
- lavfi 输入内容；
- 完整 FFmpeg 参数数组；
- 输出 SHA-256、字节数、有理时间基和帧率；
- 精确硬切 PTS；
- 渐变 `[start_pts,end_pts)`；
- 困难负样本窗口；
- 实际输出帧 PTS 验证结果。

至少覆盖硬切、多硬切、淡入、淡出、叠化、闪光、曝光变化、平移、快速运动、手持抖动、遮挡、低光和连续无切。输出统一为可完整解码的 H.264 MP4，不依赖 GPU。

## 7. 标注与划分

标注版本为 `shot-annotation/v1`。真实剪接和困难负样本由两名标注员独立完成，第三名仲裁者处理差异；生成器真值标为 `SYNTHETIC_REFERENCE`，不冒充人工标注。

划分使用固定种子 `20261203`，目标约 60%/20%/20%。划分单位是来源组，不按单文件随机。盲测标签位于独立目录，开发阶段不得读取或用于调参。

输出：

- `splits/split_manifest.json`
- `splits/leakage_check.json`
- `splits/dataset_statistics.json`

## 8. 统计门槛

首批目标：

- 至少 15 段真实/公开视觉视频；
- 至少 10 个独立真实来源组；
- 20–30 段合成视频；
- 至少 100 个真实硬切；
- 至少 30 个真实渐变区间；
- 至少 60 个真实困难负样本窗口。

真实人工标注尚未完成时，报告必须使用 `PARTIAL`，列明缺口。合成数据只报告为合成结果。

## 9. 可复现命令

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/shot_dataset.ps1 discover
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/shot_dataset.ps1 download
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/shot_dataset.ps1 audit
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/shot_dataset.ps1 synthetic
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/shot_dataset.ps1 split
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/shot_dataset.ps1 annotations
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/shot_dataset.ps1 frame-indexes
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/shot_dataset.ps1 frame-benchmark --asset-id phone-a-01 --output .tools/phase-03-1-0-dataset/reports/frame_navigation_benchmark.json
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/shot_dataset.ps1 registries
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/shot_dataset.ps1 validate
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/shot_dataset.ps1 summary
```

标注辅助页只绑定回环地址：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/shot_dataset.ps1 serve --host 127.0.0.1 --port 8765
```

## 10. 变更规则

- 时间基、区间闭合规则、标签类别、拆分种子或主评价容差的改变需要新配置版本和迁移说明；
- 不修改已有文件哈希对应的标签；
- 替换真实素材时保留旧清单和来源链；
- Phase 03.1.1 只能消费冻结清单，不得反向改写本阶段真值；
- 任何授权撤回在读取、处理和发布前优先阻断。
