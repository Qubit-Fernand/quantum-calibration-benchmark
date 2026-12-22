# 本地运行输出

此目录保存运行后产生的文件。Git 默认只跟踪本说明，避免发布日志、模型轨迹、评估器私有状态和历史快照。

| 路径 | 内容 |
| --- | --- |
| `one-eval/` | [离线转换器](../adapters/one_eval/)生成的数据集 ZIP、独立评分器 ZIP 和校验报告 |
| `harbor/<trial>/` | [Oracle 试跑脚本](../scripts/run_harbor_oracle.sh)生成的 Harbor 运行日志、验收指标与分数 |
| `rabi-demo/` | [单比特示例](../simulators/singlequbit_rabi/rabi_demo.py)默认生成的模拟轨迹、案例和汇总 |

公开题库见 [datasets/](../datasets/README.md)。合成场景的测试结果只适用于相应的协议和数据版本。
