# Failure Modes And Risk Language

This file follows the semantics in `geng_agent/risk_report.py`, `geng_agent/verdict.py`, and the task-writer contract.

## Task Writer Status

Use only these task-level statuses:

- `matched`: local artifacts support the paper trend, scale, ordering, and baseline comparison for the task.
- `explained_gap`: artifacts exist, plausible implementation/config/model fixes were tried, and the remaining difference is evidenced.
- `failed`: the task lacks usable artifacts or is blocked by runtime failure, missing essential paper details, timeout, dependency failure, or modeling uncertainty.

## Result Review Labels

Structured result review uses:

- result credibility: `high`, `medium`, `low`, `unknown`
- paper alignment: `match`, `partial_match`, `mismatch`, `inconclusive`
- scientific verdict: `supports_paper_claim`, `partially_supports_paper_claim`, `does_not_support_paper_claim`, `cannot_assess`
- dimension rating: `strong`, `acceptable`, `weak`, `missing`, `unknown`

## Risk Report Meaning

`risk_report.json` is about engineering reproducibility risk. It may mention missing information, assumptions, fallback use, runtime failure, dependency warnings, scientific-check issues, or result-review failure.

It must not claim paper fraud, fabrication, or truth. A report can say "high reproducibility risk" or "failed to reproduce under current evidence"; it cannot say "the paper is fake" based on this workflow.

## Reproducibility Verdict

When a compact verdict is needed, validate it with `schemas/reproducibility_verdict.schema.json` and use only the schema enum:

- `fully_reproduced`
- `mostly_reproduced`
- `partially_reproduced`
- `inconclusive`
- `high_reproducibility_risk`
- `failed_to_reproduce`
