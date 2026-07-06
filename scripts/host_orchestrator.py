from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import protocol_gate
import schema_validator


STATE_FILE = "orchestration_state.json"
STAGE_SEQUENCE = ("stage0", "stage1", "stage2", "stage3", "stage4", "stage5", "final", "complete")
GATE_PHASES = {"stage0": "stage0", "stage2": "stage2", "stage5": "stage5", "final": "final"}
GATE_REPORTS = {
    "stage0": "protocol_gate_stage0.json",
    "stage2": "protocol_gate_stage2.json",
    "stage5": "protocol_gate_stage5.json",
    "final": "protocol_gate_final.json",
}
STAGE_SCHEMA_OUTPUTS = {
    "stage1": ("paper_thesis.json", "paper_thesis"),
    "stage3": ("experiment_index.json", "experiment_index"),
}
STAGE4_REQUIRED = (
    "repro_project_manifest.json",
    "runtime_result.json",
    "repro_project",
    "repro_project/tasks_manifest.json",
)
DEFAULT_MAX_REPAIRS = 3
LEAF_WORKER_RULES = [
    "You are a leaf worker for this host-controlled stage.",
    "Do not start nested agents, AgentSwarm, background delegates, or another model thread from inside this brief.",
    "If a stage needs Worker A/B or task writers and the supervising Host did not dispatch them as separate external workers, simulate the roles sequentially in this same run and leave separate audit records.",
]
STAGE5_CONTINUE_CODES = {
    "stage5.coverage_not_full",
    "stage5.completed_profiles_missing_tasks",
    "stage5.not_started_tasks_remaining",
    "stage5.false_blocker_remaining_tasks",
    "stage5.partial_task_writer_execution",
    "stage5.task_writer_count_mismatch",
    "stage5.task_writer_missing_tasks",
    "stage5.missing_task_output_dir",
    "stage5.missing_task_agent_result",
    "stage5.missing_task_agent_result_md",
    "stage5.missing_paper_target_figure",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def rel(case_root: Path, path: Path | str) -> str:
    p = Path(path)
    try:
        return str(p.resolve().relative_to(case_root.resolve())).replace("\\", "/")
    except Exception:
        return str(path).replace("\\", "/")


def audit_dir(case_root: Path) -> Path:
    return case_root / "audit"


def state_path(case_root: Path) -> Path:
    return audit_dir(case_root) / STATE_FILE


def read_json(path: Path) -> Any | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def gate_report_path(case_root: Path, phase: str) -> Path:
    return audit_dir(case_root) / GATE_REPORTS[phase]


def gate_passed(case_root: Path, phase: str) -> bool:
    report = read_json(gate_report_path(case_root, phase))
    return isinstance(report, dict) and report.get("overall_pass") is True


def gate_failed(case_root: Path, phase: str) -> bool:
    report = read_json(gate_report_path(case_root, phase))
    return isinstance(report, dict) and report.get("overall_pass") is False


def downstream_exists(case_root: Path, paths: tuple[str, ...]) -> bool:
    return any((case_root / path).exists() for path in paths)


def schema_file_ok(case_root: Path, filename: str, schema_name: str) -> bool:
    path = case_root / filename
    if not path.is_file():
        return False
    return not schema_validator.validate_file(path, schema_name, schema_validator.schema_dir())


def stage4_ready(case_root: Path) -> bool:
    for item in STAGE4_REQUIRED:
        path = case_root / item
        if item == "repro_project":
            if not path.is_dir():
                return False
        elif not path.is_file():
            return False
    return True


def first_failing_phase_from_final(case_root: Path) -> str | None:
    report = read_json(gate_report_path(case_root, "final"))
    if not isinstance(report, dict) or report.get("overall_pass") is not False:
        return None
    findings = report.get("findings")
    if not isinstance(findings, list):
        return None
    for preferred in ("stage0", "stage2", "stage5", "schema", "security", "final"):
        for finding in findings:
            if isinstance(finding, dict) and str(finding.get("phase") or "") == preferred:
                if preferred in {"schema", "security", "final"}:
                    return "final"
                return preferred
    return "final"


def default_state(case_root: Path) -> dict[str, Any]:
    final_failure = first_failing_phase_from_final(case_root)
    if final_failure:
        stage = final_failure
        action = "repair"
    elif gate_passed(case_root, "final"):
        stage = "complete"
        action = "complete"
    elif gate_failed(case_root, "stage0"):
        stage = "stage0"
        action = "repair"
    elif not gate_passed(case_root, "stage0"):
        stage = "stage0"
        action = "repair" if downstream_exists(case_root, ("paper_thesis.json", "repro_tasks.json", "experiment_index.json")) else "next"
    elif not schema_file_ok(case_root, *STAGE_SCHEMA_OUTPUTS["stage1"]):
        stage = "stage1"
        action = "next"
    elif gate_failed(case_root, "stage2"):
        stage = "stage2"
        action = "repair"
    elif not gate_passed(case_root, "stage2"):
        stage = "stage2"
        action = "repair" if downstream_exists(case_root, ("experiment_index.json", "repro_project_manifest.json")) else "next"
    elif not schema_file_ok(case_root, *STAGE_SCHEMA_OUTPUTS["stage3"]):
        stage = "stage3"
        action = "next"
    elif not stage4_ready(case_root):
        stage = "stage4"
        action = "next"
    elif gate_failed(case_root, "stage5"):
        stage = "stage5"
        action = "repair"
    elif not gate_passed(case_root, "stage5"):
        stage = "stage5"
        action = "next"
    else:
        stage = "final"
        action = "gate"
    return {
        "current_stage": stage,
        "allowed_action": action,
        "blocked": False,
        "repair_attempts": {},
        "gate_reports": discover_gate_reports(case_root),
        "history": [],
        "updated_at": now_iso(),
    }


def discover_gate_reports(case_root: Path) -> dict[str, dict[str, Any]]:
    reports: dict[str, dict[str, Any]] = {}
    for phase in GATE_REPORTS:
        path = gate_report_path(case_root, phase)
        data = read_json(path)
        if isinstance(data, dict):
            reports[phase] = {
                "path": rel(case_root, path),
                "overall_pass": data.get("overall_pass"),
                "error_count": data.get("error_count"),
                "warning_count": data.get("warning_count"),
            }
    return reports


def load_state(case_root: Path) -> dict[str, Any]:
    data = read_json(state_path(case_root))
    if isinstance(data, dict):
        data.setdefault("repair_attempts", {})
        data.setdefault("gate_reports", discover_gate_reports(case_root))
        data.setdefault("history", [])
        data.setdefault("blocked", False)
        return data
    return default_state(case_root)


def save_state(case_root: Path, state: dict[str, Any]) -> None:
    state["gate_reports"] = discover_gate_reports(case_root)
    state["updated_at"] = now_iso()
    write_json(state_path(case_root), state)


def record_event(state: dict[str, Any], event: str, **details: Any) -> None:
    history = state.setdefault("history", [])
    if isinstance(history, list):
        history.append({"time": now_iso(), "event": event, **details})


def summarize_state(case_root: Path, state: dict[str, Any]) -> str:
    lines = [
        f"case_root: {case_root}",
        f"current_stage: {state.get('current_stage')}",
        f"allowed_action: {state.get('allowed_action')}",
        f"blocked: {state.get('blocked')}",
    ]
    reports = state.get("gate_reports")
    if isinstance(reports, dict) and reports:
        lines.append("gate_reports:")
        for phase in ("stage0", "stage2", "stage5", "final"):
            report = reports.get(phase)
            if report:
                lines.append(
                    f"  - {phase}: pass={report.get('overall_pass')} errors={report.get('error_count')} path={report.get('path')}"
                )
    attempts = state.get("repair_attempts")
    if isinstance(attempts, dict) and attempts:
        lines.append(f"repair_attempts: {attempts}")
    return "\n".join(lines)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")


def stage_title(stage: str) -> str:
    return {
        "stage0": "Stage 0 Engineering Facts",
        "stage1": "Stage 1 Thesis Anchor",
        "stage2": "Stage 2 Reproduction Tasks",
        "stage3": "Stage 3 Experiment Index",
        "stage4": "Stage 4 Project Generation And Repair",
        "stage5": "Stage 5 Task Writers And Result Review",
        "final": "Stage 6 Host Consolidation And Final Gate",
    }.get(stage, stage)


def render_next_brief(case_root: Path, state: dict[str, Any]) -> str:
    stage = str(state.get("current_stage") or "stage0")
    if state.get("blocked"):
        return render_blocked_brief(case_root, state, "Current orchestration state is blocked.")
    if str(state.get("allowed_action")) == "repair":
        raise RuntimeError("current stage requires repair; run the repair command instead of next")
    if stage == "complete":
        raise RuntimeError("case is already complete")
    header = [
        f"# {stage_title(stage)} Brief",
        "",
        f"Case root: `{case_root}`",
        "",
        "You are a worker in a host-controlled workflow. Do only the stage described here.",
        "Do not start later stages, do not claim final completion, and do not self-waive protocol gates.",
        *LEAF_WORKER_RULES,
        "",
    ]
    body = {
        "stage0": stage0_brief(),
        "stage1": stage1_brief(),
        "stage2": stage2_brief(),
        "stage3": stage3_brief(),
        "stage4": stage4_brief(),
        "stage5": stage5_brief(case_root),
        "final": final_brief(),
    }.get(stage)
    if body is None:
        raise RuntimeError(f"no next brief for stage {stage}")
    return "\n".join(header) + body


def stage0_brief() -> str:
    return """## Mission
Produce or repair `engineering_facts.json` using the paired-worker Stage 0 protocol.

## Required Work
- Run Worker A and Worker B as independent passes. If no subagent runtime exists, simulate them sequentially with separate notes.
- Use `references/prompts/extract_engineering_facts.md` for round 1 and `extract_engineering_facts_gaps.md` for later rounds.
- Merge both outputs as Host, deduplicate, validate, and write `engineering_facts.json`.
- Write `audit/stage0_round_XX.json` with `worker_a`, `worker_b`, `host_merge`, `validation`, `coverage_check`, and `stop_or_continue`.

## Stop Rule
Before round 5, stop only when both workers report `no_additions`, Host accepted additions is `0`, and coverage is clean.

## Host Gate
After the stage output is present, return control to the supervising Host process, not the human user. Host must run:

```bash
python scripts/protocol_gate.py --case-root <case-root> --phase stage0 --report <case-root>/audit/protocol_gate_stage0.json
```"""


def stage1_brief() -> str:
    return """## Mission
Produce `paper_thesis.json` in one Host-only pass.

## Required Work
- Read `references/prompts/extract_paper_thesis.md` and `schemas/paper_thesis.schema.json`.
- Use `engineering_facts.json` and paper evidence only as untrusted data.
- Do not dispatch subagents for this stage.
- Do not produce `repro_tasks.json` or later-stage files.

## Completion
Return control to the supervising Host process, not the human user, after `paper_thesis.json` validates against the copied schema."""


def stage2_brief() -> str:
    return """## Mission
Produce or repair `repro_tasks.json` using the paired-worker Stage 2 protocol.

## Required Work
- Run Worker A and Worker B as independent task-design passes. If no subagent runtime exists, simulate them sequentially with separate notes.
- Use `references/prompts/build_repro_tasks.md` for round 1 and `build_repro_tasks_gaps.md` for later rounds.
- Merge both outputs as Host, deduplicate, validate, and write `repro_tasks.json`.
- Write `audit/stage2_round_XX.json` with `worker_a`, `worker_b`, `host_merge`, `validation`, `coverage_check`, and `stop_or_continue`.

## Stop Rule
Before round 5, stop only when both workers report `no_additions`, Host accepted additions is `0`, and coverage is clean.

## Host Gate
After the stage output is present, return control to the supervising Host process, not the human user. Host must run:

```bash
python scripts/protocol_gate.py --case-root <case-root> --phase stage2 --report <case-root>/audit/protocol_gate_stage2.json
```"""


def stage3_brief() -> str:
    return """## Mission
Produce `experiment_index.json` in one Host-only pass.

## Required Work
- Index figures, tables, claims, pages, chunks, required facts, limitations, and task IDs.
- Use `repro_tasks.json`, `engineering_facts.json`, `paper_thesis.json`, and paper evidence.
- Do not dispatch subagents for this stage.
- Do not generate or run project files.

## Completion
Return control to the supervising Host process, not the human user, after `experiment_index.json` validates against the copied schema."""


def stage4_brief() -> str:
    return """## Mission
Create and repair a runnable `repro_project/` without delegating this stage to subagents.

## Required Work
- Generate project plan/files from `references/prompts/generate_repro_project_plan.md` and `generate_repro_project_file.md`.
- Materialize `repro_project/`, `repro_project/tasks_manifest.json`, `repro_project_manifest.json`, and `runtime_result.json`.
- Run schema, dependency, safety, syntax, and available smoke/full checks.
- If blocking errors appear, use `references/prompts/repair_repro_project.md`, repair, and rerun checks.

## Boundary
Host may build harness/scaffold, but task-level implementation/comparison must be left for Stage 5 task writers.
Do not create `task_agent_result.json` or task-writer records with `pending`, `ready`, `prepared`, or `ready_for_execution` and treat them as progress. Stage 4 scaffolds are not Stage 5 evidence.

## Completion
Return control to the supervising Host process, not the human user, when Stage 4 required files exist. Do not claim final completion."""


def stage5_brief(case_root: Path) -> str:
    tasks = read_json(case_root / "repro_tasks.json")
    task_lines: list[str] = []
    if isinstance(tasks, dict) and isinstance(tasks.get("repro_tasks"), list):
        for index, task in enumerate(tasks["repro_tasks"], start=1):
            if isinstance(task, dict):
                tid = str(task.get("task_id") or f"task_{index:03d}").strip()
                task_lines.append(
                    f"- {index}. `{tid}`: {task.get('figure_or_claim', task.get('target', ''))} "
                    f"(default output dir: `repro_project/outputs/{tid}/`)"
                )
    task_block = "\n".join(task_lines) if task_lines else "- Read `repro_tasks.json` and dispatch one writer per task."
    return f"""## Mission
Dispatch one task writer per item in `repro_tasks.json`; if subagents are unavailable, sequentially simulate that same count.
This is a complete work queue, not a representative sample. Do not stop after one task writer when more tasks remain.

## Tasks
{task_block}

## Required Work Per Writer
- Own only the assigned task sandbox/output.
- Write or revise task code/config as needed.
- Run smoke checks, then full task execution when enabled.
- Compare local CSV/summary/image artifacts with paper-side evidence.
- Iterate until `matched`, or stop with evidenced `explained_gap` / `failed`.
- Produce `task_agent_result.json`, `task_agent_result.md`, and `paper_target_figure.json`.
- Never use `pending`, `ready`, `prepared`, or `ready_for_execution` as a task status. Those are Stage 4 scaffold states and fail Stage 5.
- Use the exact `task_id` as the task identity in writer records, runtime attempts, and output directories unless `repro_project/tasks_manifest.json` explicitly defines another `output_subdir`.
- A task that is merely `not_started` is not blocked. Run it, or make an actual attempt and record `explained_gap` / `failed` with evidence.

## Required Host Artifacts
- `audit/03c_task_writers_records.json`
- `runtime_result.json`
- `result_review.md` and `result_review.json` when structured review is available

`runtime_result.json` must contain real run attempts and full task coverage. `coverage: 0/N`, `1/N`, `not_started`, or "remaining tasks need more time" means Stage 5 is still in progress and the Host must continue repair work, not ask the human or write final conclusions.

## Host Gate
After all writers return, Host must run:

```bash
python scripts/protocol_gate.py --case-root <case-root> --phase stage5 --report <case-root>/audit/protocol_gate_stage5.json
```"""


def stage5_requires_more_writer_work(findings: list[dict[str, Any]]) -> bool:
    for finding in findings:
        code = str(finding.get("code") or "")
        if code in STAGE5_CONTINUE_CODES:
            return True
        if code.startswith("stage5.missing_task_") or code.startswith("stage5.task_writer_"):
            return True
    return False


def final_brief() -> str:
    return """## Mission
Consolidate final reports without inventing evidence.

## Precondition
Do not start this stage unless `audit/protocol_gate_stage5.json` exists and has `overall_pass: true`.

## Required Work
- Collect `engineering_facts.json`, `paper_thesis.json`, `repro_tasks.json`, `experiment_index.json`, `repro_project_manifest.json`, `runtime_result.json`, task-writer returns, and result review artifacts.
- Produce or preserve `review.md`, `risk_report.json`, `result_review.md`, and optional docx/verdict artifacts.
- Use reproducibility-risk language only. Do not call a paper fake, fabricated, fraudulent, or true/false.

## Final Gate
After final artifacts are present, Host must run:

```bash
python scripts/protocol_gate.py --case-root <case-root> --phase final --report <case-root>/audit/protocol_gate_final.json
```

If the final gate fails, do not claim completion; run `host_orchestrator.py repair`."""


def latest_findings_for_stage(case_root: Path, stage: str) -> tuple[Path | None, list[dict[str, Any]]]:
    candidate_paths: list[Path] = []
    if stage in GATE_REPORTS:
        candidate_paths.append(gate_report_path(case_root, stage))
    candidate_paths.append(gate_report_path(case_root, "final"))
    for path in candidate_paths:
        report = read_json(path)
        if not isinstance(report, dict) or report.get("overall_pass") is not False:
            continue
        findings = report.get("findings")
        if not isinstance(findings, list):
            continue
        selected = [
            finding
            for finding in findings
            if isinstance(finding, dict)
            and (str(finding.get("phase") or "") == stage or (stage == "final" and str(finding.get("phase") or "") in {"schema", "security", "final"}))
        ]
        if selected:
            return path, selected
    return None, []


def render_repair_brief(case_root: Path, state: dict[str, Any], max_repairs: int) -> tuple[str, bool]:
    stage = str(state.get("current_stage") or "stage0")
    attempts = state.setdefault("repair_attempts", {})
    if not isinstance(attempts, dict):
        attempts = {}
        state["repair_attempts"] = attempts
    current_attempts = int(attempts.get(stage, 0) or 0)
    report_path, findings = latest_findings_for_stage(case_root, stage)
    if current_attempts >= max_repairs and not (stage == "stage5" and stage5_requires_more_writer_work(findings)):
        state["blocked"] = True
        state["allowed_action"] = "blocked"
        text = render_blocked_brief(
            case_root,
            state,
            f"Repair attempts for {stage} reached {max_repairs}. Human review is required.",
            findings=findings,
            report_path=report_path,
        )
        return text, True
    attempts[stage] = current_attempts + 1
    state["allowed_action"] = "repair"
    title = f"# {stage_title(stage)} Repair Brief"
    lines = [
        title,
        "",
        f"Case root: `{case_root}`",
        f"Repair attempt: {attempts[stage]} / {max_repairs}",
        "",
        "You are a repair worker in a host-controlled workflow. Fix only the gate findings below.",
        "Do not advance to later stages, do not rewrite unrelated artifacts, and do not claim final completion.",
        *LEAF_WORKER_RULES,
        "",
    ]
    if report_path:
        lines.append(f"Gate report: `{rel(case_root, report_path)}`")
        lines.append("")
    if findings:
        lines.append("## Findings To Fix")
        for index, finding in enumerate(findings, start=1):
            path = f" ({finding.get('path')})" if finding.get("path") else ""
            lines.append(f"{index}. `{finding.get('code')}`: {finding.get('message')}{path}")
    else:
        lines.extend([
            "## Findings To Fix",
            "- No stage-specific gate findings were found. Inspect the current stage outputs and rerun the relevant gate.",
        ])
    if stage == "stage5":
        lines.extend([
            "",
            "## Stage 5 Continuation Rules",
            "- Treat missing writer records, partial coverage, and `not_started` attempts as a remaining work queue.",
            "- Dispatch or sequentially simulate one task writer for every missing `task_id` listed by the gate.",
            "- Do not write a blocked/final summary just because only part of the queue has run, or because the remaining queue needs more time.",
            "- Preserve completed writer records, then append missing writer records until the count equals `len(repro_tasks.json.repro_tasks)`.",
            "- Use the exact task id for `runtime_result.attempts[*].task_id`, `completed_profiles`, writer records, and output directories unless `tasks_manifest.json` explicitly maps another `output_subdir`.",
            "- A task may end as `failed` or `explained_gap` only after an actual task-writer attempt with command, return code or blocker evidence, local evidence state, paper-side evidence state, and comparison notes.",
        ])
    lines.extend([
        "",
        "## Return Control To Host",
        "After repairing files, stop. The supervising Host process will rerun the gate and decide whether to advance. Do not ask the human user whether to continue.",
    ])
    return "\n".join(lines), False


def render_blocked_brief(
    case_root: Path,
    state: dict[str, Any],
    reason: str,
    *,
    findings: list[dict[str, Any]] | None = None,
    report_path: Path | None = None,
) -> str:
    lines = [
        "# Orchestration Blocked",
        "",
        f"Case root: `{case_root}`",
        f"Current stage: `{state.get('current_stage')}`",
        "",
        reason,
        "",
        "Do not continue the workflow until a human or supervising host changes the plan.",
    ]
    if report_path:
        lines.extend(["", f"Gate report: `{rel(case_root, report_path)}`"])
    if findings:
        lines.extend(["", "## Blocking Findings"])
        for index, finding in enumerate(findings, start=1):
            path = f" ({finding.get('path')})" if finding.get("path") else ""
            lines.append(f"{index}. `{finding.get('code')}`: {finding.get('message')}{path}")
    return "\n".join(lines)


def run_gate(case_root: Path, phase: str) -> dict[str, Any]:
    protocol_gate.CASE_ROOT_CONTEXT = case_root.resolve()
    findings = protocol_gate.run_phase(case_root.resolve(), phase)
    report = protocol_gate.report_dict(case_root.resolve(), phase, findings)
    write_json(gate_report_path(case_root, phase), report)
    return report


def can_advance(case_root: Path, state: dict[str, Any]) -> tuple[bool, str, str | None]:
    stage = str(state.get("current_stage") or "stage0")
    if state.get("blocked"):
        return False, "orchestration is blocked", None
    if stage == "stage0":
        return (True, "stage0 gate passed", "stage1") if gate_passed(case_root, "stage0") else (False, "stage0 gate has not passed", None)
    if stage == "stage1":
        filename, schema_name = STAGE_SCHEMA_OUTPUTS["stage1"]
        return (True, "paper_thesis.json is valid", "stage2") if schema_file_ok(case_root, filename, schema_name) else (False, "paper_thesis.json is missing or invalid", None)
    if stage == "stage2":
        return (True, "stage2 gate passed", "stage3") if gate_passed(case_root, "stage2") else (False, "stage2 gate has not passed", None)
    if stage == "stage3":
        filename, schema_name = STAGE_SCHEMA_OUTPUTS["stage3"]
        return (True, "experiment_index.json is valid", "stage4") if schema_file_ok(case_root, filename, schema_name) else (False, "experiment_index.json is missing or invalid", None)
    if stage == "stage4":
        return (True, "stage4 required project artifacts exist", "stage5") if stage4_ready(case_root) else (False, "stage4 project artifacts are incomplete", None)
    if stage == "stage5":
        return (True, "stage5 gate passed", "final") if gate_passed(case_root, "stage5") else (False, "stage5 gate has not passed", None)
    if stage == "final":
        return (True, "final gate passed", "complete") if gate_passed(case_root, "final") else (False, "final gate has not passed", None)
    if stage == "complete":
        return False, "case is already complete", None
    return False, f"unknown current_stage {stage}", None


def next_allowed_action(stage: str) -> str:
    if stage in GATE_PHASES:
        return "gate" if stage == "final" else "next"
    if stage == "complete":
        return "complete"
    return "next"


def cmd_status(args: argparse.Namespace) -> int:
    case_root = args.case_root.resolve()
    state = load_state(case_root)
    inferred = default_state(case_root)
    if args.refresh:
        state = inferred
        record_event(state, "refresh")
        save_state(case_root, state)
    print(summarize_state(case_root, state))
    if args.json:
        print(json.dumps(state, ensure_ascii=False, indent=2))
    return 0


def cmd_next(args: argparse.Namespace) -> int:
    case_root = args.case_root.resolve()
    state = load_state(case_root)
    try:
        brief = render_next_brief(case_root, state)
    except Exception as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    write_text(args.out, brief)
    record_event(state, "next_brief", stage=state.get("current_stage"), path=rel(case_root, args.out))
    save_state(case_root, state)
    print(f"[OK] wrote next brief: {args.out}")
    return 0


def cmd_gate(args: argparse.Namespace) -> int:
    case_root = args.case_root.resolve()
    state = load_state(case_root)
    stage = str(state.get("current_stage") or "stage0")
    phase = args.phase or GATE_PHASES.get(stage)
    if not phase:
        print(f"[FAIL] no protocol gate exists for current stage {stage}; use advance after producing the stage artifact", file=sys.stderr)
        return 2
    report = run_gate(case_root, phase)
    record_event(state, "gate", stage=stage, phase=phase, overall_pass=report.get("overall_pass"), error_count=report.get("error_count"))
    if report.get("overall_pass") is True:
        if phase == "final":
            state["current_stage"] = "complete"
            state["allowed_action"] = "complete"
        else:
            state["allowed_action"] = "advance"
    else:
        state["current_stage"] = phase if phase in {"stage0", "stage2", "stage5"} else "final"
        state["allowed_action"] = "repair"
    save_state(case_root, state)
    protocol_gate.print_report(report)
    return 0 if report.get("overall_pass") is True else 1


def cmd_repair(args: argparse.Namespace) -> int:
    case_root = args.case_root.resolve()
    state = load_state(case_root)
    brief, blocked = render_repair_brief(case_root, state, args.max_repairs)
    write_text(args.out, brief)
    record_event(state, "repair_brief", stage=state.get("current_stage"), blocked=blocked, path=rel(case_root, args.out))
    save_state(case_root, state)
    if blocked:
        print(f"[BLOCKED] wrote blocked brief: {args.out}")
        return 1
    print(f"[OK] wrote repair brief: {args.out}")
    return 0


def cmd_advance(args: argparse.Namespace) -> int:
    case_root = args.case_root.resolve()
    state = load_state(case_root)
    ok, reason, next_stage = can_advance(case_root, state)
    if not ok or not next_stage:
        state["allowed_action"] = "repair" if str(state.get("current_stage")) in {"stage0", "stage2", "stage5", "final"} else "next"
        record_event(state, "advance_rejected", stage=state.get("current_stage"), reason=reason)
        save_state(case_root, state)
        print(f"[FAIL] cannot advance: {reason}", file=sys.stderr)
        return 1
    old_stage = state.get("current_stage")
    state["current_stage"] = next_stage
    state["allowed_action"] = next_allowed_action(next_stage)
    if next_stage == "complete":
        state["allowed_action"] = "complete"
    record_event(state, "advance", from_stage=old_stage, to_stage=next_stage, reason=reason)
    save_state(case_root, state)
    print(f"[OK] advanced {old_stage} -> {next_stage}: {reason}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Host-side stage orchestrator for the portable geng paper reproduction skill.")
    sub = parser.add_subparsers(dest="command", required=True)

    status = sub.add_parser("status", help="show current host orchestration state")
    status.add_argument("--case-root", type=Path, required=True)
    status.add_argument("--json", action="store_true", help="also print raw state JSON")
    status.add_argument("--refresh", action="store_true", help="replace saved state with an inference from current artifacts")
    status.set_defaults(func=cmd_status)

    next_cmd = sub.add_parser("next", help="write the next allowed stage brief")
    next_cmd.add_argument("--case-root", type=Path, required=True)
    next_cmd.add_argument("--out", type=Path, required=True)
    next_cmd.set_defaults(func=cmd_next)

    gate = sub.add_parser("gate", help="run the current stage protocol gate")
    gate.add_argument("--case-root", type=Path, required=True)
    gate.add_argument("--phase", choices=tuple(GATE_REPORTS), help="override inferred gate phase")
    gate.set_defaults(func=cmd_gate)

    repair = sub.add_parser("repair", help="write a repair brief from failing gate findings")
    repair.add_argument("--case-root", type=Path, required=True)
    repair.add_argument("--out", type=Path, required=True)
    repair.add_argument("--max-repairs", type=int, default=DEFAULT_MAX_REPAIRS)
    repair.set_defaults(func=cmd_repair)

    advance = sub.add_parser("advance", help="advance only if current stage evidence/gate allows it")
    advance.add_argument("--case-root", type=Path, required=True)
    advance.set_defaults(func=cmd_advance)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    case_root = args.case_root.resolve()
    if not case_root.is_dir():
        print(f"[FAIL] not a directory: {case_root}", file=sys.stderr)
        return 2
    try:
        return int(args.func(args))
    except Exception as exc:
        print(f"[FAIL] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
