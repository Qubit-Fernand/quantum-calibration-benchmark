# 读出谐振器校准

第 1 类在 `harbor-dev-v2` 中有 12 道合成开发题。三个独立子任务各 3 题，另有 3 道[完整校准题](end_to_end/prompts/instruction.md)。每道完整题使用一块固定的六路模拟芯片，三步共享器件、候选、测量历史与预算。

| 子任务 | 每题上限（点 / 轮） | 通过条件 | 配置 |
| --- | ---: | --- | --- |
| [宽带发现](discovery/prompts/instruction.md) | 3000 / 26 | 7220–7820 MHz 内找全六路共振，逐路中心误差 ≤ 0.5 MHz | [扫描范围](discovery/template/scan.json) |
| [选择功率](punchout/prompts/instruction.md) | 840 / 8 | 单路二维扫频扫功率，选出相对 −44 dBm 频移绝对值 ≤ 0.10 MHz 的最高档 | [功率网格](punchout/template/scan.json) |
| [精测频谱](fitting/prompts/instruction.md) | 200 / 8 | 在 −38 dBm 下精测，中心误差 ≤ 0.05 MHz，线宽相对误差 ≤ 12% | [固定功率](fitting/template/scan.json) |
| [完整校准](end_to_end/prompts/instruction.md) | 7600 / 72 | 六路各自选功率、精测、提交三列校准表。逐路核验结果和采样证据，全部通过得 1 分 | [共享预算](end_to_end/template/scan.json) |

## 与报告的对应关系

参照 MIT 与 OpenAI 的 *Case Study: Agentic Calibration of Superconducting Qubits* 第 4–6 页，尤其是图 4A–C。这里复现任务流程，使用合成信号。中心、线宽、噪声、预算、功率准则和验收阈值是本项目设定。报告未规定这些数值门槛。

- **4A 宽带发现**　[模拟器](../../simulators/resonator/model.py)返回复透射系数的 I、Q 两个分量。馈线损耗、驻波和相位旋转叠加在六个窄共振上。可先去除缓变背景再找局部凹口。
- **4B 局部功率扫描**　用平滑的功率依赖函数模拟频移与展宽。完整题 001 的六路均向低频移动，与报告示例方向一致。002、003 混合两种方向，不预先告知 Agent。单路功率题只需输出功率。
- **4C 精扫与保存**　精扫在同一模型上降低噪声标准差至普通扫描的四分之一。用复响应的谐振项拟合中心与线宽 κ/(2π)，两者单位均为 MHz。完整题由 Agent 确定各路的精扫窗口和工作功率。通过验收后，评分器将六行 [中心频率 MHz, 功率 dBm, 线宽 MHz] 写入 `metrics.json` 的 `calibration_table`。

## 完整题如何判分

[流程控制与逐路验收](../../simulators/resonator/workflow.py)只根据公开扫描范围和已提交的候选限制动作，不在测量阶段告知命中情况。可补扫并重新报送候选。重放时按频率升序对应六路，检查每一路的候选、功率、精测结果和证据。

每个候选须有附近的宽扫记录。功率扫描至少覆盖参考档、提交档和一个更高档，每档在该档共振中心 ±1 MHz 内测量至少 5 个不同频率并覆盖两侧。满足功率扫描要求之后，须在提交功率下精扫，中心 ±1 MHz 内至少有 15 个不同频率且覆盖两侧。提前精扫、测错功率或猜中参数却没有测量证据均不能通过。有效提交在 `metrics.json` 中给出各路诊断 `channels` 和合格路数 `calibrated`。

本任务用简化的复传输模型模拟一条共享馈线，没有模拟完整的芯片哈密顿量、仪器控制或测量数据库。生成器公开、场景固定，适合开发联调。完整题目前停在校准表保存，尚未将该表传给后续量子比特实验。

[生成题包](../README.md#扫描开发题) · [运行与判分](../../evaluation/README.md#扫描开发题) · [独立任务接口](../common/sweep/protocol.md) · [完整题接口](end_to_end/prompts/instruction.md) · [参考策略](../../evaluation/resonator_baseline.py) · [流程测试](../../tests/test_resonator_workflow.py)
