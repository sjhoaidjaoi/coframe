# Phase 02.1 媒体导入手册

## 1. 当前边界

Phase 02.1 提供本地授权素材导入、探测、完整解码、内容寻址存储、MySQL 元数据和只读查询 API。它不是上传平台，也不实现缩略图、代理、裁剪、拼接、媒体任务调度或多人权限。

当前媒体 API 只允许本机回环访问，并在 production 环境关闭。没有 HTTP 文件上传或服务器路径导入入口。

## 2. 授权 manifest

```json
{
  "schema_version": "coframe.media-authorization/v1",
  "dataset_id": "internal-test-v1",
  "assets": [
    {
      "id": "asset-key-01",
      "path": "Phone_A/clip.mp4",
      "sample_class": "AUTHORIZED_REAL",
      "device_id": "PHONE_A",
      "original_status": "OWNER_CONFIRMED_ORIGINAL",
      "authorization": {
        "internal_use_authorized": true,
        "photographer_authorization": "GRANTED",
        "participant_consent": "GRANTED",
        "public_display": "DENIED",
        "public_dataset_distribution": "DENIED",
        "retention_policy": "INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
        "evidence_reference": "owner-record-id"
      }
    }
  ]
}
```

`AUTHORIZED_REAL` 只有在拍摄者授权和参与者同意均为 `GRANTED` 时才会读取。未知、拒绝或未声明的文件在打开文件前排除。

允许的样本类别：

- `AUTHORIZED_REAL`；
- `SYNTHETIC`；
- `DERIVED`。派生文件必须声明 `derived_from`，不能冒充原始手机文件。

## 3. 存储

配置：

- `MEDIA_ROOT`：开发媒体根；
- `MEDIA_TEST_ROOT`：测试媒体根；
- `MEDIA_QUOTA_GIB`；
- `MEDIA_MIN_FREE_GIB`；
- `MEDIA_MAX_FILE_BYTES`；
- `MEDIA_MAX_DURATION_US`。

原始对象 Key：

```text
originals/{sha256前2位}/{sha256第3-4位}/{sha256}.{mp4|mov}
```

原始文件名不进入路径。相同 scope 和 SHA-256 只保存一个物理对象，但逻辑素材状态保留来源类别和授权引用。

manifest 中的逐文件 `evidence_reference` 会与 dataset ID、manifest SHA-256 摘要和 asset ID 一起保存为授权追溯引用。路径在 manifest 层只做词法边界检查，之后由存储层拒绝符号链接、junction/reparse point 和媒体根逃逸。

## 4. CLI

批量导入：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass `
  -File scripts\import_media.ps1 import-batch `
  --media-root "<authorized-media-root>" `
  --manifest "<manifest.json>" `
  --output ".tools\media-import-result.json"
```

单文件导入：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass `
  -File scripts\import_media.ps1 import `
  --media-root "<authorized-media-root>" `
  --manifest "<manifest.json>" `
  --asset-id "<manifest-asset-id>"
```

查询：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\import_media.ps1 list --limit 20 --offset 0
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\import_media.ps1 show --media-id "<uuid>"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\import_media.ps1 check-consistency
```

## 5. API

- `GET /api/v1/media?limit=50&offset=0`
- `GET /api/v1/media/{media_id}`

只返回相对安全的媒体属性和数据库 ID，不返回服务器绝对路径、受控存储 Key、原始私人标签或文件下载。

## 6. 导入状态

```text
STARTED -> STAGED -> PROBED -> VALIDATED -> COMMITTED
                                      \-> FAILED
existing SHA-256 ---------------------> DUPLICATE
authorization rejected ---------------> EXCLUDED
```

文件先写入 `temp/`，完整校验后以内容哈希原子提交。数据库提交失败时不删除可能被其他导入使用的最终文件；一致性检查会报告孤立对象，但本轮不自动清理。

## 7. 错误码

常见错误：

- `PHOTOGRAPHER_AUTHORIZATION_NOT_CONFIRMED`
- `PARTICIPANT_CONSENT_NOT_CONFIRMED`
- `INTERNAL_USE_NOT_AUTHORIZED`
- `SOURCE_EMPTY`
- `SOURCE_TOO_LARGE`
- `SOURCE_REPARSE_POINT_REJECTED`
- `MEDIA_QUOTA_EXCEEDED`
- `MEDIA_DISK_SPACE_LOW`
- `INVALID_MEDIA_CONTAINER`
- `INVALID_MEDIA_TIME`
- `UNSUPPORTED_CONTAINER`
- `UNSUPPORTED_VIDEO_CODEC`
- `UNSUPPORTED_AUDIO_CODEC`
- `NO_VIDEO_STREAM`
- `MEDIA_PROBE_FAILED`
- `MEDIA_VALIDATION_FAILED`
- `MEDIA_DATABASE_COMMIT_FAILED`
- `MEDIA_STORAGE_INCONSISTENT`

## 8. 一致性检查

检查内容：

- 每个 committed storage object 是否存在；
- 文件大小和 SHA-256 是否匹配；
- 是否存在没有数据库引用的项目媒体文件。

发现 orphan 时返回非零退出码，不自动删除。
