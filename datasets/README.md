# 评测输入数据

[multiqubit-v1](multiqubit-v1/) 包含 990 个合成器件上的 2,970 个任务。每行 JSON 描述一个任务的初始状态，字段包括任务编号 `case_id`、初始消息 `prompt` 和环境版本 `environment_version`。初始消息中的测量计数来自模拟器的初扫。此目录不含模型提交、得分或通过率。

| 集合 | 合成器件 | 任务 | 用途 |
| --- | ---: | ---: | --- |
| [train](multiqubit-v1/train/benchmark.jsonl) | 720 | 2,160 | 训练和开发 |
| [dev](multiqubit-v1/dev/benchmark.jsonl) | 90 | 270 | 调参与开发评估 |
| [test_iid](multiqubit-v1/test_iid/benchmark.jsonl) | 90 | 270 | 未见器件的同分布测试 |
| [test_ood](multiqubit-v1/test_ood/benchmark.jsonl) | 90 | 270 | 分布外测试 |

同一器件的三个任务放在同一个集合中。公开文件只提供初始观测，无法直接恢复原始闭环环境。需要完整模拟器状态时，可用[数据生成器](../simulators/multiqubit/build_dataset.py)生成新数据，再用[审计脚本](../simulators/multiqubit/audit_dataset.py)检查。生成内容包含评估器私有状态，请在本机单独保存。

配有原始私有状态时，可使用 [Harbor 生成器](../scripts/generate_harbor_tasks.py)逐题转换两个测试集合。生成的 540 个任务保存在本机 `tasks/` 下，含评估器私有状态，请勿公开。详见[仓库运行说明](../README.md)。
