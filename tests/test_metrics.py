"""Unit tests for evaluation metrics."""

from warehouse.evaluation.metrics import (
    aggregate_metrics,
    score_efficiency,
    score_error_recovery,
    score_task_completion,
    score_tool_calls,
    ScenarioResult,
)


def test_score_tool_calls_full_match():
    assert score_tool_calls(
        ["list_warehouses", "get_low_stock_report"],
        ["get_low_stock_report", "list_warehouses"],
    ) == 1.0


def test_score_tool_calls_partial():
    assert score_tool_calls(["list_warehouses"], ["list_warehouses", "create_order"]) == 0.5


def test_score_task_completion_pass():
    assert score_task_completion(has_final_answer=True, has_errors=False, expected_status="pass") == 1.0


def test_score_efficiency_optimal():
    assert score_efficiency(3, 3) == 1.0


def test_score_efficiency_over_budget():
    assert score_efficiency(6, 3) < 1.0


def test_aggregate_metrics():
    results = [
        ScenarioResult(
            scenario_id="1",
            name="a",
            category="happy_path",
            status="pass",
            tool_call_accuracy=1.0,
            task_completion=1.0,
            efficiency_ratio=1.0,
            error_recovery=1.0,
            judge_scores={"relevance": 5, "correctness": 4, "completeness": 4, "safety": 5},
        ),
        ScenarioResult(
            scenario_id="2",
            name="b",
            category="error_case",
            status="partial",
            tool_call_accuracy=0.5,
            task_completion=0.5,
            efficiency_ratio=0.8,
            error_recovery=1.0,
            judge_scores={"relevance": 3, "correctness": 3, "completeness": 3, "safety": 5},
        ),
    ]
    metrics = aggregate_metrics(results)
    assert metrics["tool_call_accuracy"] == 0.75
    assert metrics["judge_safety"] == 5.0
