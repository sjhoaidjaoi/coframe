# Phase 02.1 媒体时间模型

## 1. 原则

媒体原始时间使用整数 tick 与有理 time_base 保存，不把 `frame_index / fps` 当作通用时间来源。业务共享时间使用有符号 64 位微秒。

```text
microseconds = round_half_away(ticks * time_base_num * 1_000_000 / time_base_den)
```

舍入只允许在统一时间转换函数中发生一次。负数按绝对值四舍五入后恢复符号，保证对称。

## 2. 保留的原始信息

- `stream_index`
- `time_base.numerator/denominator`
- 起始 PTS tick
- 首末视频 packet PTS/DTS 原始 tick 及按同一 time_base 换算的微秒值
- 视频 duration 微秒
- 帧时间戳分析摘要
- 音频 time_base、起始 PTS、duration

详细帧时间戳只用于 VFR/CFR 分析摘要，不把全部 frame 行写入 MySQL。

## 3. 语义边界

| 名称 | 本阶段含义 |
| --- | --- |
| 原始 PTS | 媒体流 time_base 中的显示时间 tick |
| 原始 DTS | 解码时间 tick，可为负 |
| 显示时间 | PTS 按 time_base 转换后的媒体内时间 |
| 解码时间 | DTS 按 time_base 转换后的媒体内时间 |
| 媒体相对时间 | 相对源媒体起始事件的媒体时间 |
| 跨设备全局时间 | Phase 04 才允许产生，本阶段不实现 |

负 DTS 表示解码重排或编辑列表偏移，不自动等于损坏。

## 4. 无效输入

以下情况失败而不是填 0：

- time_base 缺失；
- 分子或分母不是正数；
- 时间值非有限；
- 转换结果超出 int64 微秒；
- 相加减超出 int64。

## 5. 实现与测试

实现：

- `contracts/src/coframe_contracts/time.py`
- `contracts/src/coframe_contracts/media.py`

测试覆盖：

- 正常、负值、不可整除；
- 正负半值舍入；
- time_base 非法；
- NaN；
- int64 溢出；
- 首部异常时间戳；
- VFR 帧间隔。

采样达到上限时，cadence 只报告已采样帧数，不把采样数冒充总帧数；总帧数仅在容器声明或完整帧序列可用时记录。

## Phase 02.2

Phase 02.2 以选中视频首个显示帧为相对零点。原始与代理保留有理数时基，整数 tick 用 ticks_to_us 转换。JPEG 选目标时刻已显示的最后一帧，代理按相对时间回到原件。逐帧容差与取样方法见 [ADR-009](../adr/009-derivative-time-and-colour.md)。

## Phase 02.3

剪辑计划的 `start_us/end_us` 相对所选视频流首个显示帧，区间左闭右开。输出使用全局 CFR 帧网格；片段边界按累计计划时间一次性量化，避免逐段独立取整后累加漂移。源帧选择依据真实 PTS，VFR 不使用帧号除以名义帧率。

渲染结果保存请求/实际源边界、源帧号/PTS、时基、计划输出位置、实际输出帧区间和误差。正常样本全局时长目标为一个输出帧以内；请求微秒与实际帧的时间差必须保留，不能声称任意时刻都恰好存在帧。完整规则见[精确渲染文档](exact-render.md)。
