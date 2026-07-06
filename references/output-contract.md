# Output Contract

The expected case layout is aligned with `耿同学agent`:

```text
case_x/
  paper_chunks.json
  engineering_facts.json
  repro_tasks.json
  experiment_index.json
  paper_thesis.json
  repro_project_manifest.json
  runtime_result.json
  risk_report.json
  review.md
  review.docx
  result_review.json
  result_review.md
  result_review.docx
  audit/
    01_*.md/json/txt
    02_*.md/json/txt
    facts_round_*.json/md
    tasks_round_*.json/md
    host_merge_*.json/md
    03c_task_writer_sandboxes/
    03c_reviewer_images/
    03c_task_writers_*.json
    protocol_gate_stage0.json
    protocol_gate_stage2.json
    protocol_gate_stage5.json
    protocol_gate_final.json
  repro_project/
    README.md
    requirements.txt
    tasks_manifest.json
    configs/
    tasks/
    outputs/
```

`result_review.json` can be absent when the agent performed a markdown-only review path, but `result_review.md` should explain the comparison status and evidence.

## Schema-Governed JSON Files

Validate these files with `scripts/schema_validator.py` when present:

| File | Schema name |
| --- | --- |
| `engineering_facts.json` | `engineering_facts` |
| `repro_tasks.json` | `repro_tasks` |
| `experiment_index.json` | `experiment_index` |
| `paper_thesis.json` | `paper_thesis` |
| `repro_project_manifest.json` | `repro_project_manifest` |
| `reproducibility_verdict.json` | `reproducibility_verdict` |
| `result_review.json` | `result_review` |

The manifest-like response schemas `repro_project_plan`, `repro_project_file`, `repair_manifest`, and `result_review_experiment` are used for stage responses and intermediate review units.

## Runtime Files

`runtime_result.json` is an agent status object, not part of the copied JSON schema set. It records structure checks, dependency checks, static security issues, run attempts, artifacts, partial-success information, and repair status.

`risk_report.json` is an agent risk object, not part of the copied JSON schema set. It contains `risk_level`, `judgement_style`, `risk_dimensions`, counts, findings, scientific checks, result-review status, and a note that risk is not a misconduct verdict.

## Task Writer Files

Each task writer must write:

```json
{
  "task_id": "task id",
  "status": "matched|explained_gap|failed",
  "summary": "one Chinese sentence",
  "differences": [],
  "possible_causes": [],
  "remaining_uncertainties": [],
  "evidence_files": [],
  "local_image_paths": [],
  "paper_image_paths": []
}
```

Additional task writer requirements:

- Stage 4 must not use `task_agent_result.json` with `pending`, `ready`, `prepared`, or `ready_for_execution` as a placeholder for Stage 5. If a scaffold needs a marker, keep it outside the Stage 5 task-writer contract.
- Stage 5 task-writer records must be stored as `audit/03c_task_writers_records.json` with a top-level `tasks` list. A top-level `records` list with pending writer statuses is Stage 4 scaffolding, not task-writer evidence.
- `paper_image_paths` must point to task-specific crop or red-box locator images, not raw full-page `paper_page_*.png` files.
- `paper_image_paths` must not point to placeholder, stub, dummy, or `.txt` files. If only textual paper evidence is available, explain the limitation and use `explained_gap` or an explicit low-confidence locator instead of a high-confidence `matched` claim.
- `paper_target_figure.json` must record `target_figure`, `source_page` or `source_pages`, `confidence`, `contains_only_target`, `fallback_used`, `reason`, and `paper_image_paths`. Use `bbox_norm` when a single page crop/locator is available.
- `paper_target_figure.json` must not combine `fallback_used: true`, `confidence: "high"`, and task status `matched`.
- `task_agent_result.md` must record the iteration cycles, commands, return codes, changed files, observed mismatch, repair hypotheses, paper-figure crop/locator status, and final decision.
- `explained_gap` requires non-empty `differences`, `possible_causes`, `remaining_uncertainties`, and `evidence_files`.
- `matched` must cite local output files and paper-side evidence.
- `failed` must name the blocker: runtime, missing paper detail, timeout, dependency, or modeling uncertainty.
- `not_started` is not a Stage 5 terminal state. Missing writers or remaining tasks that need time are a continuation queue, not a blocker report.
- Use the exact `task_id` in writer records, runtime attempts, completed profiles, and output directories unless `tasks_manifest.json` explicitly maps another `output_subdir`.

## Orchestration Audit Files

For the portable multi-agent workflow, preserve enough audit material to reconstruct host decisions:

- facts loop: worker A/B inputs, worker A/B outputs, host merge notes, schema validation result, and stop reason for each round
- task-design loop: worker A/B inputs, worker A/B outputs, host merge notes, schema validation result, and stop reason for each round
- project generation/repair: generated manifest, check output, repair prompts/responses, and final no-blocking-error evidence
- task writers: one sandbox or note bundle per task, with code changes, run commands, local evidence, paper crop/locator, comparison, and final status
- host consolidation: rejected additions, conflict resolutions, final risk/report decisions

Minimum gate evidence:

- Before Stage 1: at least one Stage 0 round record with `worker_a`, `worker_b`, `host_merge`, `coverage_check`, and `stop_or_continue`.
- Before Stage 3: at least one Stage 2 round record with `worker_a`, `worker_b`, `host_merge`, `coverage_check`, and `stop_or_continue`.
- If workers are simulated by the host, the audit must explicitly label the two separate passes as Worker A and Worker B. A single host paragraph is not acceptable evidence.
- Before accepting Stage 5: `audit/03c_task_writers_records.json`, `runtime_result.json`, `repro_project/tasks_manifest.json`, and one task-writer output bundle per `repro_tasks.json` item must exist.
- `runtime_result.json` must show real execution attempts and full task coverage. `coverage: 0/N`, empty `attempts`, or `status: ready_for_execution` means Stage 4 readiness, not Stage 5 completion.
- `runtime_result.json` with partial coverage plus `not_started` tasks must trigger Stage 5 repair. It cannot be used as evidence for final blocked reporting unless the uncompleted tasks have real attempted failures.
- Before final completion: `audit/protocol_gate_final.json` must exist and contain `overall_pass: true`; final reports must describe post-run outcomes, not pre-execution readiness or pending work.

Run `references/protocol-gate.md` commands to create these reports. A failed gate cannot be self-waived by a host statement.
