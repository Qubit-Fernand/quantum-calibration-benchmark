# Rabi 教学静态图

这里集中保存已生成的教学图，保留原始文件名及已有链接。

| 内容 | 图片 | 矢量 PDF |
| --- | --- | --- |
| 一次脉冲的时间包络与一组振幅扫描 | [PNG](./rabi-pulse-vs-scan.png) | [PDF](./rabi-pulse-vs-scan.pdf) |
| 宽范围、覆盖不足、轻噪声、强噪声四种场景 | [PNG](./rabi-benchmark-scenarios.png) | [PDF](./rabi-benchmark-scenarios.pdf) |

生成脚本：[plot_rabi_explainer.py](../../scripts/plot_rabi_explainer.py)。从项目根目录运行：

```bash
python scripts/plot_rabi_explainer.py
```

这会更新同名图。图为教学示意，不是模型 benchmark 的真实轨迹；示意包络未用于原模拟，灰色真值曲线也未提供给模型。

可调参数、播放动画和导出数据的版本：[Rabi 实验台](../interactive/rabi-playground.html)。[使用与程序接口说明](../interactive/README.md)。
