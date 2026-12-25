# Quantum Calibration Benchmark

本项目用合成实验评测量子校准 Agent。Agent 根据每轮测量结果决定下一步扫哪些参数，在预算内提交校准结果或按题目要求请求人工复核。独立评分器重放实验记录，检查测量证据和提交结果。
tergite-chipcal 引擎
同事需求：理解 simulator，哪些任务为何 llm 表现不加多生成投喂提升，第二种是 扩展到其他校准任务场景编写类似引擎。

## 任务类别与进度

| 类别 | Agent 需要完成的实验 | 当前题量 |
| --- | --- | --- |
| 1 · [读出谐振器校准](tasks/resonator/README.md) | 从宽带频谱找出六个共振凹口，选读出功率，拟合中心频率和线宽 | 9 道独立开发题 + 3 道[六路完整校准题](tasks/resonator/end_to_end/prompts/instruction.md) |
| 2 · [量子比特能谱测量](tasks/spectroscopy/README.md) | 通过扫频测量 f₀₁ 和双光子跃迁频率 f₀₂ | 6 道开发题 |
| 3 · [驱动脉冲校准](tasks/pulse_calibration/README.md) | 用 Power Rabi 校准单比特 π 脉冲，或在串扰下翻转目标比特并保持旁观态 | 1 道单比特联调示例 + 540 道多比特测试题 |
| 4 · [读出优化](tasks/readout/README.md) | 联合选择读出振幅和时长，提高 0 态与 1 态的判别准确率 | 3 道开发题 |

第 1、2、4 类合计 **21 道公开开发题**。第 3 类的 **540 道测试题**分为同分布和分布外各 270 道，复现需要配套的私有快照。开发题和联调示例均不计入正式成绩。

## 仓库目录

| 目录 | 用途 |
| --- | --- |
| [simulators/](simulators/README.md) | 了解各实验的物理模型、观测量和局限，运行模拟示例 |
| [tasks/](tasks/README.md) | 查看题面与模板、数据划分，生成和核验 Harbor 题包 |
| [evaluation/](evaluation/README.md) | 试跑参考策略、核对判分、复现开发集基线和接入评测平台 |
| [tests/](tests/) | 检查 Harbor、one-eval 和开发集验收流程 |
| [outputs/](evaluation/README.md#本地运行输出) | 本地题包、运行日志和平台导出文件，整个目录由 Git 忽略 |
| [results/](results/leaderboard.md) | 排行榜和各模型的正式成绩 |
| [docs/](docs/) | 技术报告、平台接入指南、[Rabi 教学图](docs/figures/README.md)和[交互实验台](docs/interactive/README.md) |

## 快速开始

从仓库根目录运行以下命令，即可生成并核验 21 道开发题，再用本机测量服务测试参考策略与评分器。已有题包会直接核验。此流程无需 Docker、模型密钥或私有快照。

```bash
python -m pip install -r requirements.txt
if [ ! -d outputs/harbor-dev-v2 ]; then
    python tasks/generate_sweeps.py
fi
python tasks/generate_sweeps.py --check
python -m pytest -q tests/test_sweeps.py tests/test_resonator_workflow.py
```

接下来可以[用 Harbor 试跑一道完整校准题](evaluation/README.md#扫描开发题)，或查看[多比特测试题的生成条件](tasks/README.md#批量生成多比特-harbor-测试题)。

## 评测成绩

[排行榜](results/leaderboard.md)分别列出校准成功率和正确转人工率。[hy4](results/hy4/) 和 [hy4-sft](results/hy4-sft/) 均待评测。指标定义见[多比特判分](evaluation/README.md#多比特判分)。

## 参考资料

[MIT × OpenAI 技术报告](docs/case-study-agentic-calibration-of-superconducting-qubits.pdf)的图 4A–C 展示了读出谐振器校准流程。可对照[报告精读](docs/技术报告精读.md)和[本项目的实现说明](tasks/resonator/README.md#与报告的对应关系)阅读。合成参数、测量预算和通过阈值由本项目设定。
