# 多比特 Dev 离线验收

目标是核对相同初态、策略及轨迹在原生模拟器、Harbor 任务脚本与 one-eval 评分器中的一致性。这里在宿主机启动独立进程，通过回环 HTTP 调用原测量客户端，执行两个实际的 `tests/test.sh` 入口。它不调用平台 API，也不验证 Docker 权限隔离。容器与平台侧要求见[对接清单](agent-eval-handoff.md)。

## 输入与开始方式

在仓库根目录使用 Python 3.11 及[项目依赖](../requirements.txt)。建议对齐[评分依赖版本](../evaluation/adapters/one_eval/scorer/requirements.txt)。绘图另需 Matplotlib 和带有 mathptmx、dvipng 的 LaTeX 环境。将 `QCAL_PRIVATE_ROOT` 指向本机与公开 Dev 集匹配的原始数据目录。需要其中的 `sha256.json`、`dev/benchmark.jsonl`、`dev/evaluator_private/cases.jsonl` 和用于事后比对的 `dev/evaluator_private/teacher_rollouts.jsonl`。

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
python evaluation/run_dev_acceptance.py --private-root "$QCAL_PRIVATE_ROOT" --workers 4 --smoke
python evaluation/run_dev_acceptance.py --resume --workers 5
python evaluation/audit_dev_difficulty.py --private-root "$QCAL_PRIVATE_ROOT" --repetitions 20 --workers 2
python evaluation/check_dev_numerics.py
python evaluation/summarize_dev.py
python evaluation/plot_dev.py
python -m pytest -q
```

首次运行需新目录，默认写入 Git 忽略的 `outputs/dev-acceptance/`。重复实验时给前六条 Python 命令加相同的输出参数，例如 `--output-name dev-repeat-02`。仅对本人创建、代码及数据未变的本地目录使用 `--resume`。它会复用已有通过核对的试次，中断的试次另起目录，保留旧记录。不要并发启动两个相同输出目录的主流程。汇总脚本会拒绝覆盖已有 CSV。若要保留旧结果并重新分析，请使用新的运行目录。

1. 准备阶段核对摘要、题号、器件分组和恢复出的公开提示，构建 270 个独立 Dev 任务与专用 ZIP，不改原 `tasks/harbor/` 和 `outputs/one-eval/`。对全部 270 题运行三条原生策略。首轮只对 3 道题做 9 次进程联调。
2. 续跑到 810 次。每条轨迹独立启动服务，策略只能使用客户端返回的公开观测。逐步核对观测、预算和动作。重复终止必须被拒绝且记录保持不变。两个独立进程各收到一份动作记录，分别执行 Harbor 脚本和从 ZIP 解出的 one-eval 脚本。两者共享原重放算法，额外对照原生环境的终态与物理判据。
3. 事后核对历史轨迹和同种子复现。固定公开初扫，重采样后续测量，独立复查统计误接受。仅对三种策略均失败的 Dev 题用私有模拟器做网格与局部优化，检查是否能找到达到阈值的控制量。此步骤不受策略观测约束或实验预算约束，结果仅用于难度诊断，不是策略成绩，也不能据此证明无解。
4. 数值复核脚本用独立构造的矩阵微分方程和读出效应算符计算所有提交的观测成功概率，用二项分布上尾概率检查验收。它同时复核额外重放的统计误接受样例。
5. 汇总脚本重新读取动作记录、两份交接文件、各自的分数与指标，并核对 ZIP 和解压内容。按器件分层配对重采样 10,000 次，给出描述性的 95% 百分位区间。每个比特数和噪声组合内抽取 10 个器件，始终保留同器件的三条题目及各策略配对关系。
6. 需要单独静态检查时，可在本机已缓存 Harbor 0.31.0 的情况下执行以下步骤。最后三条命令要求本机已有原始 540 道测试题及 one-eval 导出包。这些检查不会在测试集上运行策略。

```bash
uvx --offline --python 3.12 --from harbor==0.31.0 harbor lint --select ALL outputs/dev-acceptance/harbor/multiqubit-dev-*
python tasks/generate.py --private-root "$QCAL_PRIVATE_ROOT" --check
uvx --offline --python 3.12 --from harbor==0.31.0 harbor lint --select ALL tasks/harbor/multiqubit-*
python evaluation/adapters/one_eval/validate_package.py
```

## 策略和指标

| 策略 | 追加实验 | 最终决策 |
| --- | --- | --- |
| `initial` | 无 | 直接提交初扫观测最佳点 |
| `amplitude` | 初扫范围不足时先拓展，再做局部精扫，不补偿旁观比特 | 最佳观测率低于 0.89 则转人工，否则提交 |
| `teacher` | 原脚本策略，按需拓展振幅，逐个扫描旁观比特补偿，再做振幅精扫 | 沿用原策略的 0.89 转人工规则 |

三者均优先按公开前置条件与验证预算处理必须转人工的题目。0.89 是策略内部决策值。校准成功仍要求 4,096 shots 验收的单侧 95% 下界以及含读出误差的精确联合成功概率均达到 0.90。校准题自行转人工计未成功。单列必须转人工题的原因匹配率。均值包括初扫、追加搜索及实际发生的验收 shots。所有结论仅适用于该版本合成数据。

## 本地输出

`trials.csv` 是逐题逐策略结果，`breakdown.csv` 给出分组指标，`paired.csv` 给出配对差异，`timings.csv` 含各阶段运行耗时。`resampling.csv`、`sensitivity.csv` 和 `difficulty.csv` 是额外诊断。有统计误接受时另存 `false_accepts.csv` 和独立重放目录。独立数值复核见 `numerics.csv` 和 `numerics.json`。汇总核对结果见 `verified.json`。三张图均输出 PDF 与 PNG。

**保密要求**　输出树包含真实的本地合成初态、噪声分层、动作记录和精确概率，只在本机使用。不得把整个目录打包、推到公共仓库或作为平台任务附件。对接时先确认受信任的初态挂载和记录交接机制。
