# 派生预览的色彩边界

明确 SDR 来源执行常规缩放和 JPEG/H.264 编码。7 个真实样本中 3 个明确 BT.709，其余 4 个保留 UNKNOWN。实测 7 个代理的 primaries、transfer、matrix 与对应源信令相同。UNKNOWN 的预览依赖解码器对缺失属性的解释，色彩保真未经标定。JPEG 用于浏览，不能作为调色参考。

锁定构建实查支持 colorspace、tonemap、zscale。当前未验证 HDR 映射算法的峰值亮度、色域、显示设备和画质，PQ、HLG 与识别出的复杂 HDR 元数据返回 HDR_DERIVATIVE_UNSUPPORTED。宽色域 BT.2020 或超过 8 bit 的其他输入返回 WIDE_GAMUT_PREVIEW_UNSUPPORTED。测试用 FFprobe 确认合成 PQ 标签后，验证两类派生均被拒绝。真实手机 HDR 覆盖继续为 NOT_COVERED。

