# Evaluation Harness & Agent Judging

GradeLLM supports deterministic rule DSLs, sandboxed test suites, LLM-as-a-judge panels, and agent-as-a-judge (`AgentHarness`, `LangGraphJudge`, `AgenticJudge`).

## Offline Golden Benchmark

Run the offline benchmark suite against versioned fixtures:

```bash
cd backend
python manage.py run_eval_benchmark --judge heuristic --fixtures tests/fixtures/benchmarks
```

Reports `mae`, `pass_fail_accuracy`, `range_accuracy`, `citation_grounding_rate`, `avg_tokens`, and `avg_cost_usd`, and exits non-zero on regression.
