from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
  task_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, state TEXT NOT NULL,
  contract_json TEXT NOT NULL, source_text TEXT NOT NULL, created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL, error TEXT
);
CREATE TABLE IF NOT EXISTS attempts (
  attempt_id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
  round_no INTEGER NOT NULL, state TEXT NOT NULL, artifact_id INTEGER,
  created_at TEXT NOT NULL, FOREIGN KEY(task_id) REFERENCES tasks(task_id)
);
CREATE TABLE IF NOT EXISTS artifacts (
  artifact_id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
  attempt_id INTEGER NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL,
  format TEXT NOT NULL, accepted INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evaluations (
  evaluation_id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
  attempt_id INTEGER NOT NULL, verdict TEXT NOT NULL, hard_checks_passed INTEGER NOT NULL,
  detail_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS model_calls (
  call_id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
  attempt_id INTEGER, role TEXT NOT NULL, model TEXT NOT NULL,
  prompt_tokens INTEGER NOT NULL, completion_tokens INTEGER NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  event_id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
  event_type TEXT NOT NULL, detail_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS prompt_versions (
  prompt_id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
  project_id TEXT NOT NULL, role TEXT NOT NULL, prompt_kind TEXT NOT NULL,
  content TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS materials (
  material_id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL,
  project_id TEXT NOT NULL, kind TEXT NOT NULL, ref TEXT NOT NULL,
  title TEXT NOT NULL, content TEXT NOT NULL, sha256 TEXT NOT NULL,
  characters INTEGER NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quant_loops (
  loop_id TEXT PRIMARY KEY, status TEXT NOT NULL, trigger TEXT NOT NULL,
  best_score REAL, best_round INTEGER, stop_reason TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quant_rounds (
  round_id INTEGER PRIMARY KEY AUTOINCREMENT, loop_id TEXT NOT NULL, round_no INTEGER NOT NULL,
  params_json TEXT NOT NULL, reason TEXT NOT NULL, status TEXT NOT NULL,
  reject_reason TEXT NOT NULL DEFAULT '', score REAL, metrics_json TEXT,
  verdict TEXT NOT NULL DEFAULT '', judge_reason TEXT NOT NULL DEFAULT '',
  out_dir TEXT NOT NULL DEFAULT '', log_tail TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quant_daily (
  stat_date TEXT PRIMARY KEY, hit15 REAL, hits INTEGER, total INTEGER,
  sessions INTEGER, detail_json TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quant_interventions (
  intervention_id INTEGER PRIMARY KEY AUTOINCREMENT, loop_id TEXT NOT NULL,
  content TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'AWAITING_REPLY',
  response_text TEXT NOT NULL DEFAULT '', response_model TEXT NOT NULL DEFAULT '',
  applied_stage TEXT NOT NULL DEFAULT '', applied_round INTEGER,
  created_at TEXT NOT NULL, responded_at TEXT, applied_at TEXT
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            self._migrate(conn)

    @staticmethod
    def _migrate(conn: sqlite3.Connection) -> None:
        material_columns = {row["name"] for row in conn.execute("PRAGMA table_info(materials)")}
        if "published_at" not in material_columns:
            conn.execute("ALTER TABLE materials ADD COLUMN published_at TEXT NOT NULL DEFAULT ''")
        loop_columns = {row["name"] for row in conn.execute("PRAGMA table_info(quant_loops)")}
        if "resume_count" not in loop_columns:
            conn.execute("ALTER TABLE quant_loops ADD COLUMN resume_count INTEGER NOT NULL DEFAULT 0")
        if "snapshot_json" not in loop_columns:
            conn.execute("ALTER TABLE quant_loops ADD COLUMN snapshot_json TEXT NOT NULL DEFAULT ''")
        intervention_columns = {row["name"] for row in conn.execute("PRAGMA table_info(quant_interventions)")}
        if "response_text" not in intervention_columns:
            conn.execute("ALTER TABLE quant_interventions ADD COLUMN response_text TEXT NOT NULL DEFAULT ''")
        if "response_model" not in intervention_columns:
            conn.execute("ALTER TABLE quant_interventions ADD COLUMN response_model TEXT NOT NULL DEFAULT ''")
        if "responded_at" not in intervention_columns:
            conn.execute("ALTER TABLE quant_interventions ADD COLUMN responded_at TEXT")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def create_task(self, task_id: str, project_id: str, contract: dict, source_text: str) -> None:
        timestamp = now()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO tasks VALUES (?, ?, 'CREATED', ?, ?, ?, ?, NULL)",
                (task_id, project_id, json.dumps(contract, ensure_ascii=False), source_text, timestamp, timestamp),
            )
        self.event(task_id, "task_created", {"state": "CREATED"})

    def task(self, task_id: str) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()

    def list_tasks(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT task_id, project_id, state, created_at, updated_at, error FROM tasks ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]

    def pause(self, task_id: str, reason: str) -> None:
        row = self.task(task_id)
        if not row:
            raise KeyError(task_id)
        if row["state"] in {"ACCEPTED", "PAUSED"}:
            return
        self.transition(task_id, {row["state"]}, "PAUSED", reason)

    def transition(self, task_id: str, expected: set[str], target: str, error: str | None = None) -> None:
        with self.connect() as conn:
            current = conn.execute("SELECT state FROM tasks WHERE task_id=?", (task_id,)).fetchone()
            if current is None:
                raise KeyError(task_id)
            if current["state"] not in expected:
                raise ValueError(f"非法状态迁移：{current['state']} -> {target}")
            conn.execute(
                "UPDATE tasks SET state=?, error=?, updated_at=? WHERE task_id=?",
                (target, error, now(), task_id),
            )
        self.event(task_id, "state_changed", {"from": current["state"], "to": target, "error": error})

    def create_attempt(self, task_id: str, round_no: int) -> int:
        with self.connect() as conn:
            cursor = conn.execute(
                "INSERT INTO attempts(task_id, round_no, state, created_at) VALUES (?, ?, 'RUNNING', ?)",
                (task_id, round_no, now()),
            )
            return int(cursor.lastrowid)

    def next_round(self, task_id: str) -> int:
        with self.connect() as conn:
            row = conn.execute("SELECT COALESCE(MAX(round_no), -1) + 1 FROM attempts WHERE task_id=?", (task_id,)).fetchone()
            return int(row[0])

    def save_artifact(self, task_id: str, attempt_id: int, path: str, digest: str, fmt: str) -> int:
        with self.connect() as conn:
            cursor = conn.execute(
                "INSERT INTO artifacts(task_id, attempt_id, path, sha256, format, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (task_id, attempt_id, path, digest, fmt, now()),
            )
            artifact_id = int(cursor.lastrowid)
            conn.execute("UPDATE attempts SET artifact_id=?, state='SUBMITTED' WHERE attempt_id=?", (artifact_id, attempt_id))
            return artifact_id

    def save_evaluation(self, task_id: str, attempt_id: int, verdict: str, hard: bool, detail: dict) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO evaluations(task_id, attempt_id, verdict, hard_checks_passed, detail_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (task_id, attempt_id, verdict, int(hard), json.dumps(detail, ensure_ascii=False), now()),
            )

    def accept(self, task_id: str, attempt_id: int) -> None:
        with self.connect() as conn:
            conn.execute("UPDATE artifacts SET accepted=1 WHERE attempt_id=?", (attempt_id,))
            conn.execute("UPDATE attempts SET state='ACCEPTED' WHERE attempt_id=?", (attempt_id,))
        self.transition(task_id, {"VERIFYING"}, "ACCEPTED")

    def count_calls(self, task_id: str) -> int:
        with self.connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM model_calls WHERE task_id=?", (task_id,)).fetchone()[0])

    def record_call(self, task_id: str, attempt_id: int | None, role: str, result: Any) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO model_calls(task_id, attempt_id, role, model, prompt_tokens, completion_tokens, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (task_id, attempt_id, role, result.model, result.prompt_tokens, result.completion_tokens, now()),
            )
        row = self.task(task_id)
        self.event(task_id, "model_called", {"project_id": row["project_id"] if row else "unknown", "role": role, "model": result.model, "prompt_tokens": result.prompt_tokens, "completion_tokens": result.completion_tokens})

    def event(self, task_id: str, event_type: str, detail: dict) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO events(task_id, event_type, detail_json, created_at) VALUES (?, ?, ?, ?)",
                (task_id, event_type, json.dumps(detail, ensure_ascii=False), now()),
            )

    def save_prompt(self, task_id: str, project_id: str, role: str, prompt_kind: str, content: str) -> None:
        if prompt_kind not in {"fixed", "dynamic"}:
            raise ValueError(prompt_kind)
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO prompt_versions(task_id, project_id, role, prompt_kind, content, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (task_id, project_id, role, prompt_kind, content, now()),
            )
        self.event(task_id, "prompt_updated", {"project_id": project_id, "role": role, "prompt_kind": prompt_kind})

    def save_material(self, job_id: str, project_id: str, kind: str, ref: str, title: str, content: str, digest: str, published_at: str = "") -> tuple[int, bool]:
        """写入素材库；同一部门下内容相同则复用已有记录，返回 (material_id, 是否新建)。"""
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT material_id FROM materials WHERE project_id=? AND sha256=?",
                (project_id, digest),
            ).fetchone()
            if existing:
                return int(existing["material_id"]), False
            cursor = conn.execute(
                "INSERT INTO materials(job_id, project_id, kind, ref, title, content, sha256, characters, published_at, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (job_id, project_id, kind, ref, title, content, digest, len(content), published_at, now()),
            )
            return int(cursor.lastrowid), True

    def recent_materials(self, limit: int = 12) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT material_id, project_id, kind, ref, title, characters, published_at, created_at "
                "FROM materials ORDER BY material_id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]

    def recent_artifacts(self, limit: int = 60) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT a.artifact_id, a.task_id, a.format, a.accepted, a.created_at, t.project_id "
                "FROM artifacts a JOIN tasks t ON t.task_id = a.task_id "
                "ORDER BY a.artifact_id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]

    def artifact(self, artifact_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT a.*, t.project_id FROM artifacts a JOIN tasks t ON t.task_id = a.task_id WHERE a.artifact_id=?",
                (artifact_id,),
            ).fetchone()
            return dict(row) if row else None

    def latest_prompts(self) -> list[dict[str, Any]]:
        sql = """
        SELECT p.* FROM prompt_versions p
        JOIN (
          SELECT project_id, role, prompt_kind, MAX(prompt_id) AS max_id
          FROM prompt_versions GROUP BY project_id, role, prompt_kind
        ) latest ON latest.max_id = p.prompt_id
        ORDER BY p.project_id, p.role, p.prompt_kind
        """
        with self.connect() as conn:
            return [dict(row) for row in conn.execute(sql)]

    def events_after(self, event_id: int, limit: int = 200) -> list[dict[str, Any]]:
        with self.connect() as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM events WHERE event_id>? ORDER BY event_id LIMIT ?", (event_id, limit))]

    # ---------- 量化优化闭环 ----------
    def create_loop(self, loop_id: str, trigger: str) -> None:
        stamp = now()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO quant_loops(loop_id, status, trigger, best_score, best_round, stop_reason, created_at, updated_at) "
                "VALUES (?, 'RUNNING', ?, NULL, NULL, '', ?, ?)",
                (loop_id, trigger, stamp, stamp),
            )

    def update_loop(self, loop_id: str, status: str | None = None, best_score: float | None = None,
                    best_round: int | None = None, stop_reason: str | None = None,
                    snapshot_json: str | None = None) -> None:
        fields: list[str] = []
        values: list[Any] = []
        for name, value in (("status", status), ("best_score", best_score), ("best_round", best_round),
                            ("stop_reason", stop_reason), ("snapshot_json", snapshot_json)):
            if value is not None:
                fields.append(f"{name}=?")
                values.append(value)
        fields.append("updated_at=?")
        values.extend([now(), loop_id])
        with self.connect() as conn:
            conn.execute(f"UPDATE quant_loops SET {', '.join(fields)} WHERE loop_id=?", values)

    def save_quant_round(self, record: dict[str, Any]) -> int:
        with self.connect() as conn:
            cursor = conn.execute(
                "INSERT INTO quant_rounds(loop_id, round_no, params_json, reason, status, reject_reason, score, "
                "metrics_json, out_dir, log_tail, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record["loop_id"], record["round_no"], json.dumps(record["params"], ensure_ascii=False),
                    record["reason"], record["status"], record.get("reject_reason", ""), record.get("score"),
                    json.dumps(record.get("metrics"), ensure_ascii=False), record.get("out_dir", ""),
                    record.get("log_tail", ""), now(),
                ),
            )
            return int(cursor.lastrowid)

    def judge_quant_round(self, round_id: int, verdict: str, judge_reason: str) -> None:
        with self.connect() as conn:
            conn.execute("UPDATE quant_rounds SET verdict=?, judge_reason=? WHERE round_id=?", (verdict, judge_reason, round_id))

    def bump_loop_resume(self, loop_id: str) -> int:
        """续跑计数 +1，返回累计次数（用于防止崩溃后无限重启）。"""
        with self.connect() as conn:
            conn.execute("UPDATE quant_loops SET resume_count=resume_count+1, updated_at=? WHERE loop_id=?", (now(), loop_id))
            row = conn.execute("SELECT resume_count FROM quant_loops WHERE loop_id=?", (loop_id,)).fetchone()
            return int(row["resume_count"]) if row else 0

    def quant_rounds(self, loop_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM quant_rounds WHERE loop_id=? ORDER BY round_no", (loop_id,)).fetchall()
            return [dict(row) for row in rows]

    def quant_loops(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM quant_loops ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
            return [dict(row) for row in rows]

    def quant_loop(self, loop_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM quant_loops WHERE loop_id=?", (loop_id,)).fetchone()
            return dict(row) if row else None

    def add_quant_intervention(self, loop_id: str, content: str) -> int:
        with self.connect() as conn:
            cursor = conn.execute(
                "INSERT INTO quant_interventions(loop_id, content, status, created_at) VALUES (?, ?, 'AWAITING_REPLY', ?)",
                (loop_id, content, now()),
            )
            return int(cursor.lastrowid)

    def reply_quant_intervention(self, intervention_id: int, response: str, model: str, failed: bool = False) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE quant_interventions SET status=?, response_text=?, response_model=?, responded_at=? WHERE intervention_id=?",
                ("REPLY_FAILED" if failed else "READY", response, model, now(), intervention_id),
            )

    def quant_interventions(self, loop_id: str, pending_only: bool = False) -> list[dict[str, Any]]:
        # PENDING 是旧版本已入队但未应用的数据；READY 是领导已单独回复、可用于后续轮次的数据。
        where = " AND status IN ('PENDING', 'READY')" if pending_only else ""
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM quant_interventions WHERE loop_id=?{where} ORDER BY intervention_id",
                (loop_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def apply_quant_interventions(self, ids: list[int], stage: str, round_no: int) -> None:
        if not ids:
            return
        placeholders = ",".join("?" for _ in ids)
        with self.connect() as conn:
            conn.execute(
                f"UPDATE quant_interventions SET status='APPLIED', applied_stage=?, applied_round=?, applied_at=? "
                f"WHERE intervention_id IN ({placeholders}) AND status IN ('PENDING', 'READY')",
                (stage, round_no, now(), *ids),
            )

    def save_daily_samples(self, samples: list[dict[str, Any]]) -> int:
        """写入每日命中样本（按日期覆盖）。返回写入条数。"""
        stamp = now()
        with self.connect() as conn:
            for row in samples:
                conn.execute(
                    "INSERT INTO quant_daily(stat_date, hit15, hits, total, sessions, detail_json, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(stat_date) DO UPDATE SET hit15=excluded.hit15, hits=excluded.hits, "
                    "total=excluded.total, sessions=excluded.sessions, detail_json=excluded.detail_json",
                    (
                        row["date"], row.get("hit15"), row.get("hits"), row.get("total"),
                        row.get("sessions"), json.dumps(row.get("detail", {}), ensure_ascii=False), stamp,
                    ),
                )
        return len(samples)

    def recent_daily(self, limit: int = 30) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM quant_daily ORDER BY stat_date DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(row) for row in rows]

    def events_for(self, task_id: str, limit: int = 200) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM events WHERE task_id=? ORDER BY event_id LIMIT ?", (task_id, limit)
            ).fetchall()
            return [dict(row) for row in rows]

    def trace_rows(self, task_id: str) -> dict[str, Any]:
        """Read-only export used by TraceGuard; table order makes traces reproducible."""
        with self.connect() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
            return {
                "task": dict(task) if task else None,
                "attempts": [dict(row) for row in conn.execute(
                    "SELECT * FROM attempts WHERE task_id=? ORDER BY attempt_id", (task_id,))],
                "artifacts": [dict(row) for row in conn.execute(
                    "SELECT * FROM artifacts WHERE task_id=? ORDER BY artifact_id", (task_id,))],
                "evaluations": [dict(row) for row in conn.execute(
                    "SELECT * FROM evaluations WHERE task_id=? ORDER BY evaluation_id", (task_id,))],
                "model_calls": [dict(row) for row in conn.execute(
                    "SELECT * FROM model_calls WHERE task_id=? ORDER BY call_id", (task_id,))],
                "events": [dict(row) for row in conn.execute(
                    "SELECT * FROM events WHERE task_id=? ORDER BY event_id", (task_id,))],
            }

    def latest_quant_loop(self) -> dict[str, Any] | None:
        loops = self.quant_loops(1)
        return loops[0] if loops else None

    def dashboard_snapshot(self) -> dict[str, Any]:
        tasks = self.list_tasks(100)
        with self.connect() as conn:
            usage_rows = conn.execute(
                "SELECT t.project_id, COUNT(m.call_id) calls, COALESCE(SUM(m.prompt_tokens+m.completion_tokens),0) tokens "
                "FROM tasks t LEFT JOIN model_calls m ON m.task_id=t.task_id GROUP BY t.project_id"
            ).fetchall()
        loop = self.latest_quant_loop()
        return {
            "tasks": tasks,
            "prompts": self.latest_prompts(),
            "artifacts": self.recent_artifacts(),
            "materials": self.recent_materials(50),
            "usage_by_project": [dict(row) for row in usage_rows],
            "quant_loop": ({**loop, "rounds": self.quant_rounds(loop["loop_id"]),
                            "interventions": self.quant_interventions(loop["loop_id"])} if loop else None),
            "quant_daily": self.recent_daily(20),
            "generated_at": now(),
        }

    def report(self, task_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
            if not task:
                raise KeyError(task_id)
            calls = conn.execute(
                "SELECT COUNT(*) calls, COALESCE(SUM(prompt_tokens),0) prompt_tokens, COALESCE(SUM(completion_tokens),0) completion_tokens FROM model_calls WHERE task_id=?",
                (task_id,),
            ).fetchone()
            artifacts = [dict(row) for row in conn.execute("SELECT * FROM artifacts WHERE task_id=? ORDER BY artifact_id", (task_id,))]
            evaluations = [dict(row) for row in conn.execute("SELECT * FROM evaluations WHERE task_id=? ORDER BY evaluation_id", (task_id,))]
            attempts = [dict(row) for row in conn.execute("SELECT * FROM attempts WHERE task_id=? ORDER BY attempt_id", (task_id,))]
            events = [dict(row) for row in conn.execute("SELECT * FROM events WHERE task_id=? ORDER BY event_id", (task_id,))]
        return {"task": dict(task), "usage": dict(calls), "attempts": attempts, "artifacts": artifacts, "evaluations": evaluations, "events": events}
