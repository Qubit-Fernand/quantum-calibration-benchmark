# 读出谐振器校准

第 1 类 · 9 道合成开发题 · [模拟器](../../simulators/resonator/model.py)

先在宽频段内找出共振，再选择读出功率，最后在选定功率下精测中心频率和线宽。这里选择初始工作点。[读出优化](../readout/README.md)另行考察能否区分量子比特的两个状态。

传输幅度用洛伦兹凹口近似。每组的 001、002、003 题分别叠加标准差为 0.003、0.009、0.018 的高斯噪声，同时改变器件参数。三个子任务独立出题，不沿用上一题的提交。

| 子任务 | 题量 | 每题最多测量点数 | 通过条件 | 扫描配置 |
| --- | ---: | ---: | --- | --- |
| [寻找谐振器](discovery/prompts/instruction.md) | 3 | 480 | 6000–6600 MHz 内六个共振中心，排序匹配后每项误差 ≤ 1 MHz。 | [范围与预算](discovery/template/scan.json) |
| [初选读出功率](punchout/prompts/instruction.md) | 3 | 420 | 对单个谐振器选一档功率。以 −40 dBm 为参考，选中中心偏移 ≤ 0.5 MHz 的最高允许功率。 | [范围与预算](punchout/template/scan.json) |
| [精测谐振器频谱](fitting/prompts/instruction.md) | 3 | 200 | 中心频率误差 ≤ 0.15 MHz，半深全宽相对误差 ≤ 12%。 | [范围与预算](fitting/template/scan.json) |

[生成与运行](../../README.md#扫描开发题) · [公共实验接口](../common/sweep/protocol.md) · [评分与重放](../../simulators/common/sweep.py) · [参考策略](../../evaluation/sweep_baseline.py)
