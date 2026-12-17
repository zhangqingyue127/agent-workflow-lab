# Agent Workflow Lab · 多 Agent 一人公司与板块联动研究台

[多 Agent 运营台](https://zhangqingyue127.github.io/agent-workflow-lab/)

[板块联动](https://zhangqingyue127.github.io/agent-workflow-lab/sector/) · [API 成本台账](https://zhangqingyue127.github.io/agent-workflow-lab/#ledgerBox) · [工作流与评测](https://zhangqingyue127.github.io/agent-workflow-lab/workflow.html)

历史快照包含 35 条运营台模型调用、229 轮板块研究。单价留空，按输入输出 token 分别估算，未记录用量的调用不计费估算。页面不连接交易或模型服务。

一个用 Python 控制任务状态、由两个模型分工完成内容生产的实习项目。Planner 把目标转成验收条件，另一个模型先审计划、再执行。每次产物进入 SQLite 账本，程序检查格式，Reviewer 对照原始材料给出结论。通过这条链路，可以追查一次交付为什么被接受、返工或暂停。

[交互演示与运行记录](https://zhangqingyue127.github.io/agent-workflow-lab/) · [TraceGuard 恢复示例](https://zhangqingyue127.github.io/agent-workflow-lab/workflow.html#recovery)

```mermaid
flowchart LR
  A[来源快照] --> B[Planner]
  B --> C[计划审计与任务契约]
  C --> D[Worker]
  D --> E[产物哈希与格式检查]
  E --> F[Reviewer 对照来源]
  F -->|通过| G[接受]
  F -->|预算允许时返工一次| D
  F -->|耗尽预算或需人工介入| H[暂停]
```

### 本地复现

在 Python 3.10+ 的虚拟环境中，从仓库根目录运行：

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python -m app.regression --repeat 5
python -m app.traceguard --seeds 10
python -m scripts.build_demo
```

打开 `docs/workflow.html` 即可查看结果。离线回归用确定性的模型替身驱动实际编排器和 SQLite 存储。演示涵盖报价表、季度指标摘要、指数快照三项固定任务，各执行正常交付和拒收两种情景。

### 接入模型

复制 `.env.example` 为 `.env`，填写两个兼容 Chat Completions 的服务地址、模型名和密钥。把 UTF-8 素材保存为 `source.txt` 后执行：

```sh
python -m app.cli run --project demo --kind article --source source.txt --goal "依据素材撰写季度摘要"
python -m app.cli list
python -m app.cli status TASK_ID
python -m app.cli resume TASK_ID
```

在线模式会将任务和来源内容发送到配置的模型服务。状态和产物保存在本机 `.runtime/`。

### 从哪里读代码

| 入口 | 关注点 |
| --- | --- |
| [编排器](app/orchestrator.py) | 计划审计、冻结任务契约、调用预算、一次返工 |
| [状态存储](app/store.py) | SQLite 中的任务、尝试、产物哈希、验收与事件 |
| [验收逻辑](app/evaluation.py) | 格式检查、来源上下文、Reviewer 提示词 |
| [离线回归](app/regression.py) | 固定任务、数字核对、模型替身与在线评测入口 |
| [TraceGuard](app/traceguard.py) | 在证据依赖图中排序可能的故障节点，选择局部重跑范围 |

TraceGuard 是独立诊断原型。网页中的恢复示例预设 Worker 故障，重跑成本来自合成图的节点权重。它演示算法如何做选择，真实模型质量、线上节省金额和策略收益仍需独立评估。

