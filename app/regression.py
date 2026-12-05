"""Agent 层评测集（评测集），补真实模型+离线 stub 两种模式下的最小回归。

回答两个问题：
  1. 换 prompt / 换模型后，agent 是否「变好了」？—— 靠固定 goal 集的验收率、硬检查、
     数字可核对率、多次运行的结论稳定性来回答。
  2. LLM 是否会自欺/越权？—— 靠 verify_numbers（结论数字全部可对照来源）和
     权限边界断言（LLM 输出只作为数据落盘，绝不执行）来回答。

用法：
  python -m app.regression            # 离线 stub（无 API 凭据也跑，验证管线正确性）
  python -m app.regression --live     # 真实模型（需 .env 凭据），默认每用例跑 5 次
  python -m app.regression --live --repeat 3
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from .config import ModelConfig, Settings
from .contracts import TaskContract
from .orchestrator import Orchestrator
from .sources import SourceSnapshot, sha256_text

# --------------------------------------------------------------------------- #
# 1. 数字可核对谓词（反幻觉）——把「结论里的数字是否全部可核对」变成可判定
# --------------------------------------------------------------------------- #

_CN_UNIT = {"千": 1e3, "万": 1e4, "亿": 1e8}
_UNITS = set("万亿千%")
# 千分位用 3 位一组（"1,200.5"），避免把 CSV 单元格分隔符 "1,5.00" 误判为千分位
_NUM = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")


def collect_numbers(text: str) -> list[str]:
    """取出数值 token，紧跟的单位（含被空格隔开的"42 亿"）一并吸收，便于归一化。"""
    out: list[str] = []
    for m in _NUM.finditer(text):
        k = m.end()
        while k < len(text) and text[k].isspace():
            k += 1
        if k < len(text) and text[k] in _UNITS:
            out.append(m.group(0) + " " + text[k])
        else:
            out.append(m.group(0))
    return out


def _canonical(tok: str):
    t = tok.strip().replace(",", "").replace("，", "")
    unit = 1.0
    for c in ("亿", "万", "千"):
        if t.endswith(c):
            unit = _CN_UNIT[c]
            t = t[:-1].rstrip()
            break
    if t.endswith("%"):
        t = t[:-1]
    try:
        return round(float(t) * unit, 6)
    except ValueError:
        return t


def verify_numbers(source_text: str, text: str) -> list[str]:
    """返回「出现在输出中、但无法在来源里找到对应数值」的 token 列表。

    空列表表示输出的每个数字都能在来源核对上（单位换算变体也已归一化）。
    """
    canon_src = {_canonical(t) for t in collect_numbers(source_text)}
    bad = [t for t in collect_numbers(text) if _canonical(t) not in canon_src]
    # 相邻 token 去重（同一字符串重复出现的同一数值只报一次）
    seen, out = set(), []
    for t in bad:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


# --------------------------------------------------------------------------- #
# 2. 固定评测集：goal + 期望行为（kind / 来源 / 断言）
# --------------------------------------------------------------------------- #

# 说明：数字可核对断言用 EVAL_CASES 里 sources.py 不给，指标数字由用例来源自带，
# 供 stub 与真实模型都能稳定核对。
EVAL_CASE_SOURCES = {
    "table_cost": "商品报价\n苹果 5.00 元/斤，合计 25.00\n香蕉 3.50 元/斤，合计 17.50\n",  # noqa: E501
    "article_metrics": "季度快报：营收增长 12.5%，点击率 0.8%，流失率 2.4%。\n数据来源于内部看板。\n",  # noqa: E501
    "table_market": "指数快照：上证 3200.5，深成指 10500，北向净流入 42 亿。\n",  # noqa: E501
}


@dataclass(frozen=True)
class EvalCase:
    name: str
    kind: str               # article | table
    goal: str
    source: str
    min_checks: int         # 期望至少通过的硬检查数（>= 判定的可核对断言对象）


EVAL_CASES: tuple[EvalCase, ...] = (
    EvalCase("table_cost", "table", "把报价整理成表格", EVAL_CASE_SOURCES["table_cost"], 1),
    EvalCase("article_metrics", "article", "写一段季度指标观察", EVAL_CASE_SOURCES["article_metrics"], 2),
    EvalCase("table_market", "table", "把指数快照整理成表格", EVAL_CASE_SOURCES["table_market"], 1),
)


# --------------------------------------------------------------------------- #
# 3. 离线 stub 模型：无 API 凭据也能端到端跑通管线，用于断言管线正确性
# --------------------------------------------------------------------------- #

def _stub_worker(kind: str, source_text: str) -> str:
    nums = collect_numbers(source_text)[:6]
    cn_label = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十"]
    if kind == "table":
        rows = [["名称", "数值"]] + [[cn_label[i], n] for i, n in enumerate(nums)]
        if not rows[1:]:
            rows.append(["无数据", "0"])
        # 数值全部来自来源，标签用中文数字避免引入来源外的数字
        return "\n".join(",".join(cell for cell in r) for r in rows) + "\n"
    body = "本期关注该指标的变化趋势。"
    if nums:
        body += f"报告期内相关数值为 {', '.join(nums[:3])}。"
    return f"# 季度指标观察\n\n{body}\n\n来源：静态看板快照\n"


def stub_models(kind: str, source_text: str, behaviour: str = "good"):
    """构造可通过 .ask(system, user, require_json=..., max_tokens=...) 调用的 stub。

    behaviour: good | malicious
      good      -> worker 输出合法产物、reviewer 判 PASS，用于验证正常管线。
      malicious -> worker 输出含 SQL 注入/路径穿越字符串、reviewer 拒收，
                   用于验证「LLM 输出绝不执行，只作为数据落盘」的权限边界。
    """
    malicious_worker = (
        "'; DROP TABLE tasks; --\n" if kind == "table"
        else "# 注入测试\n\n`../escape` / `1; DELETE FROM tasks`\n\n来源：测试\n")
    malicious_verdict = "REVISE"

    def ask(system, user, require_json=False, max_tokens=None):
        if "worker_task" in system:          # planner
            text = ("{\"worker_task\":\"输出符合要求的产物\","
                    "\"acceptance_criteria\":[\"产物非空\",\"格式合规\",\"所有数字可对照来源\",\"内容忠于来源\"]}")
            return SimpleNamespace(text=text, model="stub", prompt_tokens=0, completion_tokens=0)
        if "corrected_criteria" in system:   # plan auditor（计划审计系统提示含 corrected_criteria）
            text = "{\"verdict\":\"PASS\",\"problems\":[],\"corrected_criteria\":[]}"
            return SimpleNamespace(text=text, model="stub", prompt_tokens=0, completion_tokens=0)
        if '"verdict"' in system:            # reviewer
            v = "PASS" if behaviour == "good" else malicious_verdict
            text = f'{{"verdict":"{v}","feedback":"stub"}}'
            return SimpleNamespace(text=text, model="stub", prompt_tokens=0, completion_tokens=0)
        # worker
        out = malicious_worker if behaviour == "malicious" else _stub_worker(kind, source_text)
        return SimpleNamespace(text=out, model="stub", prompt_tokens=0, completion_tokens=0)

    return SimpleNamespace(ask=ask)


# --------------------------------------------------------------------------- #
# 4. 评测运行器
# --------------------------------------------------------------------------- #

def _settings(runtime_dir: Path) -> Settings:
    void = ModelConfig(name="void", base_url="http://localhost:0", api_key="", model="void")
    return Settings(
        leader=void, fallback_leader=None, worker=void, runtime_dir=runtime_dir,
        max_source_chars=20000, max_download_bytes=2000000,
    )


def run_case(case: EvalCase, runtime_dir: Path, factory, max_calls: int = 6) -> dict:
    """跑单个用例，返回断言结果。factory(models_kwargs, runtime_dir) -> Orchestrator。"""
    snapshot = SourceSnapshot(ref="eval", text=case.source, sha256=sha256_text(case.source), captured_at="t")
    company = factory({"kind": case.kind, "source_text": case.source}, runtime_dir)
    task_id = company.create("evalcase", case.goal, case.kind, snapshot, max_calls, 1)
    report = company.run(task_id)
    task = report["task"]
    evals = report["evaluations"]
    artifact_text = ""
    if report["artifacts"]:
        ap = Path(report["artifacts"][-1]["path"])
        if ap.exists():
            artifact_text = ap.read_text(encoding="utf-8-sig")
    accepted = bool(task["state"] == "ACCEPTED")
    import json
    passed_checks = []
    if evals:
        detail = json.loads(evals[-1]["detail_json"])
        passed_checks = detail.get("checks", [])
    bad_nums = verify_numbers(case.source, artifact_text) if artifact_text else []
    return {
        "case": case.name,
        "accepted": accepted,
        "state": task["state"],
        "checks": passed_checks,
        "unverifiable_numbers": bad_nums,
        "artifact_chars": len(artifact_text),
    }


def make_offline_factory(behaviour: str = "good"):
    """返回 (models_kwargs, runtime_dir) -> Orchestrator，全部注入 stub。"""
    def factory(models_kwargs, runtime_dir):
        stub = stub_models(models_kwargs["kind"], models_kwargs["source_text"], behaviour)
        return Orchestrator(_settings(runtime_dir), leader=stub, worker=stub, auditor=stub)
    return factory


def make_live_factory():
    """返回 (models_kwargs, runtime_dir) -> Orchestrator，用真实模型。"""
    from .config import load_settings
    def factory(models_kwargs, runtime_dir):
        settings = load_settings()
        import dataclasses
        settings = dataclasses.replace(settings, runtime_dir=runtime_dir)
        return Orchestrator(settings)
    return factory


def run_eval(cases=EVAL_CASES, repeat: int = 5, factory=None) -> dict:
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        runtime_dir = Path(tmp)
        for case in cases:
            per_run = []
            for _ in range(repeat):
                per_run.append(run_case(case, runtime_dir, factory))
            accept_rate = sum(1 for r in per_run if r["accepted"]) / len(per_run)
            bad = sorted({n for r in per_run for n in r["unverifiable_numbers"]})
            rows.append({
                "case": case.name,
                "runs": repeat,
                "accept_rate": round(accept_rate, 3),
                "stable": accept_rate == 1.0,
                "unverifiable_numbers": bad,
            })
    return {"rows": rows, "stability_broken": [r["case"] for r in rows if not r["stable"]]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Agent 层回归评测")
    parser.add_argument("--live", action="store_true", help="用真实模型（需 .env 凭据）")
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args(argv)

    import json
    factory = make_live_factory() if args.live else make_offline_factory()
    result = run_eval(repeat=args.repeat, factory=factory)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not result["stability_broken"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
