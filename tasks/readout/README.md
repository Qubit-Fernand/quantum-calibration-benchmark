# 读出优化

第 4 类 · 3 道合成开发题 · [模拟器](../../simulators/readout/model.py)

在已给定读出频率的条件下，分别制备 0 态和 1 态，寻找能让两组测量结果更容易区分的读出设置。[读出谐振器校准](../resonator/README.md)中的初始功率选择单独评测。

固定二元判别器，用简化的二维响应面模拟判别准确率。001、002、003 题在每个候选设置下分别对每个状态测量 512、192、64 次。评分器使用独立随机流复测。

| 子任务 | 题量 | 每题最多测量点数 | 通过条件 | 扫描配置 |
| --- | ---: | ---: | --- | --- |
| [振幅和时长联合优化](optimization/prompts/instruction.md) | 3 | 110 | 提交归一化振幅和时长（ns），独立验收各态 4096 次，两态平均正确率 ≥ 94.5%。 | [范围与预算](optimization/template/scan.json) |

[生成题包](../README.md#扫描开发题) · [运行与判分](../../evaluation/README.md#扫描开发题) · [公共实验接口](../common/sweep/protocol.md) · [评分与重放](../../simulators/common/sweep.py) · [参考策略](../../evaluation/sweep_baseline.py)
