# 可编程 Rabi 动态图

入口：[rabi-playground.html](./rabi-playground.html)。单个 HTML 文件，CSS、JavaScript、SVG 全部内嵌，无外部依赖；双击即可在浏览器离线打开。

先拖动“脉冲振幅”，看包络高度和翻转概率怎样变化，再点“播放一次脉冲”看理想量子态旋转。把“扫描到哪里”从 0.2 向外拉，可观察覆盖不足的含义。四个预设对应宽范围初扫、覆盖不足、轻噪声和强噪声；更多参数中可调扫描点数、独立测量块、教学 π 振幅、测量基线和对比度。

“自动扫振幅”移动驱动强度；“重新测一遍”改变种子并生成新计数。改振幅或播放动画不会偷偷更换整组测量噪声。参数改动立即生效。默认显示教学真值曲线，可以关掉。

## 用程序控制

在浏览器开发者工具控制台调用，或由 Playwright 的 `page.evaluate()` 调用：

```javascript
rabi.set({ amplitude: 0.4, scanEnd: 0.9, points: 16, rho: 0.01 });
rabi.play("pulse");        // 2.2 秒展示一个固定时长脉冲
rabi.pause();
rabi.set({ progress: 0.5 }); // 定格在脉冲时间中点
rabi.play("sweep");        // 连续扫描振幅；pause() 停止
rabi.preset("strong");     // wide / partial / mild / strong
rabi.sample(1234);          // 指定种子，重现同一组测量结果
const state = rabi.getState();
const rows = rabi.getData(); // amplitude, block, shots, excited_counts, fraction
const p = rabi.probability(0.4); // 完整脉冲后预计测到 1 的概率
rabi.reset();
```

`set()` 严格校验有限数、参数范围及 `baseline + contrast ≤ 1`；非法更新抛异常，保持原状态。返回状态和数据均为副本。使用 `rabi:change` 浏览器事件可监听 `set()` 参数更新（不逐帧广播动画）。

| 参数 | 范围 / 默认值 | 含义 |
| --- | --- | --- |
| `amplitude` | 0–1 / 0.4 | 设置的驱动振幅 |
| `aPi` | 0.15–0.5 / 0.4 | 教学 π 振幅真值 |
| `progress` | 0–1 / 1 | 脉冲内部时间比例；1 为结束 |
| `scanEnd` | 0.1–1 / 0.2 | 均匀扫描的右端点，左端固定为 0 |
| `points` | 整数 3–32 / 5 | 扫描振幅点数 |
| `rho` | 0–0.08 / 0 | 测量块的额外过度离散 |
| `shots` | 整数 1–4096 / 256 | 每个点/块的测量次数；菜单提供常用值 |
| `blocks` | 整数 1–8 / 1 | 每个振幅的独立测量块数量 |
| `baseline`、`contrast` | 0–0.2、0.1–1 / 0.04、0.9 | 观测概率的基线及振荡幅度 |
| `seed` | 整数 0–4294967295 / 20261028 | 确定性随机种子 |
| `showReference` | 布尔值 / true | 是否展示教学参考曲线 |

也可用 URL 查询参数初始化，例如：

```text
rabi-playground.html?amplitude=0.6&scanEnd=0.9&rho=0.04&seed=1234
```

页面支持导出完整参数与计数 JSON、当前扫描图 SVG，以及复制当前场景的自然语言说明。静态教学图另存于 [figures/](../figures/README.md)。

## 模型边界

完整脉冲后的理想激发概率为 `sin²(π a / (2 aPi))`；预计观测概率为 `baseline + contrast × 理想激发概率`。动画以 `sin²(π t/T)` 包络的累计面积演示共振旋转，归一化后 `θ(t) = π a/aPi × [t/T − sin(2πt/T)/(2π)]`，示意时长固定为 40 ns。

计数使用二项采样；rho>0 时先为每个振幅/块独立抽取 beta 概率，再进行二项采样。噪声参数的含义与项目模拟一致，但 JavaScript 随机数流不同，不能期待与 Python 相同种子生成相同计数。

这是教学工具，不调用大模型、GPU 或真机；没有实现原 benchmark 的统计拟合与独立验收。黄色覆盖提示读取教学真值，不能用于实际 agent 决策。改变扫描参数会重新生成整组点，不是追加并保留历史测量的真实闭环。

## 本地预览

直接打开文件即可。若需要通过本机 HTTP 预览，可在项目根目录运行：

```bash
/opt/miniconda3/envs/Qubit/bin/python -m http.server 8768 \
  --bind 127.0.0.1 --directory benchmarks/interactive
```

然后访问 `http://127.0.0.1:8768/rabi-playground.html`。无需部署或联网。
