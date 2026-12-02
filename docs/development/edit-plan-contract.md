# Phase 02.3 剪辑计划契约

## 入口

剪辑计划使用 `coframe.edit-plan/v1`。服务端只接受结构化 JSON，不接受客户端 FFmpeg 参数、滤镜、协议或文件路径。

示例：

```json
{
  "schema_version": "coframe.edit-plan/v1",
  "plan_id": "5ff3c4cd-efd9-5c67-965c-6e677cbd2efa",
  "plan_version": 1,
  "media_scope": "phase-02-1-real-acceptance-20261202",
  "clips": [
    {
      "schema_version": "coframe.clip-specification/v1",
      "clip_id": "a01-0",
      "asset_id": "01a23429-384e-7711-80d6-ef8e1fbf486a",
      "video_stream_index": 1,
      "audio_stream_index": 0,
      "source_range": {
        "schema_version": "coframe.source-time-range/v1",
        "start_us": 2000000,
        "end_us": 8000000
      },
      "ordinal": 0,
      "preserve_original_audio": true,
      "volume_millibels": 0
    }
  ],
  "output": {
    "schema_version": "coframe.output-profile/v1",
    "name": "PORTRAIT_720",
    "width": 720,
    "height": 1280,
    "fps_numerator": 30,
    "fps_denominator": 1,
    "fill_mode": "FIT",
    "fit_color": "black",
    "video_codec": "h264",
    "pixel_format": "yuv420p",
    "audio_codec": "aac",
    "audio_sample_rate_hz": 48000,
    "audio_channels": 2,
    "threads": 2,
    "quality": 20
  },
  "audio_policy": "PRESERVE_WITH_SILENCE",
  "total_duration_us": 6000000,
  "source_authorization_refs": [
    "current persisted authorization reference"
  ]
}
```

## 强制规则

- `plan_id + plan_version` 不可变；相同版本写入不同内容返回 `PLAN_VERSION_CONFLICT`。
- 片段 ID 唯一，ordinal 从 0 连续递增，列表顺序就是输出顺序。
- 源区间必须满足 `0 <= start_us < end_us`，且左闭右开。
- `total_duration_us` 必须等于所有片段时长之和。
- 同一素材可以在不同片段中重复使用；不会因物理去重而拒绝。
- 输出 Profile 仅支持横/竖 720、横/竖 1080，编码为 H.264、`yuv420p`、AAC 48 kHz 双声道，帧率受限为 24/25/30/29.97。
- 每个源素材当前授权引用必须出现在计划中。

完整 Pydantic 定义见 `contracts/src/coframe_contracts/edit.py`。
