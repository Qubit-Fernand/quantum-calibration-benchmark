# 多比特校准任务 · Agent Eval 接入清单

目标是在沙箱内让 Agent 通过测量客户端完成一次闭环实验，终止后在独立评分环境重放动作。先用合成联调题验收，再用 Dev 小批量比对。正式测试集单独管理。

## 需要平台同事确认

| 项目 | 任务侧约定 | 需要平台确认的内容 |
| --- | --- | --- |
| 任务格式 | ZIP 根目录每题一个目录，含 `task.toml`、`instruction.md`、`expected.json` 和本地验证脚本。公开引用只含 `case_id` | 导入转换后能否保留 `sandbox`、超时、产物路径、按题绑定的代码评分器及其元数据 |
| 沙箱模板 | Python 3.11，NumPy 2.4.6，SciPy 1.17.1。无 GPU。Agent 上限 7,200 秒，2 CPU、4 GiB 内存、10 GiB 存储。评分上限 120 秒，1 CPU、1 GiB 内存 | 可用镜像仓库、CPU 架构、模板名称、启动入口及项目级超时上限。当前转换参数 `qcal`、`qcal-multiqubit-v1`、200 轮均为暂定值 |
| 身份与网络 | 服务以受限用户 `qcal` 运行，Agent 以独立非 root 用户运行。服务仅监听回环地址，Agent 只需运行 `python /app/measurement.py` 和 `python /app/measurement.py act` | 能否保留启动命令、两个用户及回环访问，限制 Agent 的外网与提权能力。若模型调用依赖外部网络，由平台侧代为转发 |
| 初态注入 | 受信任的启动器按 `case_id` 为当次试次注入一份只读初态，供服务读取。评分端另挂同题初态，`QCAL_PRIVATE_CASE` 指向该文件 | 能否在服务启动前挂载到 `/opt/qcal/private_case.json`，并保证 Agent 无法读到初态、其他题或评分环境。不要放在公开附件、共享镜像层、环境变量值或日志中 |
| 记录传递 | 服务独占 `/private/record.json`。试次结束后由平台受信任组件将其交给评分端 `context["artifacts_dir"]/output/record.json` | 能否绕开 Agent 可写工作区传递，按试次隔离并校验来源。若只能采集普通输出目录，请提供只读产物接口或受信任的收尾钩子 |
| 评分与异常 | 独立代码包，入口 `scorer.py` 中的 `score(output, expected, context)`。忽略 Agent 自述，仅重放记录。返回二元分数、是否通过和分类指标 | 确认多文件包加载、依赖预装、产物路径、错误状态与元数据保留方式。重试必须分配新试次目录，禁止复用旧记录 |

**镜像交付边界**　原 Harbor 组装目录包含本题私有初态，按现有 Dockerfile 直接构建会把初态复制进镜像层。交付公共基础镜像时仅准备运行代码和依赖，排除初态与轨迹，运行时再由平台单题注入。可在同一个任务沙箱里运行 Agent 和测量服务，前提是具备上述权限隔离。评分独立运行。

## 最小联调验收

1. 用无私密信息的合成样例验证普通用户可以读取公开观测、追加扫描和终止提交。扫描消耗预算，重复提交不修改已封存记录。
2. 校验 Agent 无权读写初态、评分器和测量记录。验证即使工作区出现同名输出，评分端仍只接收受信任的记录。题号校验本身不能证明文件来源，同题不同试次还要依靠平台隔离。
3. 分别测试正确提交、提交未通过、前置条件无效、验证预算不足、无效动作、途中退出。合法未完成记录或非法动作得 0 分。记录缺失、仍在处理中、题号错配应报运行异常，单独统计。
4. 在相同初态和动作序列下，与本机核对 `status`、`population`、`scans`、`total_shots`、`accepted`、`false_accept`、`correct_review` 等适用字段及最终得分。校准成功率和正确转人工率分开报告。
5. 获得数据和镜像交付授权后再进行真实平台操作。先用少量 Dev 题确认，再扩大批量。联调阶段不使用正式盲测题。

## 本机资料

- [转换与评分约定](../evaluation/adapters/one_eval/README.md)
- [原测量服务](../tasks/common/environment/simulator/server.py)和[客户端](../tasks/common/environment/client/measurement.py)
- [评分入口](../evaluation/adapters/one_eval/scorer/scorer.py)与[原重放逻辑](../tasks/pulse_calibration/multiqubit_flip/template/tests/verify.py)
- [离线复现步骤](dev-acceptance.md)
