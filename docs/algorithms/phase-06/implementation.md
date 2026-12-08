# Phase 06 StoryOpt 实际实现

## 1. 纯算法包

`algorithms/src/storyopt/`

- `contracts.py`：意图、候选、时间线、结果和验证契约；
- `intent.py`：规则意图解析及授权文本模型输出校验；
- `candidates.py`：候选裁剪与真实证据映射；
- `core.py`：硬约束、事件 Beam Search、目标时长补足、顺序和转场物化；
- `baselines.py`：六个公平基线与消融；
- `evaluation.py`：独立工程指标；
- `validation.py`：时间线合法性检查；
- `render_preview.py`：转成 Phase 02 硬切预览 EditPlan。

算法包不导入 FastAPI、SQLAlchemy、数据库或供应商模型 SDK。

## 2. 后端

- `coframe_backend.storyopt.service`：任务提交和输入身份；
- `pipeline.py`：授权图读取、候选/字幕/音乐组装、计算和发布；
- `repository.py`：授权一致读取与诊断 HTML；
- `api.py`：loopback-only 任务和只读 API；
- `db/storyopt_models.py`：run、dependency、timeline clip 投影；
- Alembic `0010_phase060`。

## 3. 发布事务

计算前保存 EventGraph 结果和依赖摘要。Worker fence 后重新验证：

- 当前 EventGraph 可读性、状态与输入摘要；
- CoAlign、FeatureBundle、特征版本和授权；
- ASR 字幕依赖；
- 音乐 manifest 与授权；
- 候选源媒体状态；
- 独立时间线验证；
- 租约、取消和 Worker 控制。

授权撤回会同步把关联 StoryOpt run 标为 `WITHDRAWN`。

## 4. 编辑与渲染边界

完整 StoryTimeline 包含音乐、原声、字幕、滤镜和转场计划。Phase 02 预览只消费：

- 已验证源区间；
- 硬切顺序；
- 实际选中的视频/音频流索引；
- 原声音量；
- 输出画幅。

非零转场、音乐、字幕和滤镜明确标记后续阶段，不声称当前已渲染。

