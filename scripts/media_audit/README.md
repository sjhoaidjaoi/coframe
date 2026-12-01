# 验收媒体审计工具

该目录只包含 Phase 02.0 验收使用的只读媒体审计工具，不实现正式媒体业务 Runner。

## 安全边界

- 不硬编码真实媒体目录；
- 只处理 manifest 中 `authorized_internal_use=true` 的素材；
- 未列入 manifest 的文件不计算哈希、不探测、不解码；
- 读取锁定的 FFmpeg/FFprobe 路径并验证二进制 SHA-256；
- 不修改、转码、移动或删除输入媒体；
- 输出必须在输入媒体目录之外，且拒绝覆盖已有审计 JSON；
- 不将真实媒体或输出 JSON 提交 Git。

## Manifest

每个样本必须声明：

```json
{
  "path": "Phone_A/example.mp4",
  "sample_class": "AUTHORIZED_REAL",
  "authorized_internal_use": true,
  "device_id": "PHONE_A",
  "original_status": "OWNER_CONFIRMED_ORIGINAL",
  "authorization": {
    "internal_research_test": "GRANTED",
    "public_display": "NOT_GRANTED",
    "public_dataset_distribution": "NOT_GRANTED"
  }
}
```

允许的 `sample_class`：

- `AUTHORIZED_REAL`：来源明确且获内部研发/测试授权的真实素材；
- `SYNTHETIC`：合成测试素材；
- `DERIVED`：由真实或合成素材生成的派生测试文件，必须提供 `derived_from`。

运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass `
  -File scripts/media_audit/audit_media.ps1 `
  -MediaRoot "D:\authorized-media" `
  -Manifest "D:\authorized-media-manifest.json" `
  -Output ".tools/media-audit/run.json"
```

脚本兼容 Windows PowerShell 5.1，使用项目 Python 3.12 和锁定的 FFmpeg/FFprobe 9.1。
