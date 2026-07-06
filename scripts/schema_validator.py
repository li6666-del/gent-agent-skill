#!/usr/bin/env python3
"""Validate JSON artifacts against the geng-agent schema copies.

This script is intentionally standalone: it does not import geng_agent and it does not
define a second hand-written schema vocabulary. It reads JSON Schema files from the
local ``schemas/`` directory, then applies the few geng-agent Pydantic validators that
are not expressible in the exported JSON Schema.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


MAX_FILE_CHARS = 2_000_000
REQUIRED_RESULT_REVIEW_DIMENSIONS = {
    "artifact_coverage",
    "reproduction_logic",
    "trend_shape",
    "metric_axis_scale",
    "baseline_comparison",
    "statistical_reliability",
    "conclusion_support",
}

DEFAULT_SCHEMA_FILES = {
    "engineering_facts": "engineering_facts.schema.json",
    "experiment_index": "experiment_index.schema.json",
    "paper_thesis": "paper_thesis.schema.json",
    "repair_manifest": "repair_manifest.schema.json",
    "repro_project_file": "repro_project_file.schema.json",
    "repro_project_manifest": "repro_project_manifest.schema.json",
    "repro_project_plan": "repro_project_plan.schema.json",
    "repro_tasks": "repro_tasks.schema.json",
    "reproducibility_verdict": "reproducibility_verdict.schema.json",
    "result_review": "result_review.schema.json",
    "result_review_experiment": "result_review_experiment.schema.json",
}

CASE_FILE_SCHEMAS = {
    "engineering_facts.json": "engineering_facts",
    "experiment_index.json": "experiment_index",
    "paper_thesis.json": "paper_thesis",
    "repair_manifest.json": "repair_manifest",
    "repro_project_file.json": "repro_project_file",
    "repro_project_manifest.json": "repro_project_manifest",
    "repro_project_plan.json": "repro_project_plan",
    "repro_tasks.json": "repro_tasks",
    "reproducibility_verdict.json": "reproducibility_verdict",
    "result_review.json": "result_review",
    "result_review_experiment.json": "result_review_experiment",
}


@dataclass
class ValidationIssue:
    file: str
    schema: str
    path: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {
            "file": self.file,
            "schema": self.schema,
            "path": self.path,
            "message": self.message,
        }


def schema_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "schemas"


def json_path(parts: list[str | int]) -> str:
    if not parts:
        return "$"
    out = "$"
    for part in parts:
        if isinstance(part, int):
            out += f"[{part}]"
        else:
            out += f".{part}"
    return out


def resolve_ref(root_schema: dict[str, Any], ref: str) -> Any:
    if not ref.startswith("#/"):
        raise ValueError(f"only local JSON Schema refs are supported: {ref}")
    current: Any = root_schema
    for token in ref[2:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        current = current[token]
    return current


def type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def validate_schema_node(
    value: Any,
    schema: dict[str, Any],
    root_schema: dict[str, Any],
    path: list[str | int],
    issues: list[str],
) -> None:
    if "$ref" in schema:
        validate_schema_node(value, resolve_ref(root_schema, str(schema["$ref"])), root_schema, path, issues)
        return

    for keyword in ("anyOf", "oneOf"):
        variants = schema.get(keyword)
        if isinstance(variants, list):
            variant_errors: list[list[str]] = []
            matches = 0
            for variant in variants:
                local_issues: list[str] = []
                validate_schema_node(value, variant, root_schema, path, local_issues)
                if not local_issues:
                    matches += 1
                variant_errors.append(local_issues)
            if keyword == "anyOf" and matches < 1:
                issues.append(f"{json_path(path)}: does not match any allowed schema variant")
            if keyword == "oneOf" and matches != 1:
                issues.append(f"{json_path(path)}: expected exactly one matching schema variant, got {matches}")
            return

    expected_type = schema.get("type")
    if isinstance(expected_type, list):
        if not any(type_matches(value, item) for item in expected_type):
            issues.append(f"{json_path(path)}: expected type {expected_type}, got {type_name(value)}")
            return
    elif isinstance(expected_type, str):
        if not type_matches(value, expected_type):
            issues.append(f"{json_path(path)}: expected type {expected_type}, got {type_name(value)}")
            return

    if "enum" in schema and value not in schema["enum"]:
        issues.append(f"{json_path(path)}: value {value!r} is not one of {schema['enum']!r}")

    if isinstance(value, str):
        min_length = schema.get("minLength")
        max_length = schema.get("maxLength")
        if isinstance(min_length, int) and len(value) < min_length:
            issues.append(f"{json_path(path)}: string length {len(value)} is less than {min_length}")
        if isinstance(max_length, int) and len(value) > max_length:
            issues.append(f"{json_path(path)}: string length {len(value)} exceeds {max_length}")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
        if isinstance(minimum, (int, float)) and value < minimum:
            issues.append(f"{json_path(path)}: value {value} is less than {minimum}")
        if isinstance(maximum, (int, float)) and value > maximum:
            issues.append(f"{json_path(path)}: value {value} exceeds {maximum}")

    if isinstance(value, list):
        min_items = schema.get("minItems")
        max_items = schema.get("maxItems")
        if isinstance(min_items, int) and len(value) < min_items:
            issues.append(f"{json_path(path)}: array length {len(value)} is less than {min_items}")
        if isinstance(max_items, int) and len(value) > max_items:
            issues.append(f"{json_path(path)}: array length {len(value)} exceeds {max_items}")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value):
                validate_schema_node(item, item_schema, root_schema, path + [index], issues)

    if isinstance(value, dict):
        properties = schema.get("properties")
        if not isinstance(properties, dict):
            properties = {}
        required = schema.get("required")
        if isinstance(required, list):
            for field in required:
                if field not in value:
                    issues.append(f"{json_path(path + [str(field)])}: required field is missing")
        if schema.get("additionalProperties") is False:
            allowed = set(properties)
            for key in value:
                if key not in allowed:
                    issues.append(f"{json_path(path + [key])}: additional property is not allowed")
        for key, child_schema in properties.items():
            if key in value and isinstance(child_schema, dict):
                validate_schema_node(value[key], child_schema, root_schema, path + [key], issues)


def validate_dimension_coverage(doc: Any, schema_name: str, issues: list[str]) -> None:
    if schema_name == "result_review_experiment":
        reviews = doc.get("dimension_reviews") if isinstance(doc, dict) else None
        check_dimension_list(reviews, ["dimension_reviews"], issues)
    elif schema_name == "result_review":
        experiments = doc.get("experiment_reviews") if isinstance(doc, dict) else None
        if isinstance(experiments, list):
            for index, experiment in enumerate(experiments):
                reviews = experiment.get("dimension_reviews") if isinstance(experiment, dict) else None
                check_dimension_list(reviews, ["experiment_reviews", index, "dimension_reviews"], issues)


def check_dimension_list(value: Any, path: list[str | int], issues: list[str]) -> None:
    if not isinstance(value, list):
        return
    dimensions = [item.get("dimension") for item in value if isinstance(item, dict)]
    dimension_set = set(dim for dim in dimensions if isinstance(dim, str))
    missing = sorted(REQUIRED_RESULT_REVIEW_DIMENSIONS - dimension_set)
    duplicates = sorted({dim for dim in dimensions if isinstance(dim, str) and dimensions.count(dim) > 1})
    if missing:
        issues.append(f"{json_path(path)}: missing required review dimensions: {', '.join(missing)}")
    if duplicates:
        issues.append(f"{json_path(path)}: repeated review dimensions: {', '.join(duplicates)}")


def validate_file_payloads(value: Any, schema_name: str, issues: list[str]) -> None:
    if schema_name in {"repro_project_manifest", "repair_manifest"} and isinstance(value, dict):
        files = value.get("files")
        if isinstance(files, list):
            for index, item in enumerate(files):
                validate_manifest_file_payload(item, ["files", index], issues)
    elif schema_name == "repro_project_file" and isinstance(value, dict):
        validate_content_lines_total(value.get("content_lines"), ["content_lines"], issues)


def validate_manifest_file_payload(item: Any, path: list[str | int], issues: list[str]) -> None:
    if not isinstance(item, dict):
        return
    if "content_lines" in item:
        validate_content_lines_total(item.get("content_lines"), path + ["content_lines"], issues)
    if "content_b64" in item:
        raw = item.get("content_b64")
        if not isinstance(raw, str):
            return
        try:
            decoded = base64.b64decode(raw, validate=True)
        except (binascii.Error, ValueError):
            issues.append(f"{json_path(path + ['content_b64'])}: must be valid base64")
            return
        if len(decoded) > MAX_FILE_CHARS:
            issues.append(f"{json_path(path + ['content_b64'])}: decoded payload exceeds {MAX_FILE_CHARS} bytes")
        try:
            decoded.decode("utf-8")
        except UnicodeDecodeError:
            issues.append(f"{json_path(path + ['content_b64'])}: decoded payload must be UTF-8 text")


def validate_content_lines_total(value: Any, path: list[str | int], issues: list[str]) -> None:
    if not isinstance(value, list) or not all(isinstance(line, str) for line in value):
        return
    total = sum(len(line) + 1 for line in value)
    if total > MAX_FILE_CHARS:
        issues.append(f"{json_path(path)}: combined content_lines size {total} exceeds {MAX_FILE_CHARS}")


def load_schema(schema_name: str, schemas_path: Path) -> dict[str, Any]:
    filename = DEFAULT_SCHEMA_FILES.get(schema_name)
    if filename is None:
        available = ", ".join(sorted(DEFAULT_SCHEMA_FILES))
        raise ValueError(f"unknown schema {schema_name!r}; available: {available}")
    path = schemas_path / filename
    return json.loads(path.read_text(encoding="utf-8"))


def validate_data(data: Any, schema_name: str, schemas_path: Path) -> list[str]:
    schema = load_schema(schema_name, schemas_path)
    issues: list[str] = []
    validate_schema_node(data, schema, schema, [], issues)
    validate_file_payloads(data, schema_name, issues)
    validate_dimension_coverage(data, schema_name, issues)
    return issues


def validate_file(path: Path, schema_name: str, schemas_path: Path) -> list[ValidationIssue]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [ValidationIssue(str(path), schema_name, "$", f"invalid JSON: {exc}")]
    except OSError as exc:
        return [ValidationIssue(str(path), schema_name, "$", f"cannot read file: {exc}")]

    return [
        ValidationIssue(str(path), schema_name, issue.split(": ", 1)[0], issue.split(": ", 1)[1] if ": " in issue else issue)
        for issue in validate_data(data, schema_name, schemas_path)
    ]


def discover_known_json_files(root: Path) -> list[tuple[Path, str]]:
    discovered: list[tuple[Path, str]] = []
    for path in sorted(root.rglob("*.json")):
        if "__pycache__" in path.parts:
            continue
        schema_name = CASE_FILE_SCHEMAS.get(path.name)
        if schema_name:
            discovered.append((path, schema_name))
    return discovered


def print_issues(issues: list[ValidationIssue]) -> None:
    if not issues:
        print("[PASS] all schema checks passed")
        return
    print(f"[FAIL] {len(issues)} schema issue(s)")
    for index, issue in enumerate(issues, start=1):
        print(f"{index}. [{issue.schema}] {issue.file} {issue.path}: {issue.message}")


def write_report(path: Path, issues: list[ValidationIssue]) -> None:
    report = {
        "overall_pass": not issues,
        "issue_count": len(issues),
        "issues": [issue.to_dict() for issue in issues],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate geng-agent JSON artifacts against copied schemas.")
    parser.add_argument("--schema", choices=sorted(DEFAULT_SCHEMA_FILES), help="schema name for a single input file")
    parser.add_argument("--input", "-i", type=Path, help="JSON file to validate")
    parser.add_argument("--all", dest="all_dir", type=Path, help="case directory to scan for known JSON artifact names")
    parser.add_argument("--schema-dir", type=Path, default=schema_dir(), help="directory containing *.schema.json files")
    parser.add_argument("--report", type=Path, help="optional JSON report path; no report is written unless provided")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.all_dir:
        if not args.all_dir.is_dir():
            print(f"[FAIL] not a directory: {args.all_dir}", file=sys.stderr)
            return 1
        targets = discover_known_json_files(args.all_dir)
        if not targets:
            print(f"[FAIL] no known schema-governed JSON files found under {args.all_dir}", file=sys.stderr)
            return 1
        issues: list[ValidationIssue] = []
        for path, schema_name in targets:
            issues.extend(validate_file(path, schema_name, args.schema_dir))
    elif args.schema and args.input:
        issues = validate_file(args.input, args.schema, args.schema_dir)
    else:
        parser.error("use --schema <name> --input <file>, or --all <case-dir>")
        return 2

    print_issues(issues)
    if args.report:
        write_report(args.report, issues)
        print(f"[INFO] wrote report: {args.report}")
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
