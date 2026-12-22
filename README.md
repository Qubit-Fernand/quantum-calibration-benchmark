# Quantum Calibration Benchmark

用于研究量子校准 Agent 的合成闭环评测环境与任务数据。当前覆盖单比特 Rabi 振幅校准，以及 1–3 比特系统中考虑串扰和噪声的局部布居翻转任务。所有场景为模拟数据，不是真机结果。

## 内容

- `benchmarks/rabi_env.py`：单比特 Rabi 场景、动作和验收逻辑；`rabi/` 包含其数值分析依赖。
- `multiqubit/`：密度矩阵模拟器、闭环环境、数据生成与检查代码。
- `data/multiqubit-v1/`：首批合成任务的公开初始观测，按器件划分。
- `benchmarks/figures/` 与 `benchmarks/interactive/`：Rabi 教学图与交互演示。

| 多比特集合 | 合成器件 | 任务（episode） | 用途 |
| --- | ---: | ---: | --- |
| train | 720 | 2,160 | 开发和训练场景 |
| dev | 90 | 270 | 开发与调参 |
| test_iid | 90 | 270 | 未见器件的同分布测试 |
| test_ood | 90 | 270 | 分布外测试 |

每个器件生成三个关联任务；2,970 个任务不等于 2,970 个独立器件。测试文件只含公开初始任务；原有评估器私有状态、教师轨迹和训练样本不在公开仓库。数据与生成程序已公开，不能作为严格保密的盲测；正式盲测需另行生成并保管不公开的场景。

## 任务与局限

多比特任务要求目标比特从零态翻转，同时保持旁观比特的指定初态。模拟包括驱动串扰、残余 ZZ 耦合、失谐、弛豫、退相干和独立读出误差；测试集的分布外条件联合改变失谐、串扰和部分拓扑，不能将表现差异归因于单一因素。该任务不是纠缠门校准，联合成功概率也不是完整门保真度。控制脉冲为固定时长方波，未包括漂移、泄漏、非马尔可夫噪声或相关读出误差；参数未由真机标定。

生成数据先按器件分组，避免关联任务跨集合。公开提示包含测量计数、约束和预算，不包含显式的模拟真值。原始测试集未运行模型策略；单比特开发基线也不构成多比特测试结果。

## 使用与验证

依赖 Python、NumPy、SciPy；运行测试还需要 pytest。项目目录下运行：

```bash
python -m pytest -q multiqubit/test_multiqubit.py benchmarks/test_benchmark.py
```

`multiqubit.build_dataset` 可生成完整的模拟数据及本地评估器状态；它还可生成教师示范，因此生成的内容不都属于评测集。公开数据只是原始数据中的初始任务子集，不附私有状态，不能直接恢复原始 540 个测试环境；如需完整闭环复现，应在本地重新生成数据并记录版本与随机种子。生成的测试环境一旦公开或用于调参，就不再是严格盲测。

## Harbor 单题试配

[首题题面](tasks/rabi-calibration-001/instruction.md)采用单比特 Power Rabi 初扫覆盖不足的合成开发场景。固定种子 821000，供联调使用，场景和实现均公开。不要把这道题的参考解通过率当作模型评测结果。

- [任务参数](tasks/rabi-calibration-001/task.toml)按 Harbor 0.31.0 的 schema 1.4 编写。暂定 Agent 时限 2 小时、2 CPU、4 GiB 内存、10 GiB 磁盘、无 GPU，独立验收时限 120 秒。模拟仪器时间和 shots 由测量服务另行计量。
- [主环境](tasks/rabi-calibration-001/environment/docker-compose.yaml)将客户端与模拟器放在 Docker 内部网络。Agent 只能通过客户端读取公开状态、补测、提交或转人工。模拟器复用 `benchmarks/rabi_env.py`，一次提交即锁定，私有记录保存在每次试跑独享的 Docker 卷中。
- [验收环境](tasks/rabi-calibration-001/tests/docker-compose.yaml)只读挂载同一卷。[判分脚本](tasks/rabi-calibration-001/tests/verify.py)复用提交时的独立验证结果，要求 8 个验证块通过且相对误差 ≤ 2%。分数写入 `/logs/verifier/reward.txt`，诊断写入同目录的 `metrics.json`。未提交或非法动作得 0 分，私有记录缺失或损坏会报错。

### 本机检查与运行

在仓库根目录执行以下命令，可在没有 Docker 引擎时用回环 HTTP 测试客户端、模拟器、参考策略和验收脚本。依赖见 `requirements.txt`。

```bash
python -m pytest -q scripts/test_harbor.py
```

[准备脚本](scripts/prepare_harbor.py)将任务模板和必要的数值源码组装到独立的 `.harbor/trial-*/rabi-calibration-001/` 中。源码只复制到模拟器和 Oracle 目录。**单独导出时使用组装后的目录**，直接复制 `tasks/` 会缺少数值依赖。以下静态检查需要 uv 和 Docker Compose。

```bash
run=$(python scripts/prepare_harbor.py)
uvx --python 3.12 --from harbor==0.31.0 harbor lint --select ALL "$run/rabi-calibration-001"
```

在可运行 Linux 容器的 Docker 主机上，执行以下入口即可准备新目录、创建独立卷并启动一次 Harbor Oracle 试跑。脚本调用已有的 `script_policy`，不调用模型。

```bash
./scripts/run_harbor_oracle.sh
```

每次调用会保留试跑目录、`logs/` 和私有卷，卷名记在 `volume.txt`。自行调度时每个 trial 必须创建新的 Docker 卷，并将卷名作为宿主进程变量 `QCAL_VOLUME` 传给 Harbor。模拟器拒绝复用已有记录的卷。不要把私有卷或试跑日志随任务分发。

### 接入平台前待确认

1. 数据集是否可直接导入组装后的 Harbor 目录，以及平台支持的 schema 版本。
2. 沙箱是否支持 Compose 多容器、服务名解析和内部网络。若只允许单容器，可将模拟器独立部署后配置客户端的 `QCAL_URL`。
3. 镜像架构、仓库、拉取方式及资源限额。当前从 Dockerfile 构建，基础镜像固定为多架构清单。接入远端模型还需配置受控出口，当前内部网络仅供本地参考策略联调。
4. 能否启动独立验收器并按 trial 传递只读私有记录。跨主机部署需要平台提供等效的隔离存储。

## 本地来源与维护

多比特任务取自 2026-11-03 的 `multiqubit-calibration-v1` 首批数据，代码保留对应生成器和环境实现。单比特环境取自原项目 Rabi 开发评测。数据生成、独立验收与评估指标各有局限，应按任务分别报告，不混用验收阈值。
