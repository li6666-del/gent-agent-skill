from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import schema_validator
import security_scanner


ALLOWED_TASK_STATUSES = {"matched", "explained_gap", "failed"}
STAGE4_PLACEHOLDER_STATUSES = {"pending", "ready", "ready_for_execution", "prepared", "not_started", "todo", "scaffold", "scaffolded", "placeholder"}
ALLOWED_VERDICTS = {
    "fully_reproduced",
    "mostly_reproduced",
    "partially_reproduced",
    "inconclusive",
    "high_reproducibility_risk",
    "failed_to_reproduce",
}
PHASES = ("stage0", "stage2", "stage5", "final")
VISUAL_EVIDENCE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".pdf"}
PLACEHOLDER_PATTERN = re.compile(r"(placeholder|stub|dummy|占位)", re.IGNORECASE)
FALSE_BLOCKER_PATTERN = re.compile(
    r"(time limit|additional implementation time|remaining tasks require|因时间限制|时间限制|预计|还需要.*时间|如需完成)",
    re.IGNORECASE,
)
STALE_REPORT_MARKERS = (
    "pending",
    "待执行",
    "待评估",
    "ready_for_execution",
    "可以开始执行",
    "需要执行任务后",
)


@dataclass
class Finding:
    phase: str
    code: str
    severity: str
    message: str
    path: str | None = None

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "phase": self.phase,
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
        }
        if self.path:
            data["path"] = self.path
        return data


def rel(root: Path, path: Path | str | None) -> str | None:
    if path is None:
        return None
    p = Path(path)
    try:
        return str(p.resolve().relative_to(root.resolve())).replace("\\", "/")
    except Exception:
        return str(path).replace("\\", "/")


def add(findings: list[Finding], phase: str, code: str, message: str, path: Path | str | None = None, severity: str = "error") -> None:
    findings.append(Finding(phase=phase, code=code, severity=severity, message=message, path=rel(CASE_ROOT_CONTEXT, path)))


CASE_ROOT_CONTEXT = Path(".")


def load_json(path: Path, findings: list[Finding], phase: str, code: str) -> Any | None:
    if not path.exists():
        add(findings, phase, code, f"missing required JSON file: {path.name}", path)
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        add(findings, phase, code, f"invalid JSON: {type(exc).__name__}: {exc}", path)
        return None
    return data


def ensure_file(findings: list[Finding], phase: str, path: Path, code: str) -> bool:
    if not path.is_file():
        add(findings, phase, code, f"missing required file: {path.name}", path)
        return False
    return True


def ensure_dir(findings: list[Finding], phase: str, path: Path, code: str) -> bool:
    if not path.is_dir():
        add(findings, phase, code, f"missing required directory: {path.name}", path)
        return False
    return True


def collect_schema_findings(case_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    targets = schema_validator.discover_known_json_files(case_root)
    if not targets:
        add(findings, "schema", "schema.no_known_json", "no schema-governed JSON artifacts were found", case_root)
        return findings
    for path, schema_name in targets:
        for issue in schema_validator.validate_file(path, schema_name, schema_validator.schema_dir()):
            add(
                findings,
                "schema",
                f"schema.{schema_name}",
                f"{issue.path}: {issue.message}",
                Path(issue.file),
            )
    return findings


def collect_security_findings(case_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    project = case_root / "repro_project"
    if not project.exists():
        add(findings, "security", "security.missing_project", "cannot run security scan because repro_project is missing", project)
        return findings
    try:
        report = security_scanner.scan(project)
    except Exception as exc:
        add(findings, "security", "security.scan_error", f"security scan failed: {type(exc).__name__}: {exc}", project)
        return findings
    for issue in report.get("issues", []):
        severity = str(issue.get("severity") or "error")
        code = "security.issue" if severity == "error" else "security.warning"
        file_path = project / str(issue.get("file") or "")
        line = issue.get("line")
        line_text = f":{line}" if line else ""
        add(findings, "security", code, f"{issue.get('message')}{line_text}", file_path, severity=severity)
    return findings


def round_number(path: Path, record: Any) -> int:
    if isinstance(record, dict):
        value = record.get("round")
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.isdigit():
            return int(value)
    match = re.search(r"round[_-]?0*(\d+)", path.stem, re.IGNORECASE)
    return int(match.group(1)) if match else 0


def candidate_round_files(audit_dir: Path, stage: str) -> list[Path]:
    if stage == "stage0":
        patterns = [
            "stage0_round_*.json",
            "facts_round_*.json",
            "engineering_facts_round_*.json",
            "01*_facts_round*.json",
        ]
    elif stage == "stage2":
        patterns = [
            "stage2_round_*.json",
            "tasks_round_*.json",
            "repro_tasks_round_*.json",
            "02*_tasks_round*.json",
        ]
    else:
        return []
    seen: set[Path] = set()
    files: list[Path] = []
    for pattern in patterns:
        for path in audit_dir.glob(pattern):
            if path.is_file() and path not in seen:
                seen.add(path)
                files.append(path)
    return sorted(files, key=lambda path: (round_number(path, None), path.name))


def boolish_true(value: Any) -> bool:
    if value is True:
        return True
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "pass", "passed", "ok", "clean", "stop", "stopped", "no_additions"}
    return False


def list_count(value: Any) -> int | None:
    if isinstance(value, list):
        return len(value)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def worker_no_additions(worker: Any) -> bool:
    if not isinstance(worker, dict):
        return False
    if "no_additions" in worker:
        return boolish_true(worker.get("no_additions"))
    status = worker.get("status") or worker.get("decision")
    return boolish_true(status)


def accepted_addition_count(host_merge: Any) -> int | None:
    if not isinstance(host_merge, dict):
        return None
    for key in ("accepted_additions", "accepted_count", "accepted_facts", "accepted_tasks", "additions_accepted"):
        if key in host_merge:
            count = list_count(host_merge.get(key))
            if count is not None:
                return count
    return None


def validation_passed(record: dict[str, Any]) -> bool:
    validation = record.get("validation", record.get("schema_validation"))
    if validation is True:
        return True
    if isinstance(validation, str):
        return validation.strip().lower() in {"pass", "passed", "ok", "clean"}
    if isinstance(validation, dict):
        if validation.get("passed") is True or validation.get("ok") is True:
            return True
        status = str(validation.get("status") or "").lower()
        return status in {"pass", "passed", "ok", "clean"}
    return False


def coverage_clean(coverage: Any) -> bool:
    if coverage is True:
        return True
    if isinstance(coverage, str):
        return coverage.strip().lower() in {"pass", "passed", "ok", "clean", "no_gap", "no_gaps"}
    if not isinstance(coverage, dict):
        return False
    if coverage.get("passed") is True or coverage.get("clean") is True or coverage.get("ok") is True:
        for key in ("missing", "gaps", "open_gaps", "uncovered"):
            value = coverage.get(key)
            if isinstance(value, list) and value:
                return False
        return True
    status = str(coverage.get("status") or "").lower()
    if status in {"pass", "passed", "ok", "clean", "no_gap", "no_gaps"}:
        return True
    return False


def decision_value(stop_or_continue: Any) -> str:
    if isinstance(stop_or_continue, dict):
        for key in ("decision", "action", "status"):
            if key in stop_or_continue:
                return str(stop_or_continue.get(key) or "").strip().lower()
    return str(stop_or_continue or "").strip().lower()


def validate_round_record(findings: list[Finding], phase: str, path: Path, record: Any) -> dict[str, Any] | None:
    if not isinstance(record, dict):
        add(findings, phase, f"{phase}.round_not_object", "round audit record must be a JSON object", path)
        return None
    required = ("worker_a", "worker_b", "host_merge", "coverage_check", "stop_or_continue")
    for key in required:
        if key not in record:
            add(findings, phase, f"{phase}.round_missing_{key}", f"round audit record is missing {key}", path)
    if "validation" not in record and "schema_validation" not in record:
        add(findings, phase, f"{phase}.round_missing_validation", "round audit record is missing validation/schema_validation", path)
    if not validation_passed(record):
        add(findings, phase, f"{phase}.validation_not_passed", "round validation evidence is missing or not passed", path)
    return record


def validate_paired_stage(case_root: Path, phase: str) -> list[Finding]:
    findings: list[Finding] = []
    audit_dir = case_root / "audit"
    if phase == "stage0":
        output_path = case_root / "engineering_facts.json"
        next_path = case_root / "paper_thesis.json"
        stage_name = "Stage 0"
        next_name = "Stage 1"
    elif phase == "stage2":
        output_path = case_root / "repro_tasks.json"
        next_path = case_root / "experiment_index.json"
        stage_name = "Stage 2"
        next_name = "Stage 3"
    else:
        raise ValueError(f"unsupported paired stage: {phase}")

    ensure_file(findings, phase, output_path, f"{phase}.missing_output")
    if not audit_dir.is_dir():
        add(findings, phase, f"{phase}.missing_audit", f"{stage_name} requires an audit directory", audit_dir)
        return findings

    records: list[tuple[Path, dict[str, Any]]] = []
    for path in candidate_round_files(audit_dir, phase):
        record = load_json(path, findings, phase, f"{phase}.invalid_round_json")
        valid = validate_round_record(findings, phase, path, record)
        if valid is not None:
            records.append((path, valid))

    if not records:
        add(
            findings,
            phase,
            f"{phase}.missing_round_record",
            f"{stage_name} has no paired-worker round record with worker_a, worker_b, host_merge, coverage_check, and stop_or_continue",
            audit_dir,
        )
        if next_path.exists():
            add(findings, phase, f"{phase}.advanced_without_gate", f"{next_name} output exists before {stage_name} gate evidence passed", next_path)
        return findings

    latest_path, latest = sorted(records, key=lambda item: (round_number(item[0], item[1]), item[0].name))[-1]
    round_no = round_number(latest_path, latest)
    decision = decision_value(latest.get("stop_or_continue"))
    stopped = decision in {"stop", "stopped", "complete", "completed", "done"}
    continued = decision in {"continue", "continued", "next", "retry", "repeat"}

    if next_path.exists() and not stopped and round_no < 5:
        add(findings, phase, f"{phase}.advanced_without_stop", f"{next_name} output exists but latest {stage_name} round did not stop", latest_path)
    if not stopped and not continued:
        add(findings, phase, f"{phase}.unclear_stop_decision", "stop_or_continue must explicitly say stop or continue", latest_path)

    if stopped and round_no < 5:
        worker_a_no = worker_no_additions(latest.get("worker_a"))
        worker_b_no = worker_no_additions(latest.get("worker_b"))
        accepted = accepted_addition_count(latest.get("host_merge"))
        clean = coverage_clean(latest.get("coverage_check"))
        if not worker_a_no:
            add(findings, phase, f"{phase}.worker_a_not_no_additions", "cannot stop before round 5 unless Worker A explicitly reports no_additions", latest_path)
        if not worker_b_no:
            add(findings, phase, f"{phase}.worker_b_not_no_additions", "cannot stop before round 5 unless Worker B explicitly reports no_additions", latest_path)
        if accepted != 0:
            add(findings, phase, f"{phase}.accepted_additions_before_stop", "cannot stop before round 5 unless host_merge accepted_additions is 0", latest_path)
        if not clean:
            add(findings, phase, f"{phase}.coverage_not_clean", "cannot stop before round 5 unless coverage_check is clean", latest_path)

    return findings


def parse_coverage(value: Any) -> tuple[int | None, int | None]:
    if isinstance(value, str):
        match = re.match(r"\s*(\d+)\s*/\s*(\d+)\s*$", value)
        if match:
            return int(match.group(1)), int(match.group(2))
    if isinstance(value, dict):
        passed = value.get("passed", value.get("completed"))
        total = value.get("total")
        if isinstance(passed, int) and isinstance(total, int):
            return passed, total
    return None, None


def load_repro_tasks(case_root: Path, findings: list[Finding], phase: str) -> list[dict[str, Any]]:
    data = load_json(case_root / "repro_tasks.json", findings, phase, "stage5.missing_repro_tasks")
    tasks = data.get("repro_tasks") if isinstance(data, dict) else None
    if not isinstance(tasks, list) or not tasks:
        add(findings, phase, "stage5.invalid_repro_tasks", "repro_tasks.json must contain a non-empty repro_tasks list", case_root / "repro_tasks.json")
        return []
    out: list[dict[str, Any]] = []
    for index, task in enumerate(tasks):
        if not isinstance(task, dict):
            add(findings, phase, "stage5.invalid_task", f"task at index {index} is not an object", case_root / "repro_tasks.json")
            continue
        out.append(task)
    return out


def task_id(task: dict[str, Any], index: int) -> str:
    value = task.get("task_id")
    return str(value).strip() if value is not None and str(value).strip() else f"task_{index + 1:03d}"


def manifest_tasks(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict):
        return []
    tasks = data.get("tasks")
    return [item for item in tasks if isinstance(item, dict)] if isinstance(tasks, list) else []


def output_subdir_for(task: dict[str, Any], entry: dict[str, Any] | None, index: int) -> str:
    tid = task_id(task, index)
    if entry:
        for key in ("output_subdir", "output_dir", "task_id"):
            value = entry.get(key)
            if isinstance(value, str) and value.strip():
                text = value.replace("\\", "/").strip("/")
                if text.startswith("outputs/"):
                    text = text.split("/", 1)[1]
                return text
    return tid


def path_exists_any(case_root: Path, project: Path, task_dir: Path, value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    raw = value.replace("\\", "/").strip()
    candidates = [
        case_root / raw,
        project / raw,
        task_dir / raw,
        project / "outputs" / raw,
    ]
    return any(path.exists() for path in candidates)


def resolve_existing_path(case_root: Path, project: Path, task_dir: Path, value: Any) -> Path | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.replace("\\", "/").strip()
    candidates = [
        case_root / raw,
        project / raw,
        task_dir / raw,
        project / "outputs" / raw,
    ]
    for path in candidates:
        if path.exists():
            return path
    return None


def is_placeholder_reference(value: Any) -> bool:
    return isinstance(value, str) and bool(PLACEHOLDER_PATTERN.search(value))


def is_visual_evidence_path(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    return Path(value).suffix.lower() in VISUAL_EVIDENCE_EXTENSIONS


def non_empty_list(value: Any) -> bool:
    return isinstance(value, list) and any(str(item).strip() for item in value)


def validate_task_result(
    findings: list[Finding],
    case_root: Path,
    project: Path,
    task: dict[str, Any],
    entry: dict[str, Any] | None,
    index: int,
) -> None:
    tid = task_id(task, index)
    subdir = output_subdir_for(task, entry, index)
    task_dir = project / "outputs" / subdir
    if not task_dir.is_dir():
        add(findings, "stage5", "stage5.missing_task_output_dir", f"missing output directory for task {tid}", task_dir)
        return

    result_path = task_dir / "task_agent_result.json"
    result_md = task_dir / "task_agent_result.md"
    locator_path = task_dir / "paper_target_figure.json"
    result = load_json(result_path, findings, "stage5", "stage5.missing_task_agent_result")
    ensure_file(findings, "stage5", result_md, "stage5.missing_task_agent_result_md")
    if result_md.exists() and len(result_md.read_text(encoding="utf-8", errors="replace").strip()) < 40:
        add(findings, "stage5", "stage5.short_task_agent_result_md", f"task_agent_result.md is too short for task {tid}", result_md)

    locator = load_json(locator_path, findings, "stage5", "stage5.missing_paper_target_figure")
    if not isinstance(result, dict):
        return

    status = str(result.get("status") or "").strip()
    if status.lower() in STAGE4_PLACEHOLDER_STATUSES:
        add(
            findings,
            "stage5",
            "stage5.stage4_placeholder_not_task_writer",
            f"task {tid} still has Stage 4 scaffold status {status!r}; Stage 5 requires an actual task-writer run with final status matched|explained_gap|failed",
            result_path,
        )
    if status not in ALLOWED_TASK_STATUSES:
        add(findings, "stage5", "stage5.invalid_task_status", f"task {tid} has invalid status: {status!r}", result_path)
    if str(result.get("task_id") or "").strip() != tid:
        add(findings, "stage5", "stage5.task_id_mismatch", f"task_agent_result task_id does not match assigned task {tid}", result_path)
    if status == "matched" and not non_empty_list(result.get("evidence_files")):
        add(findings, "stage5", "stage5.matched_without_evidence", f"matched task {tid} must cite evidence_files", result_path)
    if status == "explained_gap":
        for key in ("differences", "possible_causes", "remaining_uncertainties", "evidence_files"):
            if not non_empty_list(result.get(key)):
                add(findings, "stage5", f"stage5.explained_gap_missing_{key}", f"explained_gap task {tid} requires non-empty {key}", result_path)

    for key in ("evidence_files", "local_image_paths", "paper_image_paths"):
        values = result.get(key)
        if isinstance(values, list):
            for value in values:
                if not isinstance(value, str) or not value.strip():
                    continue
                existing = resolve_existing_path(case_root, project, task_dir, value)
                if existing is None:
                    add(findings, "stage5", f"stage5.missing_referenced_{key}", f"task {tid} references missing {key} path: {value}", result_path)
                if key == "paper_image_paths":
                    if is_placeholder_reference(value):
                        add(findings, "stage5", "stage5.placeholder_paper_evidence", f"task {tid} uses placeholder paper evidence path: {value}", result_path)
                    if not is_visual_evidence_path(value):
                        add(findings, "stage5", "stage5.non_visual_paper_evidence", f"task {tid} paper_image_paths must point to a visual locator/crop, not {value}", result_path)

    if status in {"matched", "explained_gap"}:
        if not non_empty_list(result.get("local_image_paths")):
            add(findings, "stage5", "stage5.missing_local_image_evidence", f"task {tid} must cite a local output image or locator", result_path)
        if not non_empty_list(result.get("paper_image_paths")):
            add(findings, "stage5", "stage5.missing_paper_image_evidence", f"task {tid} must cite a paper crop or locator image", result_path)

    if not isinstance(locator, dict):
        return
    for key in ("target_figure", "confidence", "reason"):
        if not isinstance(locator.get(key), str) or not str(locator.get(key)).strip():
            add(findings, "stage5", f"stage5.locator_missing_{key}", f"paper_target_figure.json requires non-empty {key}", locator_path)
    if "source_page" not in locator and "source_pages" not in locator:
        add(findings, "stage5", "stage5.locator_missing_source_page", "paper_target_figure.json requires source_page or source_pages", locator_path)
    for key in ("fallback_used", "contains_only_target"):
        if not isinstance(locator.get(key), bool):
            add(findings, "stage5", f"stage5.locator_missing_{key}", f"paper_target_figure.json requires boolean {key}", locator_path)
    if not non_empty_list(locator.get("paper_image_paths")):
        add(findings, "stage5", "stage5.locator_missing_paper_image_paths", "paper_target_figure.json requires non-empty paper_image_paths", locator_path)
    else:
        for value in locator.get("paper_image_paths", []):
            if not isinstance(value, str) or not value.strip():
                continue
            if not path_exists_any(case_root, project, task_dir, value):
                add(findings, "stage5", "stage5.locator_missing_referenced_image", f"paper locator references missing path: {value}", locator_path)
            if is_placeholder_reference(value):
                add(findings, "stage5", "stage5.locator_placeholder_image", f"paper locator uses placeholder paper evidence path: {value}", locator_path)
            if not is_visual_evidence_path(value):
                add(findings, "stage5", "stage5.locator_non_visual_image", f"paper locator must point to a visual crop/locator, not {value}", locator_path)
    if status == "matched" and locator.get("fallback_used") is True and str(locator.get("confidence") or "").strip().lower() == "high":
        add(findings, "stage5", "stage5.high_confidence_fallback_match", f"matched task {tid} cannot claim high confidence while fallback_used=true", locator_path)


def attempt_is_smoke(attempt: Any) -> bool:
    if not isinstance(attempt, dict):
        return False
    haystack = " ".join(str(attempt.get(key) or "") for key in ("profile", "command", "config", "task_id")).lower()
    return "smoke" in haystack


def attempt_success(attempt: Any) -> bool:
    if not isinstance(attempt, dict):
        return False
    code = attempt.get("returncode")
    if code is None:
        code = attempt.get("return_code")
    return code == 0 or str(code).strip() == "0"


def validate_runtime(findings: list[Finding], case_root: Path, task_ids: list[str]) -> None:
    runtime_path = case_root / "runtime_result.json"
    runtime = load_json(runtime_path, findings, "stage5", "stage5.missing_runtime_result")
    if not isinstance(runtime, dict):
        return
    if runtime.get("enabled") is not True:
        add(findings, "stage5", "stage5.runtime_not_enabled", "runtime_result.enabled must be true for final completion", runtime_path)
    if runtime.get("passed") is not True:
        add(findings, "stage5", "stage5.runtime_not_passed", "runtime_result.passed must be true for final completion", runtime_path)
    passed, total = parse_coverage(runtime.get("coverage"))
    attempts = runtime.get("attempts")
    status_haystack = json.dumps(
        {
            "status": runtime.get("status"),
            "smoke_test": runtime.get("smoke_test"),
            "full_execution": runtime.get("full_execution"),
        },
        ensure_ascii=False,
    ).lower()
    if (
        passed == 0
        and total == len(task_ids)
        and (not isinstance(attempts, list) or not attempts)
    ) or any(marker in status_haystack for marker in ("ready_for_execution", "prepared", "pending", "not_started")):
        add(
            findings,
            "stage5",
            "stage5.stage4_runtime_placeholder",
            "runtime_result describes Stage 4 readiness/placeholders, not Stage 5 task-writer execution; coverage is not accepted until full task runs are recorded",
            runtime_path,
        )
    if passed is None or total is None:
        add(findings, "stage5", "stage5.coverage_unparseable", "runtime_result.coverage must be parseable as passed/total", runtime_path)
    else:
        if total != len(task_ids):
            add(findings, "stage5", "stage5.coverage_total_mismatch", f"coverage total {total} does not match {len(task_ids)} repro task(s)", runtime_path)
        if passed != total:
            add(findings, "stage5", "stage5.coverage_not_full", f"runtime coverage is {passed}/{total}, not full", runtime_path)

    not_started_tasks: list[str] = []
    if isinstance(attempts, list):
        for attempt in attempts:
            if not isinstance(attempt, dict):
                continue
            status = str(attempt.get("status") or "").strip().lower()
            tid = str(attempt.get("task_id") or attempt.get("profile") or "").strip()
            if status in STAGE4_PLACEHOLDER_STATUSES and tid:
                not_started_tasks.append(tid)
    if not_started_tasks:
        add(
            findings,
            "stage5",
            "stage5.not_started_tasks_remaining",
            "runtime_result still contains not-started/pending task(s); Stage 5 repair must run or defensibly fail each task writer: " + ", ".join(not_started_tasks),
            runtime_path,
        )
        blocker_text = json.dumps(
            {
                "status": runtime.get("status"),
                "blocker": runtime.get("blocker"),
                "reason": runtime.get("reason"),
                "message": runtime.get("message"),
                "partial_success": runtime.get("partial_success"),
            },
            ensure_ascii=False,
        )
        if FALSE_BLOCKER_PATTERN.search(blocker_text):
            add(
                findings,
                "stage5",
                "stage5.false_blocker_remaining_tasks",
                "remaining unrun tasks or time needed is not a real blocker; continue Stage 5 repair by running missing task writers instead of stopping",
                runtime_path,
            )

    completed = runtime.get("completed_profiles")
    if isinstance(completed, list):
        completed_set = {str(item) for item in completed}
        missing = [tid for tid in task_ids if tid not in completed_set]
        if missing:
            add(findings, "stage5", "stage5.completed_profiles_missing_tasks", f"completed_profiles does not include task(s): {', '.join(missing)}", runtime_path)
    else:
        add(findings, "stage5", "stage5.completed_profiles_missing", "runtime_result.completed_profiles must be present", runtime_path)

    per_task = runtime.get("per_task")
    if per_task is not None:
        if not isinstance(per_task, list):
            add(findings, "stage5", "stage5.per_task_not_list", "runtime_result.per_task must be a list when present", runtime_path)
        elif len(per_task) != len(task_ids):
            add(findings, "stage5", "stage5.per_task_count_mismatch", "runtime_result.per_task count must match repro_tasks count", runtime_path)
    if runtime.get("host_repeated_full") is True:
        add(findings, "stage5", "stage5.host_repeated_full", "host_repeated_full=true means the host repeated dispatcher-wide full execution", runtime_path)

    if not isinstance(attempts, list) or not attempts:
        add(findings, "stage5", "stage5.no_run_attempts", "runtime_result.attempts must contain at least one run attempt", runtime_path)
    else:
        successful = [attempt for attempt in attempts if attempt_success(attempt)]
        successful_full = [attempt for attempt in successful if not attempt_is_smoke(attempt)]
        if not successful_full:
            add(findings, "stage5", "stage5.smoke_only_runtime", "only smoke run evidence was found; final completion requires full task execution evidence", runtime_path)


def validate_task_writer_records(case_root: Path, task_ids: list[str]) -> list[Finding]:
    findings: list[Finding] = []
    records_path = case_root / "audit" / "03c_task_writers_records.json"
    records = load_json(records_path, findings, "stage5", "stage5.missing_task_writer_records")
    if not isinstance(records, dict):
        return findings
    items = records.get("tasks")
    if not isinstance(items, list):
        stage4_records = records.get("records")
        if isinstance(stage4_records, list):
            pending_count = 0
            for item in stage4_records:
                if isinstance(item, dict) and str(item.get("writer_status") or item.get("status") or "").strip().lower() in STAGE4_PLACEHOLDER_STATUSES:
                    pending_count += 1
            add(
                findings,
                "stage5",
                "stage5.stage4_records_not_task_writers",
                f"03c_task_writers_records.json contains Stage 4 placeholder records, not the required Stage 5 tasks list ({pending_count} placeholder record(s))",
                records_path,
            )
        add(findings, "stage5", "stage5.task_writer_records_not_list", "03c_task_writers_records.json must contain a tasks list", records_path)
        return findings
    if len(items) != len(task_ids):
        if 0 < len(items) < len(task_ids):
            add(
                findings,
                "stage5",
                "stage5.partial_task_writer_execution",
                f"only {len(items)} of {len(task_ids)} task writer(s) recorded; Stage 5 must dispatch or sequentially simulate one writer per repro task before stopping",
                records_path,
            )
        add(findings, "stage5", "stage5.task_writer_count_mismatch", f"task writer count {len(items)} does not match repro task count {len(task_ids)}", records_path)
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            add(findings, "stage5", "stage5.task_writer_record_not_object", "task writer record must be an object", records_path)
            continue
        tid = str(item.get("task_id") or "").strip()
        if not tid:
            add(findings, "stage5", "stage5.task_writer_missing_task_id", "task writer record is missing task_id", records_path)
            continue
        seen.add(tid)
        status = str(item.get("task_writer_status") or item.get("status") or "").strip()
        if status.lower() in STAGE4_PLACEHOLDER_STATUSES:
            add(
                findings,
                "stage5",
                "stage5.stage4_record_not_task_writer",
                f"task writer record {tid} is still Stage 4 placeholder status {status!r}; Stage 5 requires an actual task-writer run",
                records_path,
            )
        if status not in ALLOWED_TASK_STATUSES:
            add(findings, "stage5", "stage5.task_writer_invalid_status", f"task writer {tid} has invalid status {status!r}", records_path)
        if item.get("structural_ok") is False:
            add(findings, "stage5", "stage5.task_writer_structural_not_ok", f"task writer {tid} structural_ok is false", records_path)
    missing = [tid for tid in task_ids if tid not in seen]
    if missing:
        add(findings, "stage5", "stage5.task_writer_missing_tasks", f"missing task writer record(s): {', '.join(missing)}", records_path)
    return findings


def validate_stage5(case_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    tasks = load_repro_tasks(case_root, findings, "stage5")
    task_ids = [task_id(task, index) for index, task in enumerate(tasks)]
    project = case_root / "repro_project"
    ensure_file(findings, "stage5", case_root / "repro_project_manifest.json", "stage5.missing_repro_project_manifest")
    ensure_dir(findings, "stage5", project, "stage5.missing_repro_project")
    ensure_dir(findings, "stage5", project / "tasks", "stage5.missing_tasks_dir")
    ensure_dir(findings, "stage5", project / "configs", "stage5.missing_configs_dir")
    ensure_dir(findings, "stage5", project / "outputs", "stage5.missing_outputs_dir")

    manifest_path = project / "tasks_manifest.json"
    manifest = load_json(manifest_path, findings, "stage5", "stage5.missing_tasks_manifest")
    entries = manifest_tasks(manifest)
    by_task_id = {str(entry.get("task_id") or "").strip(): entry for entry in entries if str(entry.get("task_id") or "").strip()}
    if isinstance(manifest, dict):
        if tasks and len(entries) != len(tasks):
            add(findings, "stage5", "stage5.tasks_manifest_count_mismatch", f"tasks_manifest has {len(entries)} task(s), repro_tasks has {len(tasks)}", manifest_path)
        for tid in task_ids:
            if tid not in by_task_id:
                add(findings, "stage5", "stage5.tasks_manifest_missing_task", f"tasks_manifest is missing task {tid}", manifest_path)

    if task_ids:
        validate_runtime(findings, case_root, task_ids)
        findings.extend(validate_task_writer_records(case_root, task_ids))
    if project.exists():
        for index, task in enumerate(tasks):
            validate_task_result(findings, case_root, project, task, by_task_id.get(task_id(task, index)), index)

    smoke_markers = list(project.glob("*smoke*")) + list((project / "outputs").glob("**/*smoke*")) if project.exists() else []
    if smoke_markers and not (case_root / "runtime_result.json").exists():
        add(findings, "stage5", "stage5.smoke_without_runtime", "smoke artifacts exist but runtime_result.json is missing; smoke cannot stand in for final execution", smoke_markers[0])
    return findings


def read_text_safe(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def runtime_passed(case_root: Path) -> bool:
    data = read_json_loose(case_root / "runtime_result.json")
    return isinstance(data, dict) and data.get("enabled") is True and data.get("passed") is True


def read_json_loose(path: Path) -> Any | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def saved_gate_passed(case_root: Path, phase: str) -> bool:
    report = read_json_loose(case_root / "audit" / f"protocol_gate_{phase}.json")
    return isinstance(report, dict) and report.get("overall_pass") is True


def runtime_task_statuses(case_root: Path) -> dict[str, str]:
    data = read_json_loose(case_root / "runtime_result.json")
    if not isinstance(data, dict):
        return {}
    out: dict[str, str] = {}
    per_task = data.get("per_task")
    if not isinstance(per_task, list):
        return out
    for item in per_task:
        if not isinstance(item, dict):
            continue
        tid = str(item.get("task_id") or "").strip()
        if not tid:
            continue
        status = str(item.get("status") or "").strip()
        if not status and item.get("passed") is True:
            status = "matched"
        if status:
            out[tid] = status
    return out


def validate_final_artifacts(case_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for name in ("review.md", "risk_report.json", "result_review.md"):
        ensure_file(findings, "final", case_root / name, f"final.missing_{name}")
    if not saved_gate_passed(case_root, "stage5"):
        add(
            findings,
            "final",
            "final.stage6_before_stage5_gate",
            "Stage 6/final completion requires saved audit/protocol_gate_stage5.json with overall_pass=true",
            case_root / "audit" / "protocol_gate_stage5.json",
        )
    if runtime_passed(case_root):
        review_path = case_root / "review.md"
        result_review_path = case_root / "result_review.md"
        for path in (review_path, result_review_path):
            text = read_text_safe(path)
            lower = text.lower()
            for marker in STALE_REPORT_MARKERS:
                if marker.lower() in lower:
                    add(findings, "final", "final.stale_report_status", f"{path.name} still contains pre-execution marker {marker!r} after runtime passed", path)
        result_text = read_text_safe(result_review_path).lower()
        for tid, status in runtime_task_statuses(case_root).items():
            if tid.lower() not in result_text:
                add(findings, "final", "final.result_review_missing_task", f"result_review.md does not mention task {tid}", result_review_path)
            if status in ALLOWED_TASK_STATUSES and status.lower() not in result_text:
                add(findings, "final", "final.result_review_missing_status", f"result_review.md does not record final status {status!r} for task {tid}", result_review_path)
    risk_path = case_root / "risk_report.json"
    risk = read_json_loose(risk_path)
    if isinstance(risk, dict):
        verdict = risk.get("reproducibility_verdict")
        if isinstance(verdict, str) and verdict.strip() and verdict.strip() not in ALLOWED_VERDICTS:
            add(
                findings,
                "final",
                "final.unsupported_risk_verdict",
                f"risk_report.json uses unsupported reproducibility_verdict {verdict!r}; use risk-only language or the schema enum",
                risk_path,
            )
    return findings


def run_phase(case_root: Path, phase: str) -> list[Finding]:
    if phase == "stage0":
        return validate_paired_stage(case_root, "stage0")
    if phase == "stage2":
        return validate_paired_stage(case_root, "stage2")
    if phase == "stage5":
        return validate_stage5(case_root)
    if phase == "final":
        findings: list[Finding] = []
        findings.extend(collect_schema_findings(case_root))
        findings.extend(collect_security_findings(case_root))
        findings.extend(validate_paired_stage(case_root, "stage0"))
        findings.extend(validate_paired_stage(case_root, "stage2"))
        findings.extend(validate_stage5(case_root))
        findings.extend(validate_final_artifacts(case_root))
        return findings
    raise ValueError(f"unknown phase: {phase}")


def report_dict(case_root: Path, phase: str, findings: list[Finding]) -> dict[str, Any]:
    errors = [finding for finding in findings if finding.severity == "error"]
    warnings = [finding for finding in findings if finding.severity != "error"]
    return {
        "overall_pass": not errors,
        "case_root": str(case_root),
        "phase": phase,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "findings": [finding.as_dict() for finding in findings],
    }


def print_report(report: dict[str, Any]) -> None:
    status = "PASS" if report["overall_pass"] else "FAIL"
    print(f"[{status}] protocol gate phase={report['phase']} errors={report['error_count']} warnings={report['warning_count']}")
    for index, finding in enumerate(report["findings"], start=1):
        path = f" ({finding['path']})" if finding.get("path") else ""
        print(f"{index}. [{finding['severity']}] {finding['code']}: {finding['message']}{path}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Protocol gate for the portable geng paper reproduction skill.")
    parser.add_argument("--case-root", type=Path, required=True, help="case directory to validate")
    parser.add_argument("--phase", choices=PHASES, required=True, help="gate phase to run")
    parser.add_argument("--report", type=Path, help="optional JSON report output path")
    return parser


def main(argv: list[str] | None = None) -> int:
    global CASE_ROOT_CONTEXT
    parser = build_parser()
    args = parser.parse_args(argv)
    case_root = args.case_root.resolve()
    CASE_ROOT_CONTEXT = case_root
    if not case_root.is_dir():
        print(f"[FAIL] not a directory: {case_root}", file=sys.stderr)
        return 2
    try:
        findings = run_phase(case_root, args.phase)
    except Exception as exc:
        print(f"[FAIL] protocol gate crashed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    report = report_dict(case_root, args.phase, findings)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[INFO] wrote report: {args.report}")
    print_report(report)
    return 0 if report["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
