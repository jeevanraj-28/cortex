"""AST lint test asserting no repository method builds SQL via f-strings or format interpolation."""
from __future__ import annotations

import ast
import pathlib

import pytest


def test_no_repository_method_builds_sql_by_interpolation() -> None:
    repo_dir = pathlib.Path(__file__).parent.parent / "src" / "cortex_v1" / "core" / "storage" / "repositories"
    if not repo_dir.exists():
        pytest.fail(f"Repository directory {repo_dir} does not exist!")

    py_files = list(repo_dir.glob("*.py"))
    assert len(py_files) > 0, "No repository python files found!"

    violations: list[str] = []
    for file_path in py_files:
        tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
        for node in ast.walk(tree):
            # Check for Statement(sql=f"...", ...) or JoinedStr in Statement
            if isinstance(node, ast.Call):
                func_name = ""
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr

                if func_name == "Statement":
                    if node.args and isinstance(node.args[0], ast.JoinedStr):
                        violations.append(f"{file_path.name}:{node.lineno} uses f-string for Statement.sql")
                    for kw in node.keywords:
                        if kw.arg == "sql" and isinstance(kw.value, ast.JoinedStr):
                            violations.append(f"{file_path.name}:{node.lineno} uses f-string for Statement.sql")

    assert not violations, "SQL string interpolation detected in repositories:\n" + "\n".join(violations)
