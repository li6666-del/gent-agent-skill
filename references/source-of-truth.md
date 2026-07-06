# Source Of Truth

This skill is a portable extraction of `C:\Users\84475\Documents\耿同学agent`. Its schemas, prompts, dependency policy, safety guard, artifact names, and report vocabulary must stay aligned with that project.

## Authoritative Files

| Concern | Authoritative source in `耿同学agent` | Local copy / mirror |
| --- | --- | --- |
| JSON schemas | `schemas/*.schema.json` and `geng_agent/schema_models.py` | `schemas/*.schema.json` |
| Stage prompts | `geng_agent/prompts/*.md` | `references/prompts/*.md` |
| Dependency allowlist and static guard | `geng_agent/security.py` | `references/specs/dependency_allowlist.md`, `references/specs/security_guard.md`, `scripts/security_scanner.py` |
| Output directory shape | `README.md`, `geng_agent/status.py`, `geng_agent/stage_cleanup.py` | `references/output-contract.md` |
| Task writer final-file contract | `geng_agent/agentic_task_writers.py` | `references/workflow.md`, `references/output-contract.md` |
| Risk report meaning | `geng_agent/risk_report.py`, `geng_agent/verdict.py` | `references/specs/failure_modes.md` |

## Non-Negotiable Rule

If a contract file in this skill disagrees with the agent project, update the skill to match the agent. Do not create a third schema, prompt set, dependency whitelist, artifact name, or report vocabulary in this folder.

The host/subagent orchestration in `references/workflow.md` is a skill-level execution strategy layered on top of those agent contracts. It may use more subagent rounds than the current agent implementation as long as final artifacts remain contract-compatible.

## Current Agent Schema Set

- `engineering_facts.schema.json`
- `experiment_index.schema.json`
- `paper_thesis.schema.json`
- `repair_manifest.schema.json`
- `repro_project_file.schema.json`
- `repro_project_manifest.schema.json`
- `repro_project_plan.schema.json`
- `repro_tasks.schema.json`
- `reproducibility_verdict.schema.json`
- `result_review.schema.json`
- `result_review_experiment.schema.json`

## Current Agent Prompt Set

- `build_repro_tasks.md`
- `build_repro_tasks_gaps.md`
- `extract_engineering_facts.md`
- `extract_engineering_facts_gaps.md`
- `extract_paper_thesis.md`
- `generate_repro_project_file.md`
- `generate_repro_project_plan.md`
- `repair_repro_project.md`
- `review_reproduction_experiment.md`
- `review_reproduction_results.md`

## Removed Legacy Skill Vocabulary

These names belonged to an earlier hand-made protocol and must not be used for new outputs:

- `review_artifacts.json`
- `fix_log.json`
- `manifest.schema.json`
- `review_artifacts.schema.json`
- `risk_report.schema.json`

`risk_report.json` is still an agent output, but it is not governed by a separate local schema in this skill.
