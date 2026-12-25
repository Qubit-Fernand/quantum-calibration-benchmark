# 任务与 Harbor 题包

[项目首页](../README.md) · [模拟器](../simulators/README.md) · [运行与判分](../evaluation/README.md)

所有命令从仓库根目录执行。请先安装[项目依赖](../requirements.txt)。旧版 `benchmarks/` 入口已停用。

| 要生成的题目 | 入口 | 本机输出 | 所需数据 |
| --- | --- | --- | --- |
| [21 道扫描开发题](#扫描开发题) | [generate_sweeps.py](generate_sweeps.py) | `outputs/harbor-dev-v2/` | 公开场景 |
| [1 道 Power Rabi 联调示例](#单比特联调示例) | [prepare_harbor.py](prepare_harbor.py) | `.harbor/trial-*/` | 公开场景 |
| [540 道多比特测试题](#批量生成多比特-harbor-测试题) | [generate.py](generate.py) | `tasks/harbor/` | 公开提示词与配套私有快照 |

## 题面与模板

每个子任务在 `tasks/<类别>/<子任务>/` 下分别存放公开提示词（`prompts/`）和 Harbor 模板（`template/`）。第 1、2、4 类共用[扫描题生成器](generate_sweeps.py)。[独立任务](common/sweep/protocol.md)和[完整校准](resonator/end_to_end/prompts/instruction.md)各有对应的扫描与提交格式。第 3 类沿用两个子任务各自的生成逻辑。

[common/](common/) 提供共享 Docker 环境、测量客户端、服务端、验收入口和组装工具。生成器将题面、实验配置和运行依赖打包为 Harbor 任务。单独导出时使用组装后的目录，模板本身缺少数值依赖。

## 扫描开发题

当前批次 `harbor-dev-v2` 包含 21 道合成闭环实验，每个子任务有三个固定场景。每轮可测 1–128 个点，重复采样也消耗预算。默认最多 8 轮，谐振器宽带发现允许 26 轮、完整校准允许 72 轮。独立评分器从初态重放服务端记录，通过得 1 分。旧版 `outputs/harbor-dev-v1/` 保持原样，重现旧题可使用提交 `ae99991`。比较结果时请同时记录批次与题号。

| 类型 | 题数 | 题面与判分标准 |
| --- | ---: | --- |
| 读出谐振器独立子任务 | 9 | [宽带发现、选择功率、拟合中心和线宽](resonator/README.md) |
| 六路读出谐振器完整校准 | 3 | [在同一芯片上选候选、扫功率、精测并提交校准表](resonator/end_to_end/prompts/instruction.md) |
| 量子比特能谱测量 | 6 | [测量 f₀₁ 和双光子跃迁频率 f₀₂](spectroscopy/README.md) |
| 读出优化 | 3 | [优化振幅与时长，独立复测两态判别准确率](readout/README.md) |

首次运行第一条命令生成题包。已有同名目录时跳过第一条，直接核验和测试。生成器拒绝覆盖已有目录。

```bash
python tasks/generate_sweeps.py
python tasks/generate_sweeps.py --check
python -m pytest -q tests/test_sweeps.py tests/test_resonator_workflow.py
```

题包中包含参考解和独立评分器。下一步可[在 Docker 中试跑六路完整校准](../evaluation/README.md#扫描开发题)。

## 单比特联调示例

[Power Rabi 题面](pulse_calibration/power_rabi/prompts/instruction.md)使用固定种子 821000。运行 `python tasks/prepare_harbor.py` 后，在脚本返回的目录中找到 `rabi-calibration-001/`。静态检查和 Oracle 试跑见 [Harbor 单比特联调示例](../evaluation/README.md#harbor-单比特联调示例)。

## 多比特任务提示词

[多比特提示词集](pulse_calibration/multiqubit_flip/prompts/multiqubit-v1/) 中的每行 JSONL 对应一道题。生成器将两个测试集中的 540 条提示词填入模板，按 `case_id` 匹配私有初态，连同模拟器和评分器组装成 `tasks/harbor/` 下的 540 道可执行任务。单比特 Rabi 联调示例单独生成。

| 多比特集合 | 合成器件 | 任务（episode） | 用途 |
| --- | ---: | ---: | --- |
| train | 720 | 2,160 | 开发和训练场景 |
| dev | 90 | 270 | 开发与调参 |
| test_iid | 90 | 270 | 未见器件的同分布测试 |
| test_ood | 90 | 270 | 分布外测试 |


生成时先按器件划分集合，再为每个器件生成三个关联任务。2,970 条提示词来自 990 个合成器件。公开数据包含初始测量计数、约束和预算，原始评估器私有状态、教师轨迹和训练样本不随仓库分发。正式盲测需另行生成并保管未公开、未用于调参的场景。另见[模拟数据生成与审计](../simulators/README.md#运行示例与数据审计)。

## 批量生成多比特 Harbor 测试题

[生成器](generate.py)将[公共运行环境](common/)和[多比特模板](pulse_calibration/multiqubit_flip/template/)组装成可独立使用的任务。转换限定于 `test_iid` 和 `test_ood`，各 270 道。训练集与开发集不参与转换。

1. 将环境变量 `QCAL_PRIVATE_ROOT` 指向对应的本机原始数据目录。该目录应包含 `sha256.json` 和两个测试集合下各自的 `evaluator_private/cases.jsonl`。
2. 从仓库根目录执行下列命令。首次生成时只要求输出目录 `tasks/harbor/` 为空或不存在。保留 `tasks/pulse_calibration/` 和 `tasks/common/`。已有任务时只运行第二条命令即可重新核验。

```bash
python tasks/generate.py --private-root "$QCAL_PRIVATE_ROOT"
python tasks/generate.py --private-root "$QCAL_PRIVATE_ROOT" --check
```

生成前，脚本校验数据文件摘要，按 `case_id` 配对，并逐条比较从快照恢复的初始提示与公开提示。目录按原始 JSONL 行号命名，分别为 `tasks/harbor/multiqubit-iid-0001/` 至 `0270/` 和 `tasks/harbor/multiqubit-ood-0001/` 至 `0270/`。`tasks/harbor/manifest.jsonl` 记录任务名、集合与原始编号的对应关系。检查全部任务格式可运行以下命令。

```bash
uvx --python 3.12 --from harbor==0.31.0 harbor lint --select ALL tasks/harbor/multiqubit-*
```

**数据边界**　每题的 `environment/simulator/private_case.json` 和 `tests/private_case.json` 只包含本题编号和初始快照。Agent 通过回环测量服务查看公开状态并提交动作。独立评分器重放本题动作，拒绝跨题记录。生成目录、据此构建的镜像及其构建缓存均按私有数据处理，不要推送到公共仓库或公共镜像库。共享时仅分发模板、生成脚本和公开题库。平台导入前需确认容器执行用户、文件权限和受保护的记录传递方式。

[多比特判分](../evaluation/README.md#多比特判分) · [离线转换为 Agent Eval 数据集](../evaluation/README.md#离线转换为-agent-eval-数据集)

## 新增扫描子任务

1. 参照 [f₀₁](spectroscopy/f01/) 创建 `<类别>/<子任务>/prompts/instruction.md` 和 `template/scan.json`，写明扫描变量、单位、预算和提交格式。公开配置只放 Agent 可见的信息。
2. 在 `simulators/<类别>/` 实现器件、测量与验收逻辑，例如[能谱模型](../simulators/spectroscopy/model.py)。多阶段实验还要定义阶段之间共享的状态和测量证据。
3. 在[扫描题生成器](generate_sweeps.py)的 `GROUPS` 注册子任务，检查 `cases()` 的参数生成与 `package()` 的依赖打包。若题目或验收标准发生变化，使用新的批次目录以便复现旧结果。
4. 更新[参考策略](../evaluation/sweep_baseline.py)与[集成测试](../tests/test_sweeps.py)，检查正常提交、预算超限和记录重放。同步更新类别说明与[首页题量](../README.md#任务类别与进度)。
