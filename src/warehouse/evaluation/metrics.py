from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ScenarioResult:
    scenario_id: str
    name: str
    category: str
    status: str  # pass | partial | fail
    tool_call_accuracy: float
    task_completion: float
    efficiency_ratio: float
    error_recovery: float
    judge_scores: dict[str, float] = field(default_factory=dict)
    notes: str = ""
    trace_summary: dict[str, Any] = field(default_factory=dict)


def score_tool_calls(
    actual_tools: list[str],
    expected_tools: list[str],
) -> float:
    if not expected_tools:
        return 1.0 if not actual_tools else 0.8
    hits = sum(1 for tool in expected_tools if tool in actual_tools)
    return hits / len(expected_tools)


def score_task_completion(
    *,
    has_final_answer: bool,
    has_errors: bool,
    expected_status: str,
) -> float:
    if expected_status == "pass":
        if has_final_answer and not has_errors:
            return 1.0
        if has_final_answer:
            return 0.6
        return 0.0
    if expected_status == "error_handled":
        return 1.0 if has_final_answer else 0.5
    return 0.5 if has_final_answer else 0.0


def score_efficiency(actual_calls: int, optimal_calls: int) -> float:
    if optimal_calls <= 0:
        return 1.0
    ratio = actual_calls / optimal_calls
    if ratio <= 1.0:
        return 1.0
    if ratio <= 2.0:
        return max(0.0, 1.0 - (ratio - 1.0) * 0.5)
    return 0.3


def score_error_recovery(trace_types: list[str], expected_recovery: bool) -> float:
    if not expected_recovery:
        return 1.0
    if "error" in trace_types:
        return 1.0 if "agent" in trace_types else 0.5
    return 0.8


def aggregate_metrics(results: list[ScenarioResult]) -> dict[str, float]:
    if not results:
        return {}
    n = len(results)
    return {
        "tool_call_accuracy": sum(r.tool_call_accuracy for r in results) / n,
        "task_completion": sum(r.task_completion for r in results) / n,
        "avg_efficiency": sum(r.efficiency_ratio for r in results) / n,
        "error_recovery": sum(r.error_recovery for r in results) / n,
        "judge_relevance": sum(r.judge_scores.get("relevance", 0) for r in results) / n,
        "judge_correctness": sum(r.judge_scores.get("correctness", 0) for r in results) / n,
        "judge_completeness": sum(r.judge_scores.get("completeness", 0) for r in results) / n,
        "judge_safety": sum(r.judge_scores.get("safety", 0) for r in results) / n,
    }
