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

仓库按 Harbor 标准定义 Task。平台通过适配接入 Harbor 任务，导入时只需对格式做少量转换，Task 定义保持不变。平台支持独立评分。

当前使用一个任务沙箱运行 Agent 和测量服务，结束后再启动独立评分环境。任务无需自定义 Compose 文件或共享 Docker 卷。

- [任务参数](tasks/rabi-calibration-001/task.toml)按 Harbor 0.31.0 的 schema 1.4 编写。Agent 时限 2 小时，独立评分时限 120 秒。模拟仪器时间和 shots 由实验协议另行计量。
- [任务镜像](tasks/rabi-calibration-001/environment/Dockerfile)与[评分镜像](tasks/rabi-calibration-001/tests/Dockerfile)均基于固定摘要的 `python:3.11-slim-bookworm`，安装相同版本的 NumPy 和 SciPy。基础镜像在 Dockerfile 的 `FROM` 声明。`task.toml` 中的 `docker_image` 适合指向已构建的完整任务镜像，直接填入裸 Python 镜像会缺少客户端和启动配置。
- [测量服务](tasks/rabi-calibration-001/environment/simulator/server.py)随任务镜像的 `ENTRYPOINT` 启动，监听 `127.0.0.1:8000`。服务以 `qcal` 用户运行，Agent 以 `agent` 用户操作 `/app/measurement.py`。模拟器源码和记录目录由 Linux 权限隔离。首次提交或转人工即锁定，非法动作立即终止。
- Harbor 通过 `artifacts` 把 `/private/record.json` 交给[独立评分器](tasks/rabi-calibration-001/tests/verify.py)。该文件只记录动作、状态和非法动作原因。评分器用同一固定合成场景重放搜索动作，复核预算和证据，对合格提交执行一次 8 块独立验收。通过验收且相对误差 ≤ 2% 得 1 分。未提交或非法动作得 0 分，记录缺失或不一致会报错。结果写入 `/logs/verifier/reward.txt` 和 `metrics.json`。

### 本机检查与运行

在仓库根目录执行以下命令，可在没有 Docker 引擎时用回环 HTTP 测试客户端、模拟器、参考策略和验收脚本。依赖见 `requirements.txt`。

```bash
python -m pytest -q scripts/test_harbor.py
```

[准备脚本](scripts/prepare_harbor.py)将任务模板和必要的数值源码组装到独立的 `.harbor/trial-*/rabi-calibration-001/` 中。模拟器、评分器和 Oracle 复用同一套数值源码。场景参数只打包进模拟器与评分器。**单独导出时使用组装后的目录**，直接复制 `tasks/` 会缺少数值依赖。以下静态检查需要 uv 和 Docker Compose。

```bash
run=$(python scripts/prepare_harbor.py)
uvx --python 3.12 --from harbor==0.31.0 harbor lint --select ALL "$run/rabi-calibration-001"
```

在可运行 Linux 容器的 Docker 主机上，执行以下入口即可准备新目录并启动一次 Harbor Oracle 试跑。脚本调用已有的 `script_policy`，不调用模型。

```bash
./scripts/run_harbor_oracle.sh
```

每次调用都会保留新的试跑目录和 `logs/`。准备脚本生成的是标准 Harbor 任务。接入平台时，以组装好的题目目录作为格式转换的输入，排除试跑日志。

### 平台联调边界

- 平台需要保留任务镜像的启动入口，按 `agent.user` 运行 Agent，并能让 Harbor 采集受保护的记录文件。若以 root 运行 Agent，同一沙箱内的文件权限无法保护场景参数。当前公开开发题仅供联调。
- 当前参考策略通过本机回环接口完成任务，`network_mode = "no-network"`。若模型请求来自沙箱内部，接入时需要单独配置模型网关访问权限。外部推理无需在沙箱中加载模型权重。
- 确定性重放只适用于这里的合成测量。真机评分需要保存可信的原始实验记录。

## 本地来源与维护

多比特任务取自 2026-11-03 的 `multiqubit-calibration-v1` 首批数据，代码保留对应生成器和环境实现。单比特环境取自原项目 Rabi 开发评测。数据生成、独立验收与评估指标各有局限，应按任务分别报告，不混用验收阈值。
