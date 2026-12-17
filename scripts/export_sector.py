"""Export display fields from a local sector research archive; no live services needed."""
import argparse
import json
import re
import sqlite3
from collections import defaultdict
from pathlib import Path
from statistics import median

import pyarrow.parquet as pq
from sector_structure import structure_snapshot


def export(runtime):
    def records(name, columns):
        return pq.read_table(runtime / name, columns=columns.split()).to_pylist()

    def dated(rows):
        groups = defaultdict(list)
        for row in rows:
            groups[str(row.pop("day"))].append(row)
        return groups

    industries = dated(records("daily_metrics.parquet", "day industry n_cons ret_day_bp breadth_close topk_share hhi first_hit_mi follow_ratio lag_median"))
    concepts = records("concept_daily.parquet", "day n_concepts n_hot n_edges trigger_concept trigger_mi is_open n_open open_ratio intraday_follow_count intraday_lag_median")
    edges = dated(records("concept_edges.parquet", "day leader follower best_k best_corr"))
    for day, rows in edges.items():
        edges[day] = sorted(rows, key=lambda r: r["best_corr"], reverse=True)[:12]
    report = json.loads((runtime / "predict_rf_summary.json").read_text("utf-8"))
    rf = {k: report[k] for k in ("n_days", "n_samples", "generated_at", "split_day", "xs", "rf", "global", "daily")}
    conn = sqlite3.connect((runtime / "ledger.db").resolve().as_uri()+"?mode=ro", uri=True)
    try:
        checks = conn.execute("""SELECT r.day, r.injected, f.check_name, count(*), sum(f.passed)
                     FROM findings f JOIN runs r USING(run_id) GROUP BY 1,2,3 ORDER BY 1,2,3""").fetchall()
        rules = conn.execute("SELECT check_name, count(*), sum(active) FROM rules GROUP BY 1 ORDER BY 1").fetchall()
        candidates = []
        for table in ("candidates", "feature_candidates"):
            candidates.extend([table, verdict, n] for verdict, n in conn.execute("SELECT verdict,count(*) FROM "+table+" GROUP BY 1"))
    finally:
        conn.close()
    runs = []
    for file in sorted((runtime/"agent_runs").glob("*.json")):
        rec = json.loads(file.read_text("utf-8"))
        names = [step["tool"] for step in rec.get("steps", []) if step.get("tool")]
        assert all(re.fullmatch(r"[a-z_0-9]+", name) for name in names)
        runs.append([rec["status"], rec.get("n_tool_calls"), rec.get("repairs"), (rec.get("usage") or {}).get("total_tokens"), names])
    groups = defaultdict(list)
    for file in sorted((runtime/"agent_ablation").glob("*.json")):
        for case in json.loads(file.read_text("utf-8"))["rows"]:
            for group, entry in case["entries"].items():
                groups[group].append(entry)
    ablation = []
    for group, entries in sorted(groups.items()):
        valid = [x for x in entries if x.get("status")=="ok"]
        tokens = [x["tokens"] for x in valid if isinstance(x.get("tokens"),(int,float))]
        ablation.append([group,len(entries),len(valid),sum(x.get("facts_hit",0) or 0 for x in valid),sum(x.get("facts_total",0) or 0 for x in valid),median(tokens) if tokens else None])
    structure = structure_snapshot(runtime / "cache" / "linkage_panel.parquet", industries)
    return dict(structure=structure, industries=industries, concepts=concepts, edges=edges, rf=rf, checks=checks,
                rules=rules, candidates=candidates, runs=runs, ablation=ablation)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("runtime", type=Path)
    data = export(parser.parse_args().runtime)
    output = Path(__file__).resolve().parents[1]/"docs"/"sector"/"archive.json"
    output.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, default=str, separators=(",", ":")), "utf-8")
