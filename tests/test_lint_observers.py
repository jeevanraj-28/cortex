import ast
import os
from pathlib import Path

import pytest


def test_lint_no_forbidden_psutil_calls_in_observers():
    """Enforce that observers NEVER import or reference psutil directly.
    
    All OS interaction must happen in the adapters.
    """
    src_dir = Path(__file__).parent.parent / "src" / "cortex_v1" / "core" / "observers"
    assert src_dir.exists(), f"Observers directory not found: {src_dir}"

    violations = []
    
    for root, _, files in os.walk(src_dir):
        for file in files:
            if not file.endswith(".py"):
                continue
                
            file_path = Path(root) / file
            
            with open(file_path, encoding="utf-8") as f:
                content = f.read()
                
            try:
                tree = ast.parse(content, filename=str(file_path))
            except SyntaxError as e:
                violations.append(f"Syntax error in {file_path}: {e}")
                continue
                
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == "psutil" or alias.name.startswith("psutil."):
                            violations.append(f"{file_path.name}:{node.lineno} - Illegal import of {alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    if node.module and (node.module == "psutil" or node.module.startswith("psutil.")):
                        violations.append(f"{file_path.name}:{node.lineno} - Illegal from-import of {node.module}")
                elif isinstance(node, ast.Name):
                    if node.id == "psutil":
                        violations.append(f"{file_path.name}:{node.lineno} - Illegal reference to 'psutil'")

    if violations:
        pytest.fail("Found forbidden psutil usage in observers:\n" + "\n".join(violations))


def test_lint_no_forbidden_psutil_calls_in_core_non_adapters():
    """Enforce that core observation, events, detection, timeline, and storage modules never import psutil."""
    core_dir = Path(__file__).parent.parent / "src" / "cortex_v1" / "core"
    forbidden_subs = {"observers", "events", "detection", "episodes", "timeline", "selfmon", "storage"}

    violations = []
    for sub in sorted(forbidden_subs):
        sub_dir = core_dir / sub
        if not sub_dir.exists():
            continue

        for root, _, files in os.walk(sub_dir):
            if "__pycache__" in root:
                continue
            for file in files:
                if not file.endswith(".py"):
                    continue

                file_path = Path(root) / file
                with open(file_path, encoding="utf-8") as f:
                    content = f.read()

                try:
                    tree = ast.parse(content, filename=str(file_path))
                except SyntaxError as e:
                    violations.append(f"Syntax error in {file_path}: {e}")
                    continue

                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            if alias.name == "psutil" or alias.name.startswith("psutil."):
                                violations.append(f"{file_path.name}:{node.lineno} - Illegal import of {alias.name}")
                    elif isinstance(node, ast.ImportFrom):
                        if node.module and (node.module == "psutil" or node.module.startswith("psutil.")):
                            violations.append(f"{file_path.name}:{node.lineno} - Illegal from-import of {node.module}")
                    elif isinstance(node, ast.Name):
                        if node.id == "psutil":
                            violations.append(f"{file_path.name}:{node.lineno} - Illegal reference to 'psutil'")

    if violations:
        pytest.fail("Found forbidden psutil usage in core outside adapters:\n" + "\n".join(violations))


