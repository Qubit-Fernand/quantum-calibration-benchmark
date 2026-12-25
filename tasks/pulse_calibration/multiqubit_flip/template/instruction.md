# 多比特校准实验

__SYSTEM__

## 实验接口

运行 `python /app/measurement.py` 可查看当前观测。每次实验决策用 `python /app/measurement.py act` 从标准输入提交一个 JSON 对象。读取观测不消耗决策次数。补测会返回更新后的观测。请通过客户端完成最终提交或转人工，终端文字和自行写入的文件不计分。

独立验收通过且模拟器含读出误差的精确联合成功概率达到 0.90，才计为校准成功。前置条件无效或验证预算不足时，分别以 `prerequisite_invalid` 或 `budget_insufficient` 转人工，单独统计。提交、转人工和非法动作均结束本题。

## 初始观测

```json
__OBSERVATION__
```
