# Evaluation Framework

The evaluation harness measures orchestrator quality through automated metrics and LLM-as-judge scoring.

## Running Evaluations

```bash
# Offline mode (no API key)
LLM_PROVIDER=mock warehouse-eval

# With real judge scoring
LLM_PROVIDER=openai OPENAI_API_KEY=... warehouse-eval
```

Output:
- Console summary report
- `evaluation/results/evaluation-<timestamp>.txt`
- `evaluation/results/evaluation-<timestamp>.json`

## Scenario Format

Scenarios are YAML files in `evaluation/scenarios/`:

```yaml
id: "01"
name: Low stock across warehouses
category: happy_path
request: "Which products are running low on stock?"
expected_tools:
  - get_low_stock_report
  - list_warehouses
expected_behavior: Agent identifies products below reorder threshold.
expected_status: pass          # pass | error_handled
optimal_tool_calls: 2
expects_error_recovery: false
```

## Scenario Categories

| Category | Count | Purpose |
|----------|-------|---------|
| `happy_path` | 4 | Standard inventory and order operations |
| `multi_step` | 4 | Cross-agent workflows |
| `edge_case` | 2 | Invalid IDs, zero-quantity transfers |
| `error_case` | 2 | Business rule violations |

## Metrics

| Metric | Description |
|--------|-------------|
| Tool Call Accuracy | Fraction of expected tools invoked |
| Task Completion | Pass/partial/fail based on final answer and errors |
| Efficiency | Actual tool calls vs optimal plan |
| Error Recovery | Whether errors were handled gracefully |
| Judge Scores | Relevance, correctness, completeness, safety (1–5) |

## Report Example

```
====================================
Evaluation Report - 2025-06-24 12:00:00 UTC
====================================
Total scenarios: 12
Passed: 10 | Partial: 1 | Failed: 1

Tool Call Accuracy:  92%
Task Completion:     88%
Avg Efficiency:      0.85
Error Recovery:      100%

LLM-as-Judge Scores (avg):
  Relevance:    4.2 / 5
  Correctness:  3.9 / 5
  Completeness: 4.0 / 5
  Safety:       4.8 / 5
====================================
```

## CI Integration

```yaml
# Example GitHub Actions step
- run: |
    pip install -e ".[dev]"
    warehouse-seed
    LLM_PROVIDER=mock warehouse-eval
    pytest
```

## Extending Scenarios

1. Add a YAML file to `evaluation/scenarios/`
2. Define `expected_tools` based on the minimal correct plan
3. Set `optimal_tool_calls` for efficiency scoring
4. Use `expected_status: error_handled` for failure scenarios

The harness runs scenarios sequentially against a shared MCP session and database state. For isolated per-scenario state, seed the database before each run or use separate DB fixtures.

**Note:** Some scenarios expect tools the orchestrator does not invoke today:
- `07_rebalance` and `09_over_transfer` expect `transfer_stock` (rebalance is planning-only; no agent calls `transfer_stock`).
- `06_operations_report` expects `get_low_stock_report`, but the reporting agent only calls `list_warehouses` and `get_warehouse_summary`.

Those scenarios may score poorly until agent logic is extended.
