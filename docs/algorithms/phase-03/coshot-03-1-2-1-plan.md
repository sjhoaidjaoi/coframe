# Phase 03.1.2.0 验收记录与 Phase 03.1.2.1 任务

状态 `AWAITING_OWNER_ACCEPTANCE`。Phase 03.1.2.1 任务尚未启动。开发范围以通过本阶段验收后的负责人授权为准。

## 下一阶段任务

| 顺序 | 任务与独立交付 | 完成证据 |
| --- | --- | --- |
| 1 | 从已批准权利的新公开来源扩充训练和全新的独立验证候选。先冻结来源依赖图和数据协议，再产出 train 搜索清单。为正式自然评测准备人工完全标注区间 | 获取、许可、帧索引、源与派生哈希、来源碰撞处置；标注覆盖记录与独立审校差异 |
| 2 | 建立 `algorithms/src/coshot/`、`evaluation/configs/coshot/` 和独立实验入口。复用只读 `FrameSample` 契约，落实候选、状态变化、解释和诊断；以阶段设计为规范 | 独立源码、配置 schema、运行制品、精确身份输出、边界条件；B1–B4 对照只在评测层使用 |
| 3 | 实现硬切、低对比结构、闪光恢复与局部遮挡策略。比较因果背景与双侧背景、时序窗口、配准方法及算力降级 | 逐来源组消融，包含负窗误报、低对比召回、相邻硬切、A→B→A、弱纹理、片首尾和 VFR；逐个候选记录解释和缺失证据 |
| 4 | 落实淡入、淡出、溶解和擦除的区间拟合与类别竞争，复核首次可见帧、末纳入帧和右端点 | 四型合成构造重放、已知误差、真实待确认案例、分型指标；射影/移动前景、曝光及真实硬切邻近渐变作为困难对照 |
| 5 | 跑训练搜索与逐项消融，冻结算法、参数、资源 profile 和参考协议，再运行一次独立验证。校准数据量足够时验证概率，否则只发布 `score` | 冻结指纹、逐素材与逐来源组产物、匹配与忽略记录、设备性能和低算力降级审计 |
| 6 | 提交独立实验验收，并提供人可逐帧复核的错误案例 | 可复现实验命令、实际退出码及失败、隐私与分组审计、版本签收。不触及 `blind_test` |

Gradual 端点、VFR 和异常输入测试至少覆盖非零/负首 PTS、不均匀帧间隔、整数溢出保护、近似相同的微秒值、B 帧、重复/逆序 PTS、源身份变更、末帧时长未知，以及解码中途失败后的原子清理。正误候选同时验证类型、PTS、诊断原因与内存上界。

## 本阶段复跑

在仓库根目录将已核验原件放在 `.tools/coshot-phase-03-1-2-0/mexico-city-ollie-030.webm`。源码校验其路径、魔数、字节数和 SHA-256。历史训练媒体从锁定的原数据集位置只读。结果只含帧身份、特征和公开素材索引记录。

```powershell
$env:PYTHONPATH = "$PWD;$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
$shotPython = '.tools/shot-baseline-venv/Scripts/python.exe'
$studyDir = '.tools/coshot-phase-03-1-2-0'
& $shotPython -B scripts/study_coshot_features.py --output "$studyDir/features-repeat.json"
Get-FileHash "$studyDir/features-repeat.json",'docs/algorithms/phase-03/coshot-feature-study.json'
```

Windows 11 `10.0.26300`，Ryzen 9 8945HX、32 逻辑处理器。Python 3.12.16、NumPy 2.5.5、OpenCV 5.1.0、锁定 FFmpeg/FFprobe 9.1。输入长边 256、OpenCV/FFmpeg 解码单线程、关闭 OpenCL。脚本使用固定帧对，无随机采样。两次实际运行退出 0，30 个配对、27 个渐变轨迹点和 6 个获取素材索引行逐字节一致，SHA-256 `5623787aed027f6514b4815a79aa90f9b54b234cfa83ee64dc98817070bf8ac2`。运行未读取验证媒体、验证像素或盲测媒体/标签。

## 核验记录

| 检查与实际命令 | 结果 |
| --- | --- |
| `.venv/Scripts/ruff.exe check .`、`.venv/Scripts/ruff.exe format --check .` | 退出 0；281 个文件已格式化 |
| `python -B -m mypy --config-file pyproject.toml --cache-dir .tools/coshot-phase-03-1-2-0/mypy backend/src contracts/src algorithms/src evaluation/src scripts/study_coshot_features.py`，显式设置源码 `MYPYPATH` 与既有基线实验依赖 | 退出 0，102 个源文件 |
| `python -B -m pytest -q tests/test_b1_grayscale_diff.py tests/test_b2_hsv_histogram.py tests/test_b3_pyscenedetect.py tests/test_b4_evidence_fusion.py tests/test_shot_baseline_input.py --basetemp .tools/coshot-phase-03-1-2-0/pytest-frozen`，复用锁定基线依赖 | 退出 0，148 通过，包括既有精确帧输入和解码回归 |
| `python -B -m pytest -q backend/tests -m 'not mysql' --basetemp .tools/coshot-phase-03-1-2-0/pytest-backend`，`COFRAME_ENV_FILE` 指向独立不存在的测试路径 | 退出 0，58 通过，27 排除，1 条 Starlette/httpx 弃用警告 |
| `pwsh -NoProfile -ExecutionPolicy Bypass -File scripts/check_docs.ps1`、`git diff --check`、工作区前后 SHA-256 核对 | 均退出 0。文档链接与 118 条追溯通过；366 个原工作区文件逐字节相同，新增 8 个交付文件 |
| 历史验收 ZIP `zipfile.testzip()` 与 `SHA256SUMS.txt` 全成员校验 | 退出 0，82 个成员摘要及 ZIP CRC 通过。ZIP SHA-256 `4cac395dc844ffea625ef86bb61b75451e299e00f34d804a666738028a63d752` |
| 人工验收、CoShot 冻结后独立验证、自然完整标注、置信度校准和低算力实测 | `NOT_RUN`。待本阶段签收及后续开发 |
| 隔离 MySQL 集成与业务数据库连通 | `NOT_RUN`。本阶段只研究算法输入、证据和设计 |

实际新增文件见 [本阶段入口](coshot-03-1-2-0.md)，本机媒体与回归日志在 Git 忽略的 `.tools/coshot-phase-03-1-2-0/`。已知不足包括原验证帧的连续低分细节未保存、真实完整标注缺口和新取得 WebM 色彩标签不全。低算力目标和阈值是待验证设定。Phase 03.1.2.0 到此停在负责人验收点。
