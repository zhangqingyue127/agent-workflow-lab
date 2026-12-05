"""Rebuild the public demonstration from the included offline fixtures."""
import json
import tempfile
from dataclasses import asdict
from pathlib import Path

from app.regression import EVAL_CASES, make_offline_factory, run_case
from app.traceguard import TraceGuard, synthetic_graph, synthetic_oracle


def main():
    graph = synthetic_graph()
    seeds = range(10)
    guard = TraceGuard(graph, synthetic_oracle({"work"}))
    plan = guard.minimal_recovery(seeds)
    assert plan is not None
    cases = []
    with tempfile.TemporaryDirectory() as directory:
        for case in EVAL_CASES:
            for mode in ("good", "malicious"):
                result = run_case(case, Path(directory), make_offline_factory(mode))
                cases.append({"goal": case.goal, "mode": mode, **result})
    data = {
        "cases": cases,
        "nodes": graph.topological_order(),
        "ranking": [asdict(row) for row in guard.rank(seeds)],
        "recovery": asdict(plan),
        "full_cost": sum(node.cost for node in graph.nodes.values() if node.replayable),
    }
    target = Path(__file__).resolve().parents[1] / "docs" / "results.js"
    target.write_text("const results = " + json.dumps(data, ensure_ascii=False, indent=2) + ";\n", encoding="utf-8")


if __name__ == "__main__":
    main()
