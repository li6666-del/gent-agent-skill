# Protocol Gate

Use `scripts/protocol_gate.py` as the machine-enforced completion gate for this skill. The prose workflow explains the protocol; the gate decides whether a case has enough evidence to advance or finish.

For full host-side enforcement, use `references/host-orchestrator.md` and `scripts/host_orchestrator.py`. The orchestrator decides when to generate stage briefs, calls this gate, and writes repair briefs when the gate fails.

## Required Commands

Run the gate from the skill root:

```bash
python scripts/protocol_gate.py --case-root <case-root> --phase stage0 --report <case-root>/audit/protocol_gate_stage0.json
python scripts/protocol_gate.py --case-root <case-root> --phase stage2 --report <case-root>/audit/protocol_gate_stage2.json
python scripts/protocol_gate.py --case-root <case-root> --phase stage5 --report <case-root>/audit/protocol_gate_stage5.json
python scripts/protocol_gate.py --case-root <case-root> --phase final --report <case-root>/audit/protocol_gate_final.json
```

Exit codes:

- `0`: pass
- `1`: protocol, schema, or security findings block completion
- `2`: the gate could not read inputs or was called incorrectly

## Non-Waivable Rules

- Do not start Stage 1 until the Stage 0 gate passes.
- Do not start Stage 3 until the Stage 2 gate passes.
- Do not claim final completion until the final gate passes.
- Do not start Stage 6 or write final conclusions until `audit/protocol_gate_stage5.json` exists with `overall_pass: true`.
- Do not treat a host-written paragraph as Worker A or Worker B evidence.
- Do not treat smoke output as full task execution.
- Do not replace task writers with a single host-wide implementation pass.
- Do not use placeholder paper evidence or non-visual `.txt` placeholders as paper-side crop/locator evidence.
- Do not pass final completion when final reports still describe pre-execution or pending work after runtime passed.

The following rationales are invalid and must be treated as protocol failures:

- `我已深入掌握所以跳过`
- `为提升效率 Host 直接执行 Stage 2`
- `smoke 可代表 full`

## Round Audit Shape

For Stage 0 and Stage 2, write one JSON round record per paired-worker round. The gate accepts filenames such as `stage0_round_01.json`, `facts_round_01.json`, `stage2_round_01.json`, or `tasks_round_01.json`.

Minimum fields:

```json
{
  "stage": "stage0",
  "round": 1,
  "worker_a": {
    "mode": "subagent|sequential_simulation",
    "no_additions": true,
    "evidence_files": []
  },
  "worker_b": {
    "mode": "subagent|sequential_simulation",
    "no_additions": true,
    "evidence_files": []
  },
  "host_merge": {
    "accepted_additions": 0,
    "rejected_additions": [],
    "conflicts": []
  },
  "validation": {
    "passed": true
  },
  "coverage_check": {
    "passed": true,
    "missing": []
  },
  "stop_or_continue": {
    "decision": "stop",
    "reason": "Both workers found no accepted additions and coverage is clean."
  }
}
```

If the round is before round 5, `stop` is valid only when both workers explicitly report `no_additions`, host accepted additions is `0`, validation passed, and coverage is clean.

## Stage 5 Evidence

For each item in `repro_tasks.json`, preserve:

- one task writer record in `audit/03c_task_writers_records.json`
- one output directory under `repro_project/outputs/<task-id-or-output-subdir>/`
- `task_agent_result.json`
- `task_agent_result.md`
- `paper_target_figure.json`
- full task execution evidence in `runtime_result.json`

Stage 4 placeholders are hard failures in Stage 5:

- `runtime_result.coverage = 0/N`, empty `attempts`, or `ready_for_execution` means Stage 5 did not run.
- `runtime_result.coverage = 1/N`, `not_started` attempts, or a blocker that says remaining tasks need more time means Stage 5 is partially run and must continue repair.
- `task_agent_result.json` with `pending`, `ready`, `prepared`, or `ready_for_execution` is a scaffold, not a task-writer result.
- `audit/03c_task_writers_records.json` with a top-level `records` list and pending writer statuses is a scaffold, not the required `tasks` list.
- `audit/03c_task_writers_records.json` with fewer entries than `repro_tasks.json` is partial task-writer execution and cannot be converted into a blocked final report unless the missing tasks each have real failed/explained-gap evidence.

`matched` and `explained_gap` must cite local output evidence and paper-side crop or locator evidence. `explained_gap` must also provide non-empty differences, possible causes, remaining uncertainties, and evidence files.

For paper-side evidence, the gate rejects placeholder, stub, dummy, or non-visual paths. It also rejects `matched` tasks that claim high confidence while `paper_target_figure.json` has `fallback_used: true`.

## Final Gate

The final gate runs schema validation, security scanning, Stage 0 gate, Stage 2 gate, Stage 5 gate, saved Stage 5 gate-pass verification, final report presence checks, final-report consistency checks, and risk-verdict vocabulary checks. Save the final report as:

```text
<case-root>/audit/protocol_gate_final.json
```

If this report says `overall_pass: false`, the agent must report blocked or incomplete status instead of claiming the reproduction review is complete.

When `runtime_result.json` says full execution passed, `review.md` and `result_review.md` must reflect the post-run status. They must not still contain `pending`, `待执行`, `待评估`, `ready_for_execution`, `可以开始执行`, or similar pre-execution markers.

If Stage 5 is not run, the correct state is blocked/incomplete, not Stage 6 complete.

If Stage 5 is partially run and the remaining tasks are merely unstarted, the correct action is to continue Stage 5 repair by running the missing writers. Do not label this as a human blocker.
