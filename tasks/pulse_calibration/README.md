# 驱动脉冲校准

第 3 类已有两个可运行的子任务。单比特任务校准 π 脉冲振幅，多比特任务考察串扰下的目标翻转与旁观态保持。当前没有单独验收 π/2 脉冲的题目。

| 子任务 | 提示词 | Harbor 模板 | 生成逻辑 | 模拟器 |
| --- | --- | --- | --- | --- |
| 单比特 Power Rabi | [固定题面](power_rabi/prompts/instruction.md) | [模板](power_rabi/template/) | [单题组装](power_rabi/generate.py) | [单比特模拟器](../../simulators/singlequbit_rabi/) |
| 多比特翻转 | [2,970 条提示词及划分](multiqubit_flip/prompts/README.md) | [模板](multiqubit_flip/template/) | [批量组装](multiqubit_flip/generate.py) | [多比特模拟器](../../simulators/multiqubit/) |

## 单比特 Power Rabi

固定驱动频率、波形和时长。Agent 根据初扫决定是否补测，最终提交 π 脉冲振幅或请求人工复核。[评分器](power_rabi/template/tests/verify.py)重放动作并核验结果。当前使用固定种子的公开联调示例，独立于下方的批量测试集。

在仓库根目录运行 `python tasks/prepare_harbor.py`。脚本把固定题面作为 Harbor 的 `instruction.md`，与模板、[参考策略](power_rabi/template/solution/solve.sh)和共享环境一起组装到 `.harbor/` 下。详见[静态检查与 Oracle 试跑](../../evaluation/README.md#harbor-单比特联调示例)。

## 多比特翻转

Agent 需要翻转指定比特，同时保持旁观比特的指定初态。[评分器](multiqubit_flip/template/tests/verify.py)分别验收校准提交和转人工决策。

批量生成器将每道题的公开提示词填入[题面模板](multiqubit_flip/template/instruction.md)，按 `case_id` 匹配私有初态。仅转换 `test_iid` 和 `test_ood` 各 270 道题。生成后的 `tasks/harbor/` 含私有状态，仅在本机保存。

已有题包时，在仓库根目录运行 `python tasks/generate.py --private-root "$QCAL_PRIVATE_ROOT" --check` 核对内容。首次生成和数据准备见[出题说明](../README.md#批量生成多比特-harbor-测试题)。

两类任务共用 [Harbor 环境和组装工具](../common/)。[one-eval 适配器](../../evaluation/adapters/one_eval/README.md)目前只转换多比特任务。
