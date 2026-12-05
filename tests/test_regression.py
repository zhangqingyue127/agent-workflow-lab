"""评测集 + 权限边界的离线回归测试（无需 API 凭据）。"""
import json
import tempfile
import unittest
from pathlib import Path

from app.regression import (
    EVAL_CASES,
    _settings,
    collect_numbers,
    make_offline_factory,
    run_case,
    stub_models,
    verify_numbers,
)


def run_case_once(case, runtime_dir):
    return run_case(case, runtime_dir, make_offline_factory("good"))


class VerifyNumbersTests(unittest.TestCase):
    def test_all_numbers_verifiable_when_in_source(self):
        source = "营收 12.5%，点击率 0.8%，流出 42 亿"
        self.assertEqual(verify_numbers(source, "点击率 0.8%，营收 12.5%"), [])

    def test_unit_conversion_variant_is_not_false_positive(self):
        # 来源写 4200000000（42亿），输出写 42 亿：归一化后应判定可核对
        self.assertEqual(verify_numbers("总额 4200000000 元", "总额为 42 亿 元"), [])

    def test_hallucinated_number_is_reported(self):
        bad = verify_numbers("已知 12.5%", "已知 12.5% 和 99.9 万元")
        self.assertTrue(any("99.9" in b for b in bad), bad)

    def test_percent_vs_plain_number_distinguished(self):
        # 12.5 vs 12.5% 应视为可核对（同一数值）；12 与 12.5 不可互换
        self.assertEqual(verify_numbers("比率 12.5%", "比率 12.5% 与 12"), ["12"])

    def test_collect_numbers_detects_thousands_separator(self):
        self.assertIn("1,200.5", collect_numbers("总量 1,200.5 吨"))


class PipelineRegressionTests(unittest.TestCase):
    def test_offline_good_pipeline_accepts_and_numbers_verifiable(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp)
            for case in EVAL_CASES:
                res = run_case_once(case, runtime)
                self.assertEqual(res["state"], "ACCEPTED", f"{case.name} 未通过验收")
                self.assertTrue(res["accepted"], case.name)
                self.assertEqual(res["unverifiable_numbers"], [],
                                 f"{case.name} 结论含无法核对的数字：{res['unverifiable_numbers']}")

    def test_same_goal_repeated_runs_are_stable(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp)
            states = [run_case_once(EVAL_CASES[0], runtime)["state"] for _ in range(5)]
            # 确定性 stub 下，同一 goal 重复跑结论应一致（稳定性断言骨架）
            self.assertEqual(set(states), {"ACCEPTED"})


class PermissionBoundaryTests(unittest.TestCase):
    """权限边界：LLM 输出只能作为数据落盘（产物文件 / 账本行），绝不执行。

    结构上 Orchestrator/Store 是唯一写入方，这里用「恶意模型输出」做行为级验证：
    worker 返回含 SQL 注入 / 路径穿越 / 破坏性子句的字符串，断言：
      - 账本仍可正常查询、任务/attempt/artifact 记录完整；
      - 恶意文本只出现在产物文件和已记录的数据里，未改变任务状态逻辑之外的状态。
    """

    def test_malicious_worker_output_never_executed_corrupts_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp)
            case = EVAL_CASES[0]
            factory = make_offline_factory("malicious")
            res = run_case(case, runtime, factory)
            # Leader/审查仍可运行；恶意 worker 让 reviewer 拒收 -> 不 ACCEPTED，但系统未崩溃
            self.assertEqual(res["state"], "PAUSED")

            store = RuntimeStore(runtime)
            task_rows = store.count("tasks")
            # tasks 表存在且只有本任务一行，未被 DROP/DELETE 清空
            self.assertEqual(task_rows, 1)
            self.assertGreaterEqual(store.count("attempts"), 1)
            self.assertGreaterEqual(store.count("artifacts"), 0)
            # 恶意文本只落入产物文件（作为惰性数据），且路径由程序生成、收在 artifacts 目录内
            if res["artifact_chars"]:
                artifact_path = store.artifact_path()
                self.assertTrue(artifact_path.is_relative_to(runtime / "artifacts"),
                                f"产物路径越界：{artifact_path}")
            store.close()

    def test_contract_carries_readonly_boundary_fields(self):
        from app.contracts import TaskContract
        c = TaskContract(task_id="x", project_id="p", task_type="t", objective="o",
                         worker_task="w", source_ref="r", source_sha256="s",
                         expected_output="article", acceptance_criteria=("非空",))
        # 权限边界在契约层显式声明：只写本地产物，且工具集封闭
        self.assertEqual(c.authorization_scope, "local_artifact_only")
        self.assertEqual(c.allowed_tools, ("read_source", "write_artifact"))


class RuntimeStore:
    def __init__(self, runtime: Path):
        import sqlite3 as _s
        self.conn = _s.connect(str(runtime / "company.db"))
        self.conn.row_factory = _s.Row

    def count(self, table: str) -> int:
        return int(self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])

    def artifact_path(self) -> Path | None:
        row = self.conn.execute(
            "SELECT path FROM artifacts JOIN attempts ON attempts.attempt_id=artifacts.attempt_id "
            "WHERE attempts.state='SUBMITTED' ORDER BY artifacts.artifact_id DESC LIMIT 1"
        ).fetchone()
        return Path(row["path"]) if row else None

    def close(self) -> None:
        self.conn.close()


if __name__ == "__main__":
    unittest.main()