# Quantum Calibration Benchmark

用于研究量子校准 Agent 的合成闭环评测环境与任务数据。现有 540 道多比特翻转测试题、一个单比特 Power Rabi 联调示例，另有 18 道读出谐振器校准、量子比特能谱测量和读出优化开发题。所有场景均采用合成数据。

## 目录

从仓库根目录直接使用下列路径。旧版 `benchmarks/` 入口已停用。[simulators/](simulators/) 提供模拟环境，[tasks/](tasks/) 负责出题和组装 Harbor 题包，[evaluation/](evaluation/) 负责平台适配、运行评测和分析结果，[tests/](tests/) 用于检查各模块能否协同工作。机器专用推理脚本、历史模型运行记录和私有评估状态不随公开仓库分发。

| 路径 | 内容 |
| --- | --- |
| [simulators/singlequbit_rabi/](simulators/singlequbit_rabi/) | 单比特 Rabi 模拟、拟合、实验决策与验收 |
| [simulators/multiqubit/](simulators/multiqubit/) | 多比特密度矩阵模拟器、闭环环境、数据生成与审计 |
| [tasks/pulse_calibration/](tasks/pulse_calibration/README.md) | 单比特 Power Rabi 与多比特翻转的提示词、模板和生成器 |
| [tasks/common/](tasks/common/) | 共享 Docker 环境、测量客户端、服务端、验收入口与 Harbor 组装工具 |
| [tasks/generate_sweeps.py](tasks/generate_sweeps.py) | [生成与核验 18 道扫描开发题](#扫描开发题) |
| [tasks/generate.py](tasks/generate.py) | 批量生成或核验 540 道多比特 Harbor 测试题 |
| [tasks/prepare_harbor.py](tasks/prepare_harbor.py) | 组装单比特联调示例，提供单题文件打包函数 |
| `tasks/harbor/` | 本机生成的 540 道多比特 Harbor 测试题，含私有评测状态，Git 忽略整个目录 |
| [outputs/](#本地运行输出) | 本地评测记录、平台导出包和模拟数据，整个目录由 Git 忽略 |
| [evaluation/](evaluation/) | [Harbor Oracle 试跑](evaluation/run_harbor_oracle.sh)、[开发集评测](docs/dev-acceptance.md)、难度审计、数值核验、统计分析与结果绘图 |
| [evaluation/adapters/one_eval/](evaluation/adapters/one_eval/README.md) | 将 Harbor 任务离线转换为 Agent Eval 数据集与独立评分器 |
| [results/](results/) | [评测排行榜](results/leaderboard.md)及各模型的正式成绩，包括 [hy4](results/hy4/) 和 [hy4-sft](results/hy4-sft/) |
| [tests/](tests/) | Harbor、one-eval 和开发集验收流程的集成测试 |
| [docs/](docs/) | [Rabi 教学图](docs/figures/README.md)、[教学绘图脚本](docs/plot_rabi_explainer.py)和[交互实验台](docs/interactive/README.md) |

## 任务类别与进度

| 类别 | 任务说明 | 子任务 | 模拟器 | 进度 |
| ---: | --- | --- | --- | --- |
| 1 | [读出谐振器校准](tasks/resonator/README.md) | 寻找谐振器、初选读出功率、精测频谱 | [resonator/](simulators/resonator/) | 9 道合成开发题 |
| 2 | [量子比特能谱测量](tasks/spectroscopy/README.md) | 测量 f₀₁ 和 f₀₂ | [spectroscopy/](simulators/spectroscopy/) | 6 道合成开发题 |
| 3 | [驱动脉冲校准](tasks/pulse_calibration/README.md) | [单比特 Power Rabi](tasks/pulse_calibration/power_rabi/) 与 [多比特翻转](tasks/pulse_calibration/multiqubit_flip/) | [singlequbit_rabi/](simulators/singlequbit_rabi/) · [multiqubit/](simulators/multiqubit/) | 部分覆盖，尚未单独验收 π/2 脉冲 |
| 4 | [读出优化](tasks/readout/README.md) | 联合优化读出脉冲振幅与时长 | [readout/](simulators/readout/) | 3 道合成开发题 |

每个子任务在 `tasks/<类别>/<子任务>/` 下分别存放公开提示词（`prompts/`）和 Harbor 模板（`template/`）。第 1、2、4 类共用[扫描题生成器](tasks/generate_sweeps.py)和[实验接口](tasks/common/sweep/protocol.md)。第 3 类沿用两个子任务各自的生成逻辑。

## 扫描开发题

18 道题均为独立的合成闭环实验，批次为 `harbor-dev-v1`。每个子任务有三个固定场景，改变器件参数以及噪声或测量次数。Agent 需自行选择扫描点，再提交频率、线宽、功率或读出设置。每题最多 8 轮扫描，每轮 1–128 个点，重复采样计入该题的总点数。独立评分器从初始状态重放服务端记录，通过得 1 分，其余有效试次得 0 分。

| 类型 | 题数 | 题面与判分标准 |
| --- | ---: | --- |
| 读出谐振器校准 | 9 | [搜寻六个凹口、选择读出功率、拟合中心与线宽](tasks/resonator/README.md) |
| 量子比特能谱测量 | 6 | [测量 f₀₁ 和双光子跃迁频率 f₀₂](tasks/spectroscopy/README.md) |
| 读出优化 | 3 | [优化振幅与时长，独立复测两态判别准确率](tasks/readout/README.md) |

在仓库根目录运行。首次生成后可重复执行第二条命令核验已有题包。生成器拒绝覆盖已有目录。

```bash
python tasks/generate_sweeps.py
python tasks/generate_sweeps.py --check
python -m pytest -q tests/test_sweeps.py
```

每道题在 `outputs/harbor-dev-v1/<题号>/` 内含题面、环境、参考解和独立评分器。使用 Harbor 0.31.0 时可在 Docker 引擎就绪后试跑一题。

```bash
uvx --python 3.12 --from harbor==0.31.0 harbor trial start --path outputs/harbor-dev-v1/spectroscopy-f02-dev-001 --agent oracle --trials-dir outputs/harbor/sweeps
```

[参考策略](evaluation/sweep_baseline.py)仅通过测量接口获取观测。上述测试在宿主机上运行回环服务和独立判分进程，无法验证 Docker 隔离。生成参数可从公开源码复现，分数仅供联调。阈值和测量预算是本批开发题的设计选择，尚未用真机校验。这批题独立于 540 道多比特测试题、one-eval 导出和模型排行榜。

## 多比特任务提示词

[多比特提示词集](tasks/pulse_calibration/multiqubit_flip/prompts/multiqubit-v1/) 中的每行 JSONL 对应一道题。生成器将两个测试集中的 540 条提示词填入模板，按 `case_id` 匹配私有初态，连同模拟器和评分器组装成 `tasks/harbor/` 下的 540 道可执行任务。单比特 Rabi 联调示例单独生成。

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

在仓库根目录安装 [Python 依赖](requirements.txt) 后，可以运行完整测试或单独检查各模块。默认运行模拟器目录下的单元测试和 `tests/` 下的集成测试，无需启动 Docker 引擎。

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python -m pytest -q simulators/singlequbit_rabi
python -m pytest -q simulators/multiqubit
python -m pytest -q tests/
```

运行单比特示例，或生成一份小规模多比特数据并审计。每次生成请指定新的输出目录。

```bash
python -m simulators.singlequbit_rabi.rabi_demo run --output outputs/rabi-demo
python -m simulators.multiqubit.build_dataset --groups 1 1 1 1 --output outputs/multiqubit-smoke
python -m simulators.multiqubit.audit_dataset outputs/multiqubit-smoke
```

`simulators.multiqubit.build_dataset` 可生成完整的模拟数据及本地评估器状态；它还可生成教师示范，因此生成的内容不都属于评测集。精确恢复这 540 道题需要配套的原始私有快照。自行生成新数据时应保留版本、随机种子和私有状态。生成的测试环境一旦公开或用于调参，就不再是严格盲测。

## 批量生成多比特 Harbor 测试题

[生成器](tasks/generate.py)将[公共运行环境](tasks/common/)和[多比特模板](tasks/pulse_calibration/multiqubit_flip/template/)组装成可独立使用的任务。转换限定于 `test_iid` 和 `test_ood`，各 270 道。训练集与开发集不参与转换。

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

**判分**　[独立评分器](tasks/pulse_calibration/multiqubit_flip/template/tests/verify.py)将两类题分开记录。校准题要求 4,096 shots 独立验收的单侧 95% 精确二项下界达到 0.90，且模拟器含读出误差的精确联合成功概率也达到 0.90。应转人工的题按前置条件无效或验证预算不足匹配原因。分别报告校准成功率与正确转人工率，避免把两者合并为校准成功率。转换与静态检查不运行模型或教师策略，测试题不附参考策略。

## 离线转换为 Agent Eval 数据集

准备好上面的 Harbor 任务后，运行[one-eval 转换器](evaluation/adapters/one_eval/README.md)。它将 540 道题和独立评分器分别打包到 `outputs/one-eval/`，并生成校验报告。题面沿用 Harbor 原文，`expected.json` 只包含公开题号。私有快照由受信任的运行环境另行提供。两条命令都不会上传文件。

```bash
python evaluation/adapters/one_eval/convert_tasks.py
python evaluation/adapters/one_eval/validate_package.py
```

## 多比特 Dev 基线与端到端验收

[复现指南](docs/dev-acceptance.md)说明如何将 270 道开发题组装为单独的 Harbor 和 one-eval 任务，比较初扫直接提交、仅补扫振幅和原有坐标搜索策略。各策略都只根据公开观测决策。宿主机通过回环测量服务执行，再分别运行两套评分脚本，逐题与原生模拟器核对。该流程不运行正式测试题，不需要平台账号。原有 540 道题的导出命令仍限定于两个测试集合。

本地运行结果与私有状态保存在 Git 忽略的 `outputs/dev-acceptance/`。代码通过宿主机验收后，还需按[平台接入清单](docs/agent-eval-handoff.md)确认非 root 身份、初态只读挂载、跨进程权限、可信记录交接和平台端评分。静态检查及宿主机运行均不能验证容器隔离。

## Harbor 单比特联调示例

[首题题面](tasks/pulse_calibration/power_rabi/prompts/instruction.md)采用单比特 Power Rabi 初扫覆盖不足的合成开发场景。固定种子 821000，供联调使用，场景和实现均公开。不要把这道题的参考解通过率当作模型评测结果。

仓库按 Harbor 标准定义 Task。平台通过适配接入 Harbor 任务，导入时只需对格式做少量转换，Task 定义保持不变。平台支持独立评分。

当前使用一个任务沙箱运行 Agent 和测量服务，结束后再启动独立评分环境。任务无需自定义 Compose 文件或共享 Docker 卷。

- [任务参数](tasks/pulse_calibration/power_rabi/template/task.toml)按 Harbor 0.31.0 的 schema 1.4 编写。Agent 时限 2 小时，独立评分时限 120 秒。模拟仪器时间和 shots 由实验协议另行计量。
- [任务镜像](tasks/common/environment/Dockerfile)与[评分镜像](tasks/common/tests/Dockerfile)均基于固定摘要的 `python:3.11-slim-bookworm`，安装相同版本的 NumPy 和 SciPy。基础镜像在 Dockerfile 的 `FROM` 声明。`task.toml` 中的 `docker_image` 适合指向已构建的完整任务镜像，直接填入裸 Python 镜像会缺少客户端和启动配置。
- [测量服务](tasks/common/environment/simulator/server.py)随任务镜像的 `ENTRYPOINT` 启动，监听 `127.0.0.1:8000`。服务以 `qcal` 用户运行，Agent 以 `agent` 用户操作 `/app/measurement.py`。模拟器源码和记录目录由 Linux 权限隔离。首次提交或转人工即锁定，非法动作立即终止。
- Harbor 通过 `artifacts` 把 `/private/record.json` 交给[独立评分器](tasks/pulse_calibration/power_rabi/template/tests/verify.py)。单比特记录包含动作、状态和非法动作原因。评分器用同一固定合成场景重放搜索动作，复核预算和证据，对合格提交执行一次 8 块独立验收。通过验收且相对误差 ≤ 2% 得 1 分。未提交或非法动作得 0 分，记录缺失或不一致会报错。结果写入 `/logs/verifier/reward.txt` 和 `metrics.json`。

### 本机检查与运行

在仓库根目录执行以下命令，可在没有 Docker 引擎时用回环 HTTP 测试客户端、模拟器、参考策略和验收脚本。依赖见 `requirements.txt`。

```bash
python -m pytest -q tests/test_harbor.py
```

[准备脚本](tasks/prepare_harbor.py)将任务模板和必要的数值源码组装到独立的 `.harbor/trial-*/rabi-calibration-001/` 中。模拟器、评分器和 Oracle 复用同一套数值源码。场景参数只打包进模拟器与评分器。**单独导出时使用组装后的目录**，直接复制单比特模板会缺少数值依赖。以下静态检查需要 uv 和 Docker Compose。

```bash
run=$(python tasks/prepare_harbor.py)
uvx --python 3.12 --from harbor==0.31.0 harbor lint --select ALL "$run/rabi-calibration-001"
```

在可运行 Linux 容器的 Docker 主机上，执行以下入口即可准备新目录并启动一次 Harbor Oracle 试跑。脚本调用已有的 `script_policy`，不调用模型。

```bash
./evaluation/run_harbor_oracle.sh
```

每次调用都会保留组装目录，试跑日志和得分写入 `outputs/harbor/<trial>/`。准备脚本生成的是标准 Harbor 任务。接入平台时，以组装好的题目目录作为格式转换的输入，排除试跑日志。

### 平台联调边界

- 平台需要保留任务镜像的启动入口，按 `agent.user` 运行 Agent，并能让 Harbor 采集受保护的记录文件。若以 root 运行 Agent，同一沙箱内的文件权限无法保护场景参数。公开单比特开发题仅供联调。
- 当前参考策略通过本机回环接口完成任务，`network_mode = "no-network"`。若模型请求来自沙箱内部，接入时需要单独配置模型网关访问权限。外部推理无需在沙箱中加载模型权重。
- 确定性重放只适用于这里的合成测量。真机评分需要保存可信的原始实验记录。

## 本地运行输出

`outputs/` 保存本地生成的文件。Git 忽略整个目录，避免误提交日志、模型轨迹、评估器私有状态和历史快照。

| 路径 | 内容 |
| --- | --- |
| `outputs/harbor-dev-v1/` | 第 1、2、4 类的 18 道合成开发题，含本地模拟器参数与评分器 |
| `outputs/dev-acceptance/` | [Dev 基线验收](docs/dev-acceptance.md)的本机任务、私有快照、重放日志、CSV 和统计图 |
| `outputs/one-eval/` | [离线转换器](evaluation/adapters/one_eval/README.md)生成的数据集 ZIP、独立评分器 ZIP 和校验报告 |
| `outputs/harbor/<trial>/` | [Oracle 试跑脚本](evaluation/run_harbor_oracle.sh)生成的 Harbor 运行日志、验收指标与分数 |
| `outputs/rabi-demo/` | [单比特示例](simulators/singlequbit_rabi/rabi_demo.py)默认生成的模拟轨迹、案例和汇总 |

公开题面和初始观测见[驱动脉冲校准任务说明](tasks/pulse_calibration/README.md)。合成场景的测试结果只适用于相应的协议和数据版本。

## 本地来源与维护

多比特任务取自 2026-11-03 的 `multiqubit-calibration-v1` 首批数据，代码保留对应生成器和环境实现。单比特环境取自原项目 Rabi 开发评测。数据生成、独立验收与评估指标各有局限，应按任务分别报告，不混用验收阈值。
