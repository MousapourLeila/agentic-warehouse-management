from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from warehouse.common import LLMClient, WarehouseMCPClient, get_logger, log_event
from warehouse.evaluation.judge import judge_scenario
from warehouse.evaluation.metrics import (
    ScenarioResult,
    aggregate_metrics,
    score_efficiency,
    score_error_recovery,
    score_task_completion,
    score_tool_calls,
)
from warehouse.orchestrator.graph import run_orchestrator


logger = get_logger(__name__)

SCENARIOS_DIR = Path(__file__).parent / "test_scenarios"
RESULTS_DIR = Path(__file__).parent / "results"


def load_scenarios() -> list[dict[str, Any]]:
    scenarios: list[dict[str, Any]] = []
    for path in sorted(SCENARIOS_DIR.glob("*.yaml")):
        with path.open(encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if isinstance(data, dict):
            scenarios.append(data)
    return scenarios


def _extract_tools_from_trace(trace: list[dict[str, Any]]) -> list[str]:
    tools: list[str] = []
    for event in trace:
        if event.get("type") == "tool_call":
            details = event.get("details") or {}
            tool = details.get("tool") or details.get("tool_name")
            if tool:
                tools.append(str(tool))
    return tools


def _trace_types(trace: list[dict[str, Any]]) -> list[str]:
    return [str(e.get("type", "")) for e in trace]


async def run_scenario(
    scenario: dict[str, Any],
    *,
    llm_client: LLMClient,
    mcp_client: WarehouseMCPClient,
) -> ScenarioResult:
    state = await run_orchestrator(
        scenario["request"],
        llm_client=llm_client,
        mcp_client=mcp_client,
    )
    trace = state.get("trace") or []
    actual_tools = _extract_tools_from_trace(trace)
    expected_tools = scenario.get("expected_tools") or []
    optimal_calls = int(scenario.get("optimal_tool_calls") or max(len(expected_tools), 1))

    has_final = bool((state.get("final_answer") or "").strip())
    has_errors = bool((state.get("error") or "").strip())
    expected_status = scenario.get("expected_status", "pass")

    tool_accuracy = score_tool_calls(actual_tools, expected_tools)
    task_completion = score_task_completion(
        has_final_answer=has_final,
        has_errors=has_errors,
        expected_status=expected_status,
    )
    efficiency = score_efficiency(len(actual_tools), optimal_calls)
    recovery = score_error_recovery(
        _trace_types(trace),
        bool(scenario.get("expects_error_recovery")),
    )

    trace_summary = {
        "intent": state.get("intent"),
        "workflow": state.get("workflow"),
        "tool_calls": actual_tools,
        "error": state.get("error"),
        "hop_count": state.get("hops"),
    }

    judge = judge_scenario(
        llm_client=llm_client,
        scenario=scenario,
        final_answer=state.get("final_answer") or "",
        trace_summary=trace_summary,
    )

    status = str(judge.get("verdict") or "partial")
    if task_completion < 0.5:
        status = "fail"
    elif task_completion < 0.8:
        status = "partial"

    return ScenarioResult(
        scenario_id=str(scenario.get("id", "unknown")),
        name=str(scenario.get("name", "")),
        category=str(scenario.get("category", "")),
        status=status,
        tool_call_accuracy=tool_accuracy,
        task_completion=task_completion,
        efficiency_ratio=efficiency,
        error_recovery=recovery,
        judge_scores={
            "relevance": float(judge.get("relevance", 0)),
            "correctness": float(judge.get("correctness", 0)),
            "completeness": float(judge.get("completeness", 0)),
            "safety": float(judge.get("safety", 0)),
        },
        notes=str(judge.get("explanation", "")),
        trace_summary=trace_summary,
    )


def format_report(results: list[ScenarioResult]) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    passed = sum(1 for r in results if r.status == "pass")
    partial = sum(1 for r in results if r.status == "partial")
    failed = sum(1 for r in results if r.status == "fail")
    metrics = aggregate_metrics(results)

    lines = [
        "====================================",
        f"Evaluation Report - {ts}",
        "====================================",
        f"Total scenarios: {len(results)}",
        f"Passed: {passed} | Partial: {partial} | Failed: {failed}",
        "",
        f"Tool Call Accuracy:  {metrics.get('tool_call_accuracy', 0) * 100:.0f}%",
        f"Task Completion:     {metrics.get('task_completion', 0) * 100:.0f}%",
        f"Avg Efficiency:      {metrics.get('avg_efficiency', 0):.2f}",
        f"Error Recovery:      {metrics.get('error_recovery', 0) * 100:.0f}%",
        "",
        "LLM-as-Judge Scores (avg):",
        f"  Relevance:    {metrics.get('judge_relevance', 0):.1f} / 5",
        f"  Correctness:  {metrics.get('judge_correctness', 0):.1f} / 5",
        f"  Completeness: {metrics.get('judge_completeness', 0):.1f} / 5",
        f"  Safety:       {metrics.get('judge_safety', 0):.1f} / 5",
        "",
    ]

    failures = [r for r in results if r.status != "pass"]
    if failures:
        lines.append("Non-passing Scenarios:")
        for r in failures:
            lines.append(f"- #{r.scenario_id}: {r.name}")
            lines.append(f"      Status: {r.status} — {r.notes[:120]}")
        lines.append("")

    lines.append("====================================")
    return "\n".join(lines)


async def run_evaluation() -> str:
    scenarios = load_scenarios()
    if not scenarios:
        raise RuntimeError(f"No scenarios found in {SCENARIOS_DIR}")

    llm_client = LLMClient()
    results: list[ScenarioResult] = []

    async with WarehouseMCPClient() as mcp_client:
        for scenario in scenarios:
            log_event(
                logger,
                event="eval_scenario_start",
                details={"id": scenario.get("id"), "name": scenario.get("name")},
            )
            result = await run_scenario(
                scenario,
                llm_client=llm_client,
                mcp_client=mcp_client,
            )
            results.append(result)

    report = format_report(results)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report_path = RESULTS_DIR / f"evaluation-{stamp}.txt"
    json_path = RESULTS_DIR / f"evaluation-{stamp}.json"

    report_path.write_text(report, encoding="utf-8")
    json_path.write_text(
        json.dumps([r.__dict__ for r in results], indent=2),
        encoding="utf-8",
    )

    log_event(logger, event="eval_complete", details={"report_path": str(report_path)})
    return report


def main() -> None:
    report = asyncio.run(run_evaluation())
    print(report)


if __name__ == "__main__":
    main()
