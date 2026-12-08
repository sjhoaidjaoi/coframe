# 同幕 CoFrame Phase 03.6 工程验收报告

2026-12-07，Asia/Shanghai

```text
PHASE_03_5_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_03_6_AUTHORIZATION=APPROVED
PHASE_03_6_STATUS=OWNER_REVIEW_REQUIRED
PHASE_03_7_AUTHORIZATION=NOT_GRANTED
```

Phase 03.6 已完成统一多模态分析任务、正式 Worker 调度、MySQL 特征版本索引、
派生对象存储、缓存、原子发布、基础授权撤回和本地 API。负责人验收尚未完成，
因此状态不是 `PASS`，Phase 03.7 未启动。

## 入场修复

- LocalWhisper 现在以结构化 JSON 为主输出，验证记录 schema、文本、时间、
  顺序和部分窗口失败；不再从标准输出静默推断完整成功。
- `_infer` 在执行期间限制 stdout/stderr 字节数，监控工作集和超时，使用
  Windows Job Object 终止整棵进程树，并清空临时目录。
- 子进程环境只保留系统必要变量、临时目录和受控 Python 路径；无关密钥不
  继承。
- 推理完成后重新核验权重和运行文件摘要。
- SpeechGrant、ASR 授权和主体标签引用只由服务端授权快照构造，任务请求
  禁止携带授权字段。
- CoSense 生产算法源码未改变；入场修复在本地模型适配器。

## 实现文件

- Worker/应用：`backend/src/coframe_backend/analysis/`
- 任务 API/授权：`task_api.py`、`task_service.py`、`analysis/api.py`
- MySQL 模型：`backend/src/coframe_backend/db/models.py`
- 迁移：`backend/migrations/versions/0006_phase036_analysis_features.py`
- 共享契约：`contracts/src/coframe_contracts/task.py`、`analysis.py`
- 发布日志：`backend/src/coframe_backend/media/task_artifacts.py`
- CoSense 修复：`evaluation/src/coframe_evaluation/cosense/models.py`
- 文件名兼容：`evaluation/src/coframe_evaluation/shot_dataset/coshot_collection.py`
- 回归：`backend/tests/test_analysis_contracts.py`、
  `backend/tests/test_phase036_mysql.py`、`tests/test_coshot_collection.py`

架构细节见 [Phase 03.6 架构](phase-03-6-architecture.md)。

公共审查包：
`.tools/phase-03-6-integration/phase-03-6-integration-public.zip`，
最终 SHA-256 和逐成员摘要见 [归档发布记录](phase-03-6-archive-release.json)。

## 真实 MySQL 与 Worker 闭环

证据：
`.tools/phase-03-6-integration/run-d13a091980ef4333bc073c78d3ae47e5/summary.json`。

测试使用 MySQL 8.0.46、独立 `coframe_test` scope、公开工程素材的受控 MP4
衍生件及其明确无音轨衍生件。实际完成：

1. 授权媒体导入及 SHA-256 校验。
2. 统一任务提交、重复请求幂等、Worker 认领、租约和心跳。
3. CoShot、CoQuality、CoKey、CoAudio、CoSense 视觉、MobileNetV2 语义。
4. 独立授权 Whisper：`PARTIAL`，1 个真实转写段。
5. 无音轨任务返回 `UNAVAILABLE/NO_AUDIO`，没有伪造指纹或文本。
6. 精确帧、质量窗口、关键帧、音频段、语义和对象引用发布到 MySQL。
7. API 详情、镜头、关键帧、质量、音频、语义和转写均返回 200。
8. 重建 TaskService 后重新读取成功，证明不是进程内假结果。
9. 配置仅改 `analysis_max_keyframes` 时，CoShot、CoQuality、CoAudio 命中，
   CoKey 重算，证明局部失效。
10. 撤回 `ASR_TRANSCRIPT`：ASR 版本及读取失效，新 ASR 任务被拒绝，CoShot
    仍可读。
11. 撤回 `AUDIO_FEATURE`：音频及依赖 ASR 版本逻辑失效，派生音频对象失效。

实测计数：4 个已发布运行、4 个成功任务、1 个镜头、25 个质量窗口、2 个
正式质量关键帧、1 个 ASR 段。

## 测试结果

| 范围 | 实际结果 | JUnit/证据 |
| --- | --- | --- |
| Ruff | 通过，退出 0 | 工程命令记录 |
| mypy strict | 187 个源码文件通过 | 工程命令记录 |
| Alembic current | `0006_phase036 (head)` | 隔离 MySQL 8.0.46 |
| Alembic check | 无待生成操作 | 隔离 MySQL 8.0.46 |
| 全仓非 MySQL | 587 通过、1 跳过、0 失败；36 个 MySQL 用标记分离 | `.tools/phase-03-6-integration/full-nonmysql.junit.xml` |
| Phase 03.6 真实闭环 | 1 通过、0 失败、0 跳过 | `.tools/phase-03-6-integration/phase036-mysql.junit.xml` |
| REL-01 + 任务队列 | 12 通过、0 失败、0 跳过 | `.tools/phase-03-6-integration/history-mysql.junit.xml` |
| 其余媒体/API MySQL | 23 通过、0 失败、0 跳过 | `.tools/phase-03-6-integration/media-mysql.junit.xml` |

合计 624 项：623 通过、1 跳过、0 失败。跳过项为既有受限控制素材，不是
Phase 03.6 新结果。测试收集已恢复 `scenedetect==0.7.3`，不再有缺依赖导致的
收集中止。

全仓首次和第二次运行的路径/ACL 噪声、Windows 原子替换竞争及 Frame Index
验证顺序问题均在过程中复现并修复；原始失败记录和重跑结果保留，没有通过
删除测试或放宽断言取得通过。

## 已验证的可靠性

- 多对象发布日志兼容旧单对象格式。
- TaskService 取消、完成、租约、崩溃恢复、数据库连接中断和对象补偿由
  REL-01 真实 MySQL 回归复验。
- 文件对象摘要/大小再验证；缓存读取 ORB 和嵌入时重新读取并校验对象。
- scope 隔离、路径穿越和 Unicode/空格/大小写目录冲突有反例。
- 模型输出、临时目录、进程树、无关密钥、路径和 API 绝对路径暴露有反例。

## 保留限制

- `INT-COQUALITY-WORKER-01` 的 Worker/MySQL/API 范围已完成；Android 质量
  检查 UI 保留到产品 UI 阶段。
- 自然多人跨视角、自然多人设备音频、中文泛化 CER 和独立语音时间戳真值
  仍未验证；保留 `COSENSE-NATURAL-CROSSVIEW-01`、
  `COSENSE-ASR-CER-01`、`COSENSE-ASR-TIMESTAMP-GT-01`。
- 物理低端设备、长期 soak、Linux、断电和离线 MySQL 仍按已批准范围延期。
- OpenCV MJPEG 编码器风险、FFmpeg/OpenCV发行许可和完整静态依赖审计仍保留。
- 正式多人项目权限和 Phase 08 撤回治理不在本阶段完成。
- 当前只允许受控本地验证，不开放公网不可信媒体服务。

## 复现

```powershell
.venv\Scripts\python.exe -m ruff check backend/src backend/tests contracts/src evaluation/src algorithms/src tests
.venv\Scripts\python.exe -m mypy backend/src contracts/src algorithms/src evaluation/src
.venv\Scripts\python.exe -m pytest -q -m "not mysql" --basetemp=.tools/phase-03-6-integration/pytest-temp-replay
$env:COFRAME_ENV_FILE='.env.test'; $env:COFRAME_RUN_MYSQL_TESTS='1'
.venv\Scripts\python.exe -m pytest backend/tests/test_phase036_mysql.py -q
.venv\Scripts\python.exe -m pytest backend/tests/test_task_queue_mysql.py backend/tests/test_rel01_mysql.py -q
```

真实闭环需要 `.env.test` 指向隔离 `coframe_test`、授权公开来源和本机已冻结
MobileNetV2/Whisper 文件。缺少资源时必须保持不可用或 `BLOCKED`，不能伪造。

