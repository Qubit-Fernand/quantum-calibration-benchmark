# 量子比特能谱测量

第 2 类 · 6 道合成开发题 · [模拟器](../../simulators/spectroscopy/model.py)

通过扫描量子比特的驱动频率，并观察谐振器的读出响应，估计跃迁频率。题面需要明确扫频轴表示驱动频率，提交值表示对应的跃迁频率。

激发响应采用缓变背景和单个洛伦兹峰，用二项抽样模拟有限测量次数。每组的 001、002、003 题每点分别使用 512、192、64 次测量，峰位和线宽也随题变化。

| 子任务 | 题量 | 每题最多测量点数 | 通过条件 | 扫描配置 |
| --- | ---: | ---: | --- | --- |
| [0 → 1 跃迁](f01/prompts/instruction.md) | 3 | 180 | 估计 f₀₁，绝对误差 ≤ 0.5 MHz。 | [范围与预算](f01/template/scan.json) |
| [0 → 2 双光子跃迁](f02/prompts/instruction.md) | 3 | 180 | 从驱动谱峰推算完整的 f₀₂，绝对误差 ≤ 1 MHz。直接提交峰位会判错。 | [范围与预算](f02/template/scan.json) |

[生成题包](../README.md#扫描开发题) · [运行与判分](../../evaluation/README.md#扫描开发题) · [公共实验接口](../common/sweep/protocol.md) · [评分与重放](../../simulators/common/sweep.py) · [参考策略](../../evaluation/sweep_baseline.py)
