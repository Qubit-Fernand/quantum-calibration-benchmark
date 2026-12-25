
## 实验接口

运行 `python /app/measurement.py` 查看扫描范围、剩余点数和历史。将一个 JSON 对象通过标准输入传给 `python /app/measurement.py act` 执行一次操作。

- 扫描动作格式为 `{"action":"scan","points":[[x1],[x2]]}`。将 x1、x2 换为数值。二维扫描的每个点依次包含两个坐标，顺序见下方 axes。上下界均可取，step 表示相对于下界的固定步长。
- 每轮可测 1–128 个点，最多 max_scans 轮（未指定时为 8 轮）。budget 是所有轮次的总点数上限，重复测量也占点数。history 中每轮的 values 与 points 一一对应。读取状态不计入预算。
- 至少扫描一次，再提交 `{"action":"submit","answer":[...]}`，数组中只填数值。首个提交或非法操作会终止实验。仅根据服务记录判分。所有频率和线宽均以 MHz 表示。

## 本题公开设置
