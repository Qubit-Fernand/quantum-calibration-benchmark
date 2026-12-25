# 模拟器与实验模型

[项目首页](../README.md) · [生成题包](../tasks/README.md) · [运行与判分](../evaluation/README.md)

模拟器接收 Agent 选择的实验参数，按合成器件的状态和采样噪声返回观测。要查看某道题允许的操作、测量预算和通过阈值，请点下表中的任务名称。

## 扫描实验

| 任务 | 扫描变量与观测 | 模型假设 |
| --- | --- | --- |
| [读出谐振器校准](../tasks/resonator/README.md) | 扫探测频率和功率，记录复透射信号的 I、Q 分量 | [复传输模型](resonator/model.py)将窄共振叠加在带有损耗、驻波和相位旋转的背景上，功率会改变中心频率和线宽 |
| [量子比特能谱测量](../tasks/spectroscopy/README.md) | 扫驱动频率，观察激发响应 | [单峰模型](spectroscopy/model.py)用缓变背景与洛伦兹峰给出激发概率，再做二项抽样。双光子题的 f₀₂ 等于驱动谱峰频率的两倍 |
| [读出优化](../tasks/readout/README.md) | 改变读出振幅和时长，分别测量 0 态与 1 态的正确判别比例 | [二维响应面](readout/model.py)固定判别器，用独立随机流复测提交的设置 |

三类实验共用[扫描与重放逻辑](common/sweep.py)。[六路完整校准](resonator/workflow.py)在同一块模拟芯片上依次记录候选频率、功率扫描和精测证据。这里的芯片模型只描述共享馈线的响应，未模拟完整芯片哈密顿量。最终校准表保存在评分结果中，后续能谱题仍独立运行。

## 驱动脉冲校准

- [单比特 Power Rabi](singlequbit_rabi/rabi_env.py) 固定驱动频率、波形和时长，根据振幅扫描结果估计 π 脉冲振幅。当前没有单独验收 π/2 脉冲的题目。可结合 [Rabi 教学图](../docs/figures/README.md)、[绘图脚本](../docs/plot_rabi_explainer.py)和[交互实验台](../docs/interactive/README.md)查看扫描与拟合过程。
- [多比特密度矩阵模拟器](multiqubit/simulator.py)和[闭环环境](multiqubit/environment.py)使用固定时长方波，模拟驱动串扰、残余 ZZ 耦合、失谐、弛豫、退相干和独立读出误差。目标比特从零态翻转，旁观比特保持指定初态。

多比特任务按测得目标联合状态的概率验收。该指标只描述指定初态下的翻转与保持，不能推断完整门保真度或纠缠门校准效果。分布外测试同时改变失谐、串扰和部分拓扑，无法把差异归因于单一因素。模型未纳入漂移、泄漏、非马尔可夫噪声和相关读出误差，参数未经真机标定。

## 运行示例与数据审计

在仓库根目录安装[依赖](../requirements.txt)后，可直接运行[单比特示例](singlequbit_rabi/rabi_demo.py)，或用[生成器](multiqubit/build_dataset.py)为四个集合各生成一组器件，再用[审计脚本](multiqubit/audit_dataset.py)检查。每次生成请指定新的输出目录。

```bash
python -m simulators.singlequbit_rabi.rabi_demo run --output outputs/rabi-demo
python -m simulators.multiqubit.build_dataset --groups 1 1 1 1 --output outputs/multiqubit-smoke
python -m simulators.multiqubit.audit_dataset outputs/multiqubit-smoke
```

`simulators.multiqubit.build_dataset` 可生成完整的模拟数据及本地评估器状态。它还可生成教师示范，因此生成的内容不都属于评测集。精确恢复这 540 道题需要配套的原始私有快照。自行生成新数据时应保留版本、随机种子和私有状态。生成的测试环境一旦公开或用于调参，就不再是严格盲测。

## 数据来源

多比特任务取自 2026-11-03 的 `multiqubit-calibration-v1` 首批数据，代码保留对应生成器和环境实现。单比特环境取自原项目 Rabi 开发评测。数据生成、独立验收与评估指标各有局限，应按任务分别报告，不混用验收阈值。 公开提示与数据划分见[多比特任务提示词](../tasks/README.md#多比特任务提示词)。
