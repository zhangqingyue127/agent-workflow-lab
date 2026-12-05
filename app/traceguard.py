from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path
from statistics import fmean, stdev
from typing import Any, Callable, Iterable, Protocol


@dataclass(frozen=True)
class EvidenceNode:
    """One replayable or reusable piece of evidence in an agent trajectory."""

    node_id: str
    kind: str
    role: str
    status: str = "unknown"  # pass | fail | unknown
    cost: float = 1.0
    replayable: bool = True
    reusable: bool = False
    evidence_strength: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)
    diagnosable: bool = True


@dataclass(frozen=True)
class EvidenceEdge:
    source: str
    target: str
    relation: str = "depends_on"


@dataclass
class EvidenceGraph:
    nodes: dict[str, EvidenceNode]
    edges: list[EvidenceEdge]

    def __post_init__(self) -> None:
        missing = {
            endpoint
            for edge in self.edges
            for endpoint in (edge.source, edge.target)
            if endpoint not in self.nodes
        }
        if missing:
            raise ValueError(f"edge references missing nodes: {sorted(missing)}")
        self.topological_order()  # fail closed on cycles

    def children(self, node_id: str) -> set[str]:
        return {edge.target for edge in self.edges if edge.source == node_id}

    def parents(self, node_id: str) -> set[str]:
        return {edge.source for edge in self.edges if edge.target == node_id}

    def descendants(self, node_id: str) -> set[str]:
        seen: set[str] = set()
        pending = list(self.children(node_id))
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            pending.extend(self.children(current) - seen)
        return seen

    def topological_order(self) -> list[str]:
        indegree = {node_id: 0 for node_id in self.nodes}
        for edge in self.edges:
            indegree[edge.target] += 1
        ready = sorted(node_id for node_id, degree in indegree.items() if degree == 0)
        order: list[str] = []
        while ready:
            node_id = ready.pop(0)
            order.append(node_id)
            for child in sorted(self.children(node_id)):
                indegree[child] -= 1
                if indegree[child] == 0:
                    ready.append(child)
                    ready.sort()
        if len(order) != len(self.nodes):
            raise ValueError("evidence graph must be acyclic")
        return order

    def recovery_closure(self, roots: Iterable[str], reuse_checkpoints: bool = True) -> tuple[str, ...]:
        """Nodes to rerun; verified reusable descendants are retained as checkpoints."""
        selected = set(roots)
        pending = list(roots)
        while pending:
            current = pending.pop()
            for child in self.children(current):
                node = self.nodes[child]
                if child in selected or (reuse_checkpoints and node.reusable and node.status == "pass"):
                    continue
                selected.add(child)
                pending.append(child)
        return tuple(node_id for node_id in self.topological_order() if node_id in selected)


class ReplayOracle(Protocol):
    def __call__(self, repaired_nodes: frozenset[str], seed: int) -> float:
        """Return task utility in [0, 1] after replacing selected nodes by healthy outputs."""


@dataclass(frozen=True)
class Attribution:
    node_id: str
    static_prior: float
    counterfactual_gain: float
    gain_ci95: float
    success_rate: float
    recovery_cost: float
    score: float


@dataclass(frozen=True)
class RecoveryPlan:
    repair_roots: tuple[str, ...]
    replay_nodes: tuple[str, ...]
    expected_utility: float
    success_rate: float
    total_cost: float
    seeds: tuple[int, ...]


@dataclass(frozen=True)
class AblationConfig:
    use_graph_prior: bool = True
    use_counterfactual: bool = True
    normalize_cost: bool = True
    reuse_checkpoints: bool = True


def _mean_ci(values: list[float]) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    if len(values) == 1:
        return values[0], 0.0
    return fmean(values), 1.96 * stdev(values) / math.sqrt(len(values))


class TraceGuard:
    """Graph prior + counterfactual replay + minimum-cost selective recovery."""

    def __init__(self, graph: EvidenceGraph, oracle: ReplayOracle, ablation: AblationConfig | None = None):
        self.graph = graph
        self.oracle = oracle
        self.ablation = ablation or AblationConfig()

    def static_prior(self, node_id: str) -> float:
        node = self.graph.nodes[node_id]
        failure = {"fail": 1.0, "unknown": 0.35, "pass": 0.0}.get(node.status, 0.35)
        descendants = self.graph.descendants(node_id)
        reach = len(descendants) / max(1, len(self.graph.nodes) - 1)
        failed_children = sum(self.graph.nodes[n].status == "fail" for n in descendants)
        propagation = failed_children / max(1, len(descendants))
        weak_evidence = 1.0 - min(1.0, max(0.0, node.evidence_strength))
        return min(1.0, 0.50 * failure + 0.25 * propagation + 0.15 * reach + 0.10 * weak_evidence)

    def rank(self, seeds: Iterable[int] = range(5), success_threshold: float = 0.999) -> list[Attribution]:
        seed_list = tuple(seeds)
        baseline = [self.oracle(frozenset(), seed) for seed in seed_list]
        rows: list[Attribution] = []
        for node_id in self.graph.topological_order():
            node = self.graph.nodes[node_id]
            if not node.diagnosable:
                continue
            repaired = [self.oracle(frozenset({node_id}), seed) for seed in seed_list]
            gains = [after - before for before, after in zip(baseline, repaired)] if self.ablation.use_counterfactual else [0.0 for _ in seed_list]
            gain, ci = _mean_ci(gains)
            success_rate = sum(value >= success_threshold for value in repaired) / max(1, len(repaired))
            prior = self.static_prior(node_id) if self.ablation.use_graph_prior else 0.0
            cost = sum(self.graph.nodes[n].cost for n in self.graph.recovery_closure((node_id,), self.ablation.reuse_checkpoints))
            confidence = max(0.0, gain - ci)
            # Counterfactual evidence must dominate.  The graph prior only breaks
            # ties when replay cannot distinguish interacting/latent faults.
            divisor = max(cost, 1.0) if self.ablation.normalize_cost else 1.0
            score = 0.90 * confidence / divisor + 0.10 * prior
            rows.append(Attribution(node_id, prior, gain, ci, success_rate, cost, score))
        return sorted(rows, key=lambda row: (-row.score, -row.counterfactual_gain, row.node_id))

    def minimal_recovery(
        self,
        seeds: Iterable[int] = range(5),
        success_threshold: float = 0.999,
        required_success_rate: float = 0.8,
        max_roots: int = 3,
        candidate_limit: int = 8,
    ) -> RecoveryPlan | None:
        seed_list = tuple(seeds)
        candidates = [row.node_id for row in self.rank(seed_list, success_threshold)[:candidate_limit]]
        feasible: list[RecoveryPlan] = []
        for size in range(1, min(max_roots, len(candidates)) + 1):
            for roots in itertools.combinations(candidates, size):
                closure = self.graph.recovery_closure(roots, self.ablation.reuse_checkpoints)
                repaired = frozenset(roots)
                utilities = [self.oracle(repaired, seed) for seed in seed_list]
                rate = sum(value >= success_threshold for value in utilities) / max(1, len(utilities))
                if rate < required_success_rate:
                    continue
                cost = sum(self.graph.nodes[node_id].cost for node_id in closure)
                feasible.append(RecoveryPlan(roots, closure, fmean(utilities), rate, cost, seed_list))
            if feasible:
                break
        if not feasible:
            return None
        return min(feasible, key=lambda plan: (plan.total_cost, len(plan.replay_nodes), -plan.expected_utility, plan.repair_roots))


def graph_fingerprint(graph: EvidenceGraph) -> str:
    payload = {
        "nodes": [asdict(graph.nodes[key]) for key in sorted(graph.nodes)],
        "edges": [asdict(edge) for edge in sorted(graph.edges, key=lambda e: (e.source, e.target, e.relation))],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def synthetic_graph() -> EvidenceGraph:
    nodes = {
        "source": EvidenceNode("source", "input", "environment", "pass", 0.0, False, True),
        "plan": EvidenceNode("plan", "model_call", "planner", "pass", 1.0),
        "audit": EvidenceNode("audit", "model_call", "plan_auditor", "pass", 1.0),
        "work": EvidenceNode("work", "model_call", "worker", "fail", 3.0),
        "artifact": EvidenceNode("artifact", "artifact", "worker", "fail", 0.2),
        "check": EvidenceNode("check", "hard_check", "program", "fail", 0.1),
        "review": EvidenceNode("review", "evaluation", "reviewer", "fail", 1.0),
    }
    edges = [
        EvidenceEdge("source", "plan"), EvidenceEdge("plan", "audit"),
        EvidenceEdge("audit", "work"), EvidenceEdge("source", "work"),
        EvidenceEdge("work", "artifact"), EvidenceEdge("artifact", "check"),
        EvidenceEdge("artifact", "review"), EvidenceEdge("check", "review"),
    ]
    return EvidenceGraph(nodes, edges)


def synthetic_oracle(true_faults: set[str], noise: float = 0.0) -> ReplayOracle:
    def replay(repaired_nodes: frozenset[str], seed: int) -> float:
        rng = random.Random(seed)
        unresolved = true_faults - set(repaired_nodes)
        utility = 1.0 if not unresolved else 0.0
        return min(1.0, max(0.0, utility + rng.uniform(-noise, noise)))
    return replay


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TraceGuard counterfactual failure attribution demo")
    parser.add_argument("--seeds", type=int, default=10)
    args = parser.parse_args(argv)
    graph = synthetic_graph()
    guard = TraceGuard(graph, synthetic_oracle({"work"}))
    result = {
        "graph_sha256": graph_fingerprint(graph),
        "ranking": [asdict(row) for row in guard.rank(range(args.seeds))],
        "recovery": asdict(plan) if (plan := guard.minimal_recovery(range(args.seeds))) else None,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
