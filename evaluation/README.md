# 评测与验收

[项目首页](../README.md) · [生成题包](../tasks/README.md) · [正式成绩](../results/leaderboard.md)

所有命令从仓库根目录执行。请按要验证的内容选择入口。

| 目标 | 操作 | 前提 |
| --- | --- | --- |
| 检查本机实现 | [运行测试](#使用与验证) | Python 依赖 |
| 用参考策略跑通 Harbor | [六路完整校准](#扫描开发题)或[单比特 Power Rabi](#harbor-单比特联调示例) | uv 和可运行 Linux 容器的 Docker 主机 |
| 比较多比特策略 | [复现 270 道开发题的基线](#多比特-dev-基线与端到端验收) | 配套的开发集私有数据 |
| 对接评测平台 | [转换 540 道测试题](#离线转换为-agent-eval-数据集) | 已组装的多比特测试题包 |

## 使用与验证

在仓库根目录安装 [Python 依赖](../requirements.txt) 后，可以运行完整测试或单独检查各模块。默认运行模拟器目录下的单元测试和 `tests/` 下的集成测试，无需启动 Docker 引擎。

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python -m pytest -q simulators/singlequbit_rabi
python -m pytest -q simulators/multiqubit
python -m pytest -q tests/
```

## 扫描开发题

先按[出题说明](../tasks/README.md#扫描开发题)生成并核验题包。每道题在 `outputs/harbor-dev-v2/<题号>/` 内含题面、环境、参考解和独立评分器。使用 Harbor 0.31.0 时可在 Docker 引擎就绪后试跑一题。

```bash
uvx --python 3.12 --from harbor==0.31.0 harbor trial start --path outputs/harbor-dev-v2/resonator-end-to-end-dev-001 --agent oracle --trials-dir outputs/harbor/sweeps
```

[扫描参考策略](sweep_baseline.py)和[谐振器参考策略](resonator_baseline.py)仅通过测量接口获取观测。Oracle 运行的是题包中的参考解。完整校准题逐路检查测量证据和提交值，全部六路通过得 1 分，详见[逐路判分条件](../tasks/resonator/README.md#完整题如何判分)。

首页的 pytest 命令在宿主机上运行回环服务和独立判分进程，无法验证 Docker 隔离。开发题的生成参数可从源码复现，阈值和测量预算未经真机校验。这批题仅供联调，与 540 道多比特测试题、one-eval 导出和模型排行榜分开。

## 多比特判分

[540 道多比特测试题](../tasks/README.md#批量生成多比特-harbor-测试题)不附参考策略。组装、转换和静态检查均不运行模型或教师策略。[独立评分器](../tasks/pulse_calibration/multiqubit_flip/template/tests/verify.py)重放记录后分两类验收。

| 题型 | 通过条件 | 统计分母 |
| --- | --- | --- |
| 校准 | 独立验收 4,096 shots 的单侧 95% 精确二项下界 ≥ 0.90，且含读出误差的精确联合成功概率 ≥ 0.90 | 该集合内的校准题数 |
| 应转人工 | 请求人工复核，并正确识别前置条件无效或验证预算不足 | 该集合内应转人工的题数 |

[排行榜](../results/leaderboard.md)在同分布和分布外测试集上分别报告校准成功率与正确转人工率。原始测试集生成时未运行模型策略。单比特联调和多比特开发集基线均不计入正式成绩。

## 离线转换为 Agent Eval 数据集

按[出题说明](../tasks/README.md#批量生成多比特-harbor-测试题)备好多比特 Harbor 任务后，运行[one-eval 转换器](adapters/one_eval/README.md)。它将 540 道题和独立评分器分别打包到 `outputs/one-eval/`，并生成校验报告。题面沿用 Harbor 原文，`expected.json` 只包含公开题号。私有快照由受信任的运行环境另行提供。两条命令都不会上传文件。

```bash
python evaluation/adapters/one_eval/convert_tasks.py
python evaluation/adapters/one_eval/validate_package.py
```

## 多比特 Dev 基线与端到端验收

[复现指南](../docs/dev-acceptance.md)说明如何将 270 道开发题组装为单独的 Harbor 和 one-eval 任务，比较初扫直接提交、仅补扫振幅和原有坐标搜索策略。各策略都只根据公开观测决策。宿主机通过回环测量服务执行，再分别运行两套评分脚本，逐题与原生模拟器核对。该流程不运行正式测试题，不需要平台账号。原有 540 道题的导出命令仍限定于两个测试集合。

本地运行结果与私有状态保存在 Git 忽略的 `outputs/dev-acceptance/`。代码通过宿主机验收后，还需按[平台接入清单](../docs/agent-eval-handoff.md)确认非 root 身份、初态只读挂载、跨进程权限、可信记录交接和平台端评分。静态检查及宿主机运行均不能验证容器隔离。

| 步骤 | 实现 |
| --- | --- |
| 运行策略并比对结果 | [基线策略](dev_baselines.py) · [验收入口](run_dev_acceptance.py) |
| 检查题目难度和数值判据 | [难度审计](audit_dev_difficulty.py) · [数值核验](check_dev_numerics.py) |
| 汇总与绘图 | [统计汇总](summarize_dev.py) · [结果绘图](plot_dev.py) |

## Harbor 单比特联调示例

[首题题面](../tasks/pulse_calibration/power_rabi/prompts/instruction.md)采用单比特 Power Rabi 初扫覆盖不足的合成开发场景。固定种子 821000，供联调使用，场景和实现均公开。不要把这道题的参考解通过率当作模型评测结果。

当前使用一个任务沙箱运行 Agent 和测量服务，结束后再启动独立评分环境。任务无需自定义 Compose 文件或共享 Docker 卷。

- [任务参数](../tasks/pulse_calibration/power_rabi/template/task.toml)按 Harbor 0.31.0 的 schema 1.4 编写。Agent 时限 2 小时，独立评分时限 120 秒。模拟仪器时间和 shots 由实验协议另行计量。
- [任务镜像](../tasks/common/environment/Dockerfile)与[评分镜像](../tasks/common/tests/Dockerfile)均基于固定摘要的 `python:3.11-slim-bookworm`，安装相同版本的 NumPy 和 SciPy。基础镜像在 Dockerfile 的 `FROM` 声明。`task.toml` 中的 `docker_image` 适合指向已构建的完整任务镜像，直接填入裸 Python 镜像会缺少客户端和启动配置。
- [测量服务](../tasks/common/environment/simulator/server.py)随任务镜像的 `ENTRYPOINT` 启动，监听 `127.0.0.1:8000`。服务以 `qcal` 用户运行，Agent 以 `agent` 用户操作 `/app/measurement.py`。模拟器源码和记录目录由 Linux 权限隔离。首次提交或转人工即锁定，非法动作立即终止。
- Harbor 通过 `artifacts` 把 `/private/record.json` 交给[独立评分器](../tasks/pulse_calibration/power_rabi/template/tests/verify.py)。单比特记录包含动作、状态和非法动作原因。评分器用同一固定合成场景重放搜索动作，复核预算和证据，对合格提交执行一次 8 块独立验收。通过验收且相对误差 ≤ 2% 得 1 分。未提交或非法动作得 0 分，记录缺失或不一致会报错。结果写入 `/logs/verifier/reward.txt` 和 `metrics.json`。

### 本机检查与运行

在仓库根目录执行以下命令，可在没有 Docker 引擎时用回环 HTTP 测试客户端、模拟器、参考策略和验收脚本。依赖见 `requirements.txt`。

```bash
python -m pytest -q tests/test_harbor.py
```

[准备脚本](../tasks/prepare_harbor.py)将任务模板和必要的数值源码组装到独立的 `.harbor/trial-*/rabi-calibration-001/` 中。模拟器、评分器和 Oracle 复用同一套数值源码。场景参数只打包进模拟器与评分器。**单独导出时使用组装后的目录**，直接复制单比特模板会缺少数值依赖。以下静态检查需要 uv 和 Docker Compose。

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
| `outputs/harbor-dev-v2/` | 第 1、2、4 类的 21 道合成开发题，含本地模拟器参数与评分器 |
| `outputs/dev-acceptance/` | [Dev 基线验收](../docs/dev-acceptance.md)的本机任务、私有快照、重放日志、CSV 和统计图 |
| `outputs/one-eval/` | [离线转换器](adapters/one_eval/README.md)生成的数据集 ZIP、独立评分器 ZIP 和校验报告 |
| `outputs/harbor/<trial>/` | [Oracle 试跑脚本](run_harbor_oracle.sh)生成的 Harbor 运行日志、验收指标与分数 |
| `outputs/rabi-demo/` | [单比特示例](../simulators/singlequbit_rabi/rabi_demo.py)默认生成的模拟轨迹、案例和汇总 |
| `outputs/multiqubit-smoke/` | [小规模模拟示例](../simulators/README.md#运行示例与数据审计)生成的合成数据和本机评估器状态 |

公开题面和初始观测见[驱动脉冲校准任务说明](../tasks/pulse_calibration/README.md)。合成场景的测试结果只适用于相应的协议和数据版本。 机器专用推理脚本、历史模型运行记录和私有评估状态不随公开仓库分发。
