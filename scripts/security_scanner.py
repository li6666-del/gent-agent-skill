#!/usr/bin/env python3
r"""Static guard for generated geng reproduction projects.

The policy constants mirror ``C:\Users\84475\Documents\耿同学agent\geng_agent\security.py``.
This script is standalone so a generic agent can run it without importing the agent project.
"""

from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ALLOWED_REQUIREMENTS = {
    "numpy",
    "scipy",
    "matplotlib",
    "scikit-learn",
    "sklearn",
    "reedsolo",
    "pillow",
    "pandas",
    "sympy",
    "numba",
    "torch",
    "scikit-commpy",
    "galois",
    "networkx",
    "h5py",
    "tqdm",
}

REQUIREMENT_IMPORT_NAMES = {
    "scikit-learn": {"sklearn"},
    "sklearn": {"sklearn"},
    "pillow": {"PIL"},
    "scikit-commpy": {"commpy"},
}

IMPORT_REQUIREMENT_NAMES = {
    "sklearn": "scikit-learn",
    "PIL": "pillow",
    "commpy": "scikit-commpy",
    "mpl_toolkits": "matplotlib",
}

FORBIDDEN_IMPORTS = {
    "socket",
    "requests",
    "urllib",
    "http",
    "ftplib",
    "paramiko",
    "subprocess",
    "multiprocessing",
    "webbrowser",
    "ctypes",
    "importlib",
    "asyncio",
    "pty",
    "winreg",
}

FORBIDDEN_BUILTINS = {
    "eval",
    "exec",
    "compile",
    "__import__",
    "getattr",
    "setattr",
    "delattr",
    "globals",
    "vars",
}

FORBIDDEN_DUNDER_ATTRS = {
    "__getattribute__",
    "__subclasses__",
    "__bases__",
    "__mro__",
    "__globals__",
    "__builtins__",
    "__reduce__",
    "__reduce_ex__",
    "__code__",
}

FORBIDDEN_CALLS = {
    "os.system",
    "os.popen",
    "os.startfile",
    "os.spawnl",
    "os.spawnle",
    "os.spawnlp",
    "os.spawnlpe",
    "os.spawnv",
    "os.spawnve",
    "os.spawnvp",
    "os.spawnvpe",
    "os.execl",
    "os.execle",
    "os.execlp",
    "os.execlpe",
    "os.execv",
    "os.execve",
    "os.execvp",
    "os.execvpe",
    "os.posix_spawn",
    "os.posix_spawnp",
    "os.remove",
    "os.unlink",
    "os.rmdir",
    "shutil.rmtree",
    "shutil.move",
    "subprocess.run",
    "subprocess.call",
    "subprocess.Popen",
    "asyncio.create_subprocess_exec",
    "asyncio.create_subprocess_shell",
    "Path.home",
    "Path.expanduser",
}

SENSITIVE_ENV_KEYS = {
    "GENG_LLM_API_KEY",
    "OPENAI_API_KEY",
    "DEEPSEEK_API_KEY",
    "ANTHROPIC_API_KEY",
    "HF_TOKEN",
    "HUGGINGFACE_HUB_TOKEN",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AZURE_OPENAI_API_KEY",
    "GOOGLE_API_KEY",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
}

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{12,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9_\-\.]{12,}", re.IGNORECASE),
    re.compile(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*['\"]?[^'\"\s]+"),
]

TRUSTED_RUNTIME_FILES = {
    "src/_io.py",
    "src/_backend.py",
}


@dataclass
class Issue:
    file: str
    line: int
    severity: str
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "line": self.line,
            "severity": self.severity,
            "message": self.message,
        }


def import_names_for_requirement(package: str) -> set[str]:
    return REQUIREMENT_IMPORT_NAMES.get(package, {package.replace("-", "_")})


def requirement_name_for_import(import_root: str) -> str:
    return IMPORT_REQUIREMENT_NAMES.get(import_root, import_root.lower().replace("_", "-"))


def collect_local_module_roots(root: Path) -> set[str]:
    modules: set[str] = set()
    for path in root.iterdir():
        if path.name.startswith("."):
            continue
        if path.is_dir() and (path / "__init__.py").exists():
            modules.add(path.name)
        elif path.is_file() and path.suffix == ".py":
            modules.add(path.stem)
    if (root / "src").is_dir():
        modules.add("src")
    return modules


def iter_project_python_files(root: Path):
    for py_file in root.rglob("*.py"):
        rel_parts = py_file.relative_to(root).parts
        if "__pycache__" in rel_parts or "repair_logs" in rel_parts or "outputs" in rel_parts:
            continue
        if py_file.relative_to(root).as_posix() in TRUSTED_RUNTIME_FILES:
            continue
        yield py_file


def is_third_party_import(root_name: str, local_modules: set[str]) -> bool:
    if not root_name or root_name in local_modules:
        return False
    if root_name in FORBIDDEN_IMPORTS:
        return False
    stdlib_names = getattr(sys, "stdlib_module_names", set())
    if root_name in stdlib_names or root_name in sys.builtin_module_names:
        return False
    return True


def collect_imports_from_node(node: ast.Import | ast.ImportFrom, local_modules: set[str]) -> list[dict[str, Any]]:
    imports: list[dict[str, Any]] = []
    if isinstance(node, ast.Import):
        names = [alias.name for alias in node.names]
    elif node.level:
        names = []
    else:
        names = [node.module or ""]
    for name in names:
        root_name = name.split(".", 1)[0]
        if is_third_party_import(root_name, local_modules):
            imports.append({"name": name, "root": root_name, "line": getattr(node, "lineno", 0)})
    return imports


def catches_broad_exception(node: ast.Try) -> bool:
    for handler in node.handlers:
        if handler.type is None:
            return True
        if isinstance(handler.type, ast.Name) and handler.type.id in {"Exception", "BaseException"}:
            return True
        if isinstance(handler.type, ast.Tuple):
            for item in handler.type.elts:
                if isinstance(item, ast.Name) and item.id in {"Exception", "BaseException"}:
                    return True
    return False


def call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = call_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def parse_requirements(root: Path) -> tuple[set[str], list[Issue]]:
    path = root / "requirements.txt"
    issues: list[Issue] = []
    declared: set[str] = set()
    if not path.exists():
        return declared, [Issue("requirements.txt", 0, "error", "requirements.txt is missing")]

    for line_no, raw_line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("-") or "://" in line or "@" in line or "\\" in line or "/" in line:
            issues.append(Issue("requirements.txt", line_no, "error", f"disallowed requirement syntax: {line}"))
            continue
        package = re.split(r"[<>=!~\[]", line, maxsplit=1)[0].strip().lower().replace("_", "-")
        declared.add(package)
        if package not in ALLOWED_REQUIREMENTS:
            issues.append(Issue("requirements.txt", line_no, "error", f"package is not whitelisted: {package}"))
            continue
        for import_name in import_names_for_requirement(package):
            if importlib.util.find_spec(import_name) is None:
                issues.append(Issue("requirements.txt", line_no, "error", f"declared package is not installed: {package} (import {import_name})"))
    return declared, issues


def validate_import_requirements(root: Path, declared_packages: set[str]) -> list[Issue]:
    issues: list[Issue] = []
    local_modules = collect_local_module_roots(root)
    for py_file in iter_project_python_files(root):
        rel = py_file.relative_to(root).as_posix()
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8", errors="replace"), filename=rel)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for import_ref in collect_imports_from_node(node, local_modules):
                    package = requirement_name_for_import(import_ref["root"])
                    if package not in declared_packages:
                        issues.append(Issue(rel, int(import_ref["line"]), "error", f"third-party import is not declared in requirements.txt: {import_ref['name']} (expected package {package})"))
                    elif importlib.util.find_spec(import_ref["root"]) is None:
                        issues.append(Issue(rel, int(import_ref["line"]), "error", f"third-party import is declared but not installed: {import_ref['name']}"))
            elif isinstance(node, ast.Try) and catches_broad_exception(node):
                guarded: list[dict[str, Any]] = []
                for child in node.body:
                    if isinstance(child, (ast.Import, ast.ImportFrom)):
                        guarded.extend(collect_imports_from_node(child, local_modules))
                for import_ref in guarded:
                    issues.append(Issue(rel, int(import_ref["line"]), "error", f"third-party import is guarded by broad try/except and may silently degrade scientific behavior: {import_ref['name']}"))
    return issues


def scan_python_safety(root: Path) -> list[Issue]:
    issues: list[Issue] = []
    local_modules = collect_local_module_roots(root)
    for py_file in iter_project_python_files(root):
        rel = py_file.relative_to(root).as_posix()
        try:
            text = py_file.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(text, filename=rel)
        except SyntaxError as exc:
            issues.append(Issue(rel, int(exc.lineno or 0), "error", f"syntax error: {exc.msg}"))
            continue

        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                issues.append(Issue(rel, 0, "error", "possible hard-coded secret or token pattern"))
                break
        for env_key in SENSITIVE_ENV_KEYS:
            if env_key in text:
                issues.append(Issue(rel, 0, "error", f"sensitive environment key referenced: {env_key}"))

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root_name = alias.name.split(".", 1)[0]
                    if root_name in FORBIDDEN_IMPORTS:
                        issues.append(Issue(rel, int(node.lineno), "error", f"forbidden import: {alias.name}"))
            elif isinstance(node, ast.ImportFrom):
                root_name = (node.module or "").split(".", 1)[0]
                if root_name in FORBIDDEN_IMPORTS:
                    issues.append(Issue(rel, int(node.lineno), "error", f"forbidden import: {node.module}"))
            elif isinstance(node, ast.Call):
                name = call_name(node.func)
                if name in FORBIDDEN_CALLS:
                    issues.append(Issue(rel, int(getattr(node, "lineno", 0)), "error", f"forbidden call: {name}"))
                if name in FORBIDDEN_BUILTINS:
                    issues.append(Issue(rel, int(getattr(node, "lineno", 0)), "error", f"forbidden dynamic builtin: {name}"))
                if name in {"open", "Path", "PurePath"}:
                    issues.extend(check_absolute_path_literal(node, rel))
            elif isinstance(node, ast.Attribute):
                if node.attr in FORBIDDEN_DUNDER_ATTRS:
                    issues.append(Issue(rel, int(getattr(node, "lineno", 0)), "error", f"forbidden reflection attribute: {node.attr}"))
                name = call_name(node)
                if name in {"os.environ", "os.getenv"}:
                    issues.append(Issue(rel, int(getattr(node, "lineno", 0)), "error", f"forbidden environment access: {name}"))

        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                # Force collection once so unknown non-stdlib imports surface even if requirements are absent.
                collect_imports_from_node(node, local_modules)
    return issues


def check_absolute_path_literal(node: ast.Call, rel: str) -> list[Issue]:
    if not node.args:
        return []
    first = node.args[0]
    if isinstance(first, ast.Constant) and isinstance(first.value, str):
        value = first.value
        if re.match(r"^[A-Za-z]:[\\/]", value) or value.startswith(("/", "\\")):
            return [Issue(rel, int(getattr(node, "lineno", 0)), "error", f"absolute path literal is forbidden: {value}")]
    return []


def scan(root: Path) -> dict[str, Any]:
    if not root.is_dir():
        raise FileNotFoundError(f"not a directory: {root}")
    declared, req_issues = parse_requirements(root)
    issues = req_issues + validate_import_requirements(root, declared) + scan_python_safety(root)
    scanned_files = sum(1 for _ in iter_project_python_files(root))
    return {
        "overall_pass": not issues,
        "scanned_files": scanned_files,
        "allowed_requirements": sorted(ALLOWED_REQUIREMENTS),
        "issue_count": len(issues),
        "issues": [issue.to_dict() for issue in issues],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Static safety scan for a geng reproduction project.")
    parser.add_argument("--dir", type=Path, required=True, help="repro_project directory to scan")
    parser.add_argument("--output", "--report", dest="output", type=Path, help="optional JSON report path")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        report = scan(args.dir)
    except Exception as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[INFO] wrote report: {args.output}")

    status = "PASS" if report["overall_pass"] else "FAIL"
    print(f"[{status}] scanned_files={report['scanned_files']} issues={report['issue_count']}")
    for index, issue in enumerate(report["issues"], start=1):
        line = f":{issue['line']}" if issue["line"] else ""
        print(f"{index}. {issue['file']}{line} [{issue['severity']}]: {issue['message']}")
    return 0 if report["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
