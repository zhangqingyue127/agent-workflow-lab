from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from .config import load_settings
from .orchestrator import Orchestrator
from .sources import load_source
from .store import Store


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="可恢复、可审计的最小双 Agent 闭环")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="创建并执行新任务")
    run.add_argument("--project", default="default")
    run.add_argument("--goal", required=True)
    run.add_argument("--source", required=True, help="网页 URL 或 UTF-8 文本/CSV 文件")
    run.add_argument("--kind", choices=["article", "table"], required=True)
    run.add_argument("--max-model-calls", type=int, default=7, help="首次通过用4次（规划、计划审计、执行、验收）；一次返工最多用6次")
    run.add_argument("--max-repairs", type=int, choices=[0, 1], default=1)
    resume = commands.add_parser("resume", help="恢复暂停或中断的任务")
    resume.add_argument("task_id")
    status = commands.add_parser("status", help="查看任务、产物、验收和 token 记录")
    status.add_argument("task_id")
    listing = commands.add_parser("list", help="列出最近任务；不需要模型凭据")
    listing.add_argument("--limit", type=int, default=20)
    pause = commands.add_parser("pause", help="暂停任务；不需要模型凭据")
    pause.add_argument("task_id")
    pause.add_argument("--reason", default="用户手动暂停")
    return parser


def compact_report(report: dict) -> dict:
    task = report["task"]
    return {
        "task_id": task["task_id"], "state": task["state"], "error": task["error"],
        "usage": report["usage"],
        "attempts": report["attempts"],
        "artifacts": [{"path": x["path"], "sha256": x["sha256"], "accepted": bool(x["accepted"])} for x in report["artifacts"]],
        "evaluations": [{"verdict": x["verdict"], "hard_checks_passed": bool(x["hard_checks_passed"]), "detail": json.loads(x["detail_json"])} for x in report["evaluations"]],
        "events": [{"type": x["event_type"], "detail": json.loads(x["detail_json"]), "at": x["created_at"]} for x in report["events"]],
    }


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command in {"status", "list", "pause"}:
            load_dotenv()
            store = Store(Path(os.getenv("RUNTIME_DIR", ".runtime")) / "company.db")
            if args.command == "list":
                print(json.dumps(store.list_tasks(args.limit), ensure_ascii=False, indent=2))
                return 0
            if args.command == "pause":
                store.pause(args.task_id, args.reason)
                print(json.dumps({"task_id": args.task_id, "state": "PAUSED", "reason": args.reason}, ensure_ascii=False, indent=2))
                return 0
            report = store.report(args.task_id)
            print(json.dumps(compact_report(report), ensure_ascii=False, indent=2))
            return 0 if report["task"]["state"] == "ACCEPTED" else 2
        settings = load_settings()
        company = Orchestrator(settings)
        if args.command == "run":
            snapshot = load_source(args.source, settings.max_source_chars, settings.max_download_bytes)
            task_id = company.create(args.project, args.goal, args.kind, snapshot, args.max_model_calls, args.max_repairs)
            report = company.run(task_id)
        elif args.command == "resume":
            report = company.run(args.task_id)
        print(json.dumps(compact_report(report), ensure_ascii=False, indent=2))
        return 0 if report["task"]["state"] == "ACCEPTED" else 2
    except Exception as exc:
        print(f"ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
