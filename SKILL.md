---
name: geng-paper-repro
description: Reproduce and review communication-paper experiments using the same contracts as the local geng-agent project, with a host-agent orchestration workflow that dispatches paired fact/task-design workers, task-level writer workers, and host-side merge/repair/report steps. Use when an agent must extract engineering facts from a paper, build reproducible experiment tasks, generate or inspect a reproduction project, run constrained task-level writers, compare local outputs with paper evidence, and assemble reproducibility-risk reports while staying aligned with C:\Users\84475\Documents\耿同学agent.
---

# Geng Paper Reproduction Protocol

This skill is a portable protocol package for generic agents. The source of truth is the local project at `C:\Users\84475\Documents\耿同学agent`; this folder must not invent a second schema, whitelist, prompt set, stage contract, or output vocabulary.

## Load Order

1. Read `references/source-of-truth.md` before changing or interpreting the protocol.
2. Read `references/workflow.md` before executing a reproduction task or orchestrating subagents.
3. Read the specific prompt in `references/prompts/` and the matching schema in `schemas/` for the current stage.
4. Use `references/output-contract.md` when assembling or checking case artifacts.
5. Use `references/host-orchestrator.md` when a supervising host must control worker dispatch and stage advancement.
6. Use `references/protocol-gate.md` before advancing Stage 0/2/5 or reporting completion.
7. Use `references/checklist.md` before reporting completion.

## Hard Alignment Rules

- Treat `C:\Users\84475\Documents\耿同学agent` as authoritative for schemas, prompts, dependency policy, safety rules, artifact names, and report vocabulary.
- Treat `references/workflow.md` as the authoritative host/subagent orchestration policy for this portable skill.
- If the user invokes this skill end-to-end, the receiving agent is the Host. It must continue automatically through stages by running gates, advancing, and generating the next brief until final gate pass or a real blocker appears. Do not ask the human whether to continue at normal stage boundaries.
- Do not skip required worker dispatch or sequential worker simulation because the host believes it already understands the paper, wants to improve efficiency, or has enough context.
- Do not advance from Stage 0 to Stage 1, or from Stage 2 to Stage 3, unless the required worker A/B round artifacts and host merge notes exist in `audit/`.
- Run `scripts/protocol_gate.py` before advancing from Stage 0, before advancing from Stage 2, before accepting Stage 5, and before final completion.
- When using a host-controlled workflow, run `scripts/host_orchestrator.py` to generate stage briefs, run gates, generate repair briefs, and block advancement until the current gate passes.
- Do not self-waive a failed protocol gate. If the gate fails, repair evidence/artifacts or report blocked/incomplete status.
- Do not start Stage 6, write final-review conclusions, or claim final completion until `audit/protocol_gate_stage5.json` exists and has `overall_pass: true`.
- Do not treat partial Stage 5 execution as a blocker. If one or more tasks are still `not_started`, missing writer records, or missing output bundles, the Host must continue Stage 5 repair by running the missing task writers. "Remaining tasks need more time" is not a real blocker.
- A worker that receives a Host-generated brief is a leaf worker: it must not start nested agents, AgentSwarm, background delegates, or another model thread. If the Host did not dispatch Worker A/B or task writers separately, simulate those roles sequentially and keep separate audit records.
- Keep the copied schema files byte-for-byte aligned with `C:\Users\84475\Documents\耿同学agent\schemas`.
- Keep the copied prompt files aligned with `C:\Users\84475\Documents\耿同学agent\geng_agent\prompts`.
- Keep dependency allowlist and static guard behavior aligned with `C:\Users\84475\Documents\耿同学agent\geng_agent\security.py`.
- Do not use the removed legacy vocabulary listed in `references/source-of-truth.md`.
- Do not judge paper truth or misconduct. Report reproducibility evidence, differences, risk, and uncertainty.
- Treat these shortcut claims as invalid protocol failures: `我已深入掌握所以跳过`, `为提升效率 Host 直接执行 Stage 2`, and `smoke 可代表 full`.
- Treat normal "do you want me to continue to the next stage?" prompts as Host-mode failures. Ask the human only for real blockers such as missing inputs, missing permissions, unavailable tools, impossible full execution, or repeated gate repair exhaustion.

## Standard Stages

Use these stages, dispatch rules, and artifacts:

| Stage | Host / subagent policy | Prompt | Schema / Output |
| --- | --- | --- | --- |
| 0 facts | Host dispatches 2 fact workers per round, merges both outputs, then repeats with the merged artifact until both workers find no additions or round 5 ends. | `extract_engineering_facts.md`, `extract_engineering_facts_gaps.md` | `engineering_facts.json` |
| 1 thesis anchor | Host only, one round. | `extract_paper_thesis.md` | `paper_thesis.json` |
| 2 task design | Host dispatches 2 task-design workers per round, merges both outputs, then repeats with the merged artifact until both workers find no additions or round 5 ends. | `build_repro_tasks.md`, `build_repro_tasks_gaps.md` | `repro_tasks.json` |
| 3 experiment index | Host only, one round. | agent contract | `experiment_index.json` |
| 4 project generation and repair | Host generates plan/files, runs checks, repairs errors, and repeats until no blocking error remains. | `generate_repro_project_plan.md`, `generate_repro_project_file.md`, `repair_repro_project.md` | `repro_project_manifest.json`, `repro_project/`, `runtime_result.json` |
| 5 task writer and result review | Dispatch one task writer per reproduction task. Each writer writes/runs/compares/repairs its task until it matches the paper evidence, or reports an evidenced gap/failure if matching is impossible. | `review_reproduction_experiment.md`, `review_reproduction_results.md` | `task_agent_result.*`, `paper_target_figure.json`, `result_review.json/md` |
| 6 host consolidation | Host merges worker returns and finalizes reports. | agent contract | `review.md/docx`, `risk_report.json`, optional `reproducibility_verdict.json` |

Stage 6 is not a progress-summary stage. If Stage 5 is unavailable, incomplete, blocked by Python/runtime, or has not passed its gate, stop with blocked/incomplete status instead of producing final conclusions.

Stage 4 and Stage 5 are separated by execution evidence. Stage 4 may create project scaffolds, configs, output directories, and placeholder files. None of those count as Stage 5. A `pending`, `ready`, `prepared`, or `ready_for_execution` task/runtime record is Stage 4 scaffolding and must fail Stage 5.

Stage 5 is an exhaustive work queue. Running one representative task writer is never enough when `repro_tasks.json` contains more tasks. A failed Stage 5 gate with partial coverage means "continue missing writers", not "write a blocked final report".

If the runtime cannot spawn subagents, the host must simulate the same roles sequentially and still keep separate worker notes in `audit/`.

Host self-performance is not a substitute for worker simulation. If no external subagent facility exists, the host must still run Worker A and Worker B as separate passes with separate prompts, notes, outputs, and `no_additions` decisions.

## Task Writer Contract

For every task in `repro_tasks.json`, the writer owns only its sandbox. If the runtime supports subagents, assign one writer per task; otherwise run the same contract sequentially.

Each writer must:

1. Implement or revise only its task code, private config, README, and requirements.
2. Use smoke runs only as quick sanity checks.
3. When full execution is enabled, run only its task module, not the whole dispatcher.
4. Compare CSV, summary, and PNG outputs with the paper evidence.
5. Iterate on code/config/model assumptions until matched. If matching is impossible, stop only with a concrete evidenced `explained_gap` or `failed` result.
6. Produce a tight paper figure crop or a red-box locator, not an unannotated full-page screenshot.
7. Write `paper_target_figure.json`, `task_agent_result.json`, and `task_agent_result.md`.

Use the exact `task_id` as the task identity in task-writer records, runtime attempts, completed profiles, and output directories unless `repro_project/tasks_manifest.json` explicitly defines another `output_subdir`.

Do not mark a task `matched` using placeholder paper evidence, a `.txt` placeholder, or a high-confidence `fallback_used=true` locator.

`task_agent_result.json` must use this status vocabulary only: `matched`, `explained_gap`, `failed`.

Never write `task_agent_result.json` with `pending`, `ready`, or `prepared` and treat it as progress. Omit the file during Stage 4 or mark the case blocked/incomplete; Stage 5 requires a real run command, return code, output evidence, paper-side crop/locator, comparison, and final status.

## Bundled Tools

- `scripts/schema_validator.py`: validate JSON files against the copied agent schemas. It has no dependency on `geng_agent`.
- `scripts/security_scanner.py`: static dependency/import/call scanner aligned with the agent whitelist and guard rules.
- `scripts/protocol_gate.py`: enforce host/worker audit, task-writer, full-run, schema, and security gates.
- `scripts/host_orchestrator.py`: host-side stage controller that writes worker briefs, runs gates, writes repair briefs, and refuses to advance on failed gates.

Run examples:

```bash
python scripts/schema_validator.py --all examples/minimal_case
python scripts/security_scanner.py --dir examples/minimal_case/repro_project
python scripts/protocol_gate.py --case-root examples/minimal_case --phase final --report examples/minimal_case/audit/protocol_gate_final.json
python scripts/host_orchestrator.py status --case-root examples/minimal_case --refresh
```

## Completion Gate

Before declaring a case or protocol update complete, run the host orchestrator when stage control is required, run `scripts/protocol_gate.py --case-root <case-root> --phase final --report <case-root>/audit/protocol_gate_final.json`, run the checklist in `references/checklist.md`, scan for old contract names, validate applicable JSON files, and verify generated code respects the dependency allowlist.
