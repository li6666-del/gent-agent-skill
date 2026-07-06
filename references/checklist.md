# Checklist

Use this checklist before claiming a protocol update or reproduction case is complete.

## Protocol Alignment

- [ ] `schemas/` contains exactly the 11 schema files listed in `references/source-of-truth.md`.
- [ ] `references/prompts/` contains exactly the 10 prompt files listed in `references/source-of-truth.md`.
- [ ] Dependency allowlist matches `geng_agent/security.py`.
- [ ] No new schema, prompt, output name, or whitelist item was invented in this skill.
- [ ] Search finds no legacy protocol names except in the removed-vocabulary note inside `references/source-of-truth.md`.

Suggested scan: build the pattern from the removed-vocabulary list in `references/source-of-truth.md`, then exclude that file from the search.

```bash
rg -n "<removed-vocabulary-pattern>" . -g "!references/source-of-truth.md"
```

## Case Artifact Validation

- [ ] Stage 0 facts used paired workers or sequentially simulated two worker passes per round.
- [ ] Stage 0 was not skipped for efficiency, host confidence, or claimed paper familiarity.
- [ ] Stage 0 audit contains separate Worker A evidence, Worker B evidence, host merge notes, coverage check, and stop/continue decision before Stage 1.
- [ ] Stage 0 stopped only because both workers found no accepted additions in the same round, or because round 5 completed.
- [ ] Stage 0 gate passed and was saved to `audit/protocol_gate_stage0.json`.
- [ ] Stage 2 task design used paired workers or sequentially simulated two worker passes per round.
- [ ] Stage 2 was not skipped for efficiency, host confidence, or claimed paper familiarity.
- [ ] Stage 2 audit contains separate Worker A evidence, Worker B evidence, host merge notes, coverage check, and stop/continue decision before Stage 3.
- [ ] Stage 2 stopped only because both workers found no accepted additions in the same round, or because round 5 completed.
- [ ] Stage 2 gate passed and was saved to `audit/protocol_gate_stage2.json`.
- [ ] Stage 1 thesis anchor and Stage 3 experiment index were host-only single-round stages.
- [ ] Stage 4 project generation/repair was host-owned and repeated until no blocking error remained.
- [ ] `engineering_facts.json` validates against `engineering_facts`.
- [ ] `repro_tasks.json` validates against `repro_tasks`.
- [ ] `experiment_index.json` validates against `experiment_index`.
- [ ] `paper_thesis.json` validates against `paper_thesis`.
- [ ] `repro_project_manifest.json` validates against `repro_project_manifest`.
- [ ] `result_review.json` validates against `result_review` if present.
- [ ] `reproducibility_verdict.json` validates against `reproducibility_verdict` if present.

Command:

```bash
python scripts/schema_validator.py --all <case-root>
```

Protocol gate commands:

```bash
python scripts/protocol_gate.py --case-root <case-root> --phase stage0 --report <case-root>/audit/protocol_gate_stage0.json
python scripts/protocol_gate.py --case-root <case-root> --phase stage2 --report <case-root>/audit/protocol_gate_stage2.json
```

## Runtime And Security

- [ ] `requirements.txt` uses only packages from `references/specs/dependency_allowlist.md`.
- [ ] Python imports either standard library, local modules, or mapped allowlist imports.
- [ ] Static scanner finds no forbidden imports, forbidden dynamic builtins, forbidden system calls, absolute path literals, or sensitive environment access.
- [ ] Writer full runs target only their task module and do not run dispatcher-wide commands.
- [ ] Smoke runs were used only as sanity checks and never presented as full execution.

Command:

```bash
python scripts/security_scanner.py --dir <case-root>/repro_project
```

## Result Review

- [ ] Every task has local evidence files and paper-side crop/locator evidence.
- [ ] Each task writer produced `task_agent_result.json`, `task_agent_result.md`, and `paper_target_figure.json`.
- [ ] Number of task writers equals the number of items in `repro_tasks.json`, or the host sequentially simulated that same count.
- [ ] Each task writer iterated until `matched`, or documented why only `explained_gap` / `failed` is defensible.
- [ ] No task is left as `not_started`; partial Stage 5 coverage triggered repair/continuation instead of a blocked summary.
- [ ] Every `explained_gap` names concrete differences, causes, uncertainties, and evidence.
- [ ] The result review covers all seven dimensions from `result_review_experiment`.
- [ ] Report language is about reproducibility evidence and risk, not paper truth or misconduct.
- [ ] Stage 5 gate passed and was saved to `audit/protocol_gate_stage5.json`.
- [ ] Final gate passed and was saved to `audit/protocol_gate_final.json`.
- [ ] The final report does not contain shortcut claims such as `我已深入掌握所以跳过`, `为提升效率 Host 直接执行 Stage 2`, or `smoke 可代表 full`.

Final gate commands:

```bash
python scripts/protocol_gate.py --case-root <case-root> --phase stage5 --report <case-root>/audit/protocol_gate_stage5.json
python scripts/protocol_gate.py --case-root <case-root> --phase final --report <case-root>/audit/protocol_gate_final.json
```
