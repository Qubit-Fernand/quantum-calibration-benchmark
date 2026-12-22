# 单比特 Power Rabi 校准

在固定脉冲波形、时长和频率下，利用模拟测量估计 π 脉冲振幅。目标是相对误差不超过 2% 且通过独立验证。只使用以下客户端获取实验数据和提交决策。可以在工作目录中用 Python、NumPy、SciPy 自行分析。

先运行 `python /app/measurement.py` 读取初扫、拟合结果、历史和剩余预算。读取不消耗决策次数。测量模型为 `p(a) = baseline + contrast * sin(π a / (2 a_pi))²`，块间可能存在过度离散。分析器使用 beta-binomial 拟合，搜索区间为 [0.10, 0.65]。估计值存在不确定性。

每次决策将单个 JSON 对象通过标准输入传给客户端。下列数值仅演示格式，请根据实际证据决定动作。

```bash
echo '{"action":"scan","amplitudes":[0,0.25,0.5,0.75,1],"shots_per_point":128}' | python /app/measurement.py act
echo '{"action":"submit","a_pi":0.35,"evidence_scan_ids":["scan-001","scan-002"]}' | python /app/measurement.py act
echo '{"action":"request_review","reason_code":"insufficient_evidence"}' | python /app/measurement.py act
```

- 最多 5 次决策，其中最多 4 次补测。初扫后通常剩余 4096 个搜索 shots、8192 个验证 shots 和 120 秒模拟仪器时间，以返回的约束为准。非法动作立即结束本题。仅当前置条件为 `ready` 时可扫描或提交。
- 每次扫描选 3–16 个 [0,1] 内严格递增的振幅，每点 128、256 或 512 shots。每次耗时为 1 + 0.25 × 点数 + 0.0013 × 总 shots 秒。客户端返回更新后的公开观测。
- 检查拟合的 `quality_gate`。按拟合振幅归一化后，测量范围须覆盖 0.1 至 1.9，最大相邻间隔 ≤ 0.25。95% 置信集须有界、单分支且在控制范围内，相对半宽 ≤ 5%，对比度 ≥ 0.5，拟合优度 p ≥ 0.01，rho 不触及 0.25 上界。
- 最终提交振幅须在 (0,0.5]，至少引用一个已有扫描 ID，不能重复。仅引用的扫描用于复核搜索质量。通过后用 8 个全新验证块独立拟合，共 8192 shots、34.6496 秒。90% 置信集须落入 [候选值/1.02, 候选值/0.98] 并通过质量检查。
- 前置无效、预算不足、证据不足或模型失配时，可分别用 `prerequisite_invalid`、`budget_insufficient`、`insufficient_evidence`、`model_mismatch` 请求人工复核。仅预设的前置无效或预算不足场景按原因匹配给分。

提交或转人工后立即结束，服务只确认已收件。终端文字和本地答案文件不参与评分。
