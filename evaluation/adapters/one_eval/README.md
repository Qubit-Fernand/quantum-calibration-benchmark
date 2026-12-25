# 从 Harbor 离线导出 Agent Eval 数据集

在仓库根目录使用 Python 3.11 和 [项目依赖](../../../requirements.txt)。先按[生成说明](../../../tasks/README.md#批量生成多比特-harbor-测试题)准备 `tasks/harbor/`。以下两条命令都只在本机运行，无需密钥、网络或 `ec`。

```bash
python evaluation/adapters/one_eval/convert_tasks.py
python evaluation/adapters/one_eval/validate_package.py
```

## 输出和复核

默认写入 Git 忽略的 `outputs/one-eval/`。重复运行会校验并复用已有输出。源文件或配置变化后，用新的 `--output-name one-eval-v2` 导出，校验时也传同一个目录名。

| 文件 | 内容 |
| --- | --- |
| `qcal-multiqubit-v1.zip` | ZIP 根目录下 540 个任务，`test_iid`、`test_ood` 各 270 个 |
| `qcal-multiqubit-v1-scorer.zip` | 独立评分入口、原 Harbor 重放逻辑、模拟器和固定版本依赖 |
| `report.json` | 数量、转换参数、文件大小和两个 ZIP 的 SHA-256 |

转换器按公开 JSONL 行号与 `tasks/harbor/manifest.jsonl` 对齐，要求每题的 Harbor 配置和题面与模板、公开数据完全一致。每题只导出以下五个文件。校验器逐个检查归档成员、内容及 TOML 配置，遇到多余文件、重复成员或内容差异会报错。

- `task.toml` 保留任务名、类别、标签和 7200 / 120 秒时限，增加 split 标签、沙箱、产物、默认评分器和通过阈值。
- `instruction.md` 与原题逐字节相同。
- `expected.json` 只含公开的 `case_id`，用于匹配题目、受保护的初态及动作记录。
- `tests/test.sh` 和 `tests/verify.py` 供本地或受信任的独立验证环境调用。平台使用已注册的代码评分器时无须执行这两个文件。

导出过程不遍历原任务目录，不读取任何私有快照。不要直接压缩原 `tasks/harbor/` 或将其用作平台附件。转换阶段不要执行 `ec dataset import --dry-run`，该命令也会发送文件。

## 平台接入前需确认

`--sandbox-image qcal`、`--scorer-slug qcal-multiqubit-v1` 和 `--max-turns 200` 是当前转换默认值。正式接入时按实际注册名与轮次限制重新导出。平台轮次与模拟器内部最多 6 次实验决策分别计数。

1. 沙箱模板需提供原测量服务和 `/app/measurement.py`，保留非 root Agent、隔离权限和禁网设置。受信任的启动器按题注入对应的模拟器初态。镜像和初态均未打包。
2. 试次结束时由受信任的服务将 `/private/record.json` 导出至评分端的 `context["artifacts_dir"]/output/record.json`。必须确保 Agent 无法写入、替换或重用此记录。若平台只能收集 Agent 可写的文件，应先改用受保护的传递方式。仅校验题号无法证明记录来源。
3. 在独立评分环境加载评分器包的 `scorer.py`，入口为 `score(output, expected, context)`。由运行器将 `QCAL_PRIVATE_CASE` 指向本题只读快照，本机可对应 `tasks/harbor/<任务名>/tests/private_case.json`。评分器忽略 Agent 自述，独立重放记录，返回二元得分和原验收指标。缺失记录、错配快照或串题按运行错误处理。
4. 若使用脚本入口，额外设置 `QCAL_SCORER_DIR` 为解压后的评分器目录、`QCAL_ARTIFACTS_DIR` 为产物根目录、`QCAL_LOG_DIR` 为本次独立日志目录，然后在解压后的任务目录执行 `sh tests/test.sh`。每次试次都使用新的目录。

`python -m pytest -q tests/test_one_eval.py` 使用合成样例测试转换、归档和独立重放，不在测试集上运行策略。本地校验不涵盖平台解析、沙箱启动或平台端的权限隔离。
