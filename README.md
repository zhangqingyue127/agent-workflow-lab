# Agent Workflow Lab · 多 Agent 一人公司

[五个量化实习项目 · 可视化总目录](https://zhangqingyue127.github.io/agent-workflow-lab/gallery/) · [多 Agent 运营台](https://zhangqingyue127.github.io/agent-workflow-lab/gallery/ops.html)

一个用 Python 控制任务状态、由两个模型分工完成内容生产的实习项目。Planner 把目标转成验收条件，另一个模型先审计划、再执行。每次产物进入 SQLite 账本，程序检查格式，Reviewer 对照原始材料给出结论。通过这条链路，可以追查一次交付为什么被接受、返工或暂停。

[交互演示与运行记录](https://zhangqingyue127.github.io/agent-workflow-lab/) · [TraceGuard 恢复示例](https://zhangqingyue127.github.io/agent-workflow-lab/#recovery)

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

### 板块联动研究 Agent

[打开历史研究台](https://zhangqingyue127.github.io/agent-workflow-lab/sector/) 查看 83 个交易日的行业指标、78 个交易日的概念扩散、跨期预测、检查与候选账本，以及 229 条 Agent 运行记录的工具顺序。页面沿用原研究台的行业排序、概念关系和预测图表。市场面板随日期联动，实验与候选面板汇总全期。数据来自原项目留下的聚合文件与账本；公开版提供静态历史回放。可在仓库根目录运行 `python -m http.server 8000 --directory docs`，访问 `http://localhost:8000/sector/`。导出脚本 [export_sector.py](scripts/export_sector.py) 列出了公开字段，重建数据需要原始项目的 runtime 目录、pandas 和 PyArrow。

### 本地复现

在 Python 3.10+ 的虚拟环境中，从仓库根目录运行：

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python -m app.regression --repeat 5
python -m app.traceguard --seeds 10
python -m scripts.build_demo
```

打开 `docs/index.html` 即可查看结果。离线回归用确定性的模型替身驱动实际编排器和 SQLite 存储。演示涵盖报价表、季度指标摘要、指数快照三项固定任务，各执行正常交付和拒收两种情景。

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

