from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class TaskContract:
    task_id: str
    project_id: str
    task_type: str
    objective: str
    worker_task: str
    source_ref: str
    source_sha256: str
    expected_output: str
    acceptance_criteria: tuple[str, ...]
    allowed_tools: tuple[str, ...] = ("read_source", "write_artifact")
    authorization_scope: str = "local_artifact_only"
    max_model_calls: int = 5
    max_repair_rounds: int = 1
    workflow_version: str = "minimal-loop-v2"
    evaluation_version: str = "deterministic-checks-v1"
    prompt_version: str = "roles-v1"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ModelResult:
    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class EvaluationResult:
    verdict: str
    hard_checks_passed: bool
    checks: list[dict[str, Any]] = field(default_factory=list)
    feedback: str = ""
