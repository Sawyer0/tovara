"""One-way hexagonal import boundary checks."""

from __future__ import annotations

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
_FORBIDDEN_CORE_TOP_LEVEL = frozenset({"services", "apps"})


def _iter_python_files(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    return sorted(path for path in root.rglob("*.py") if "__pycache__" not in path.parts)


def _import_targets(node: ast.Import | ast.ImportFrom) -> list[tuple[str, int]]:
    targets: list[tuple[str, int]] = []
    if isinstance(node, ast.Import):
        for alias in node.names:
            targets.append((alias.name, node.lineno))
        return targets
    if node.level > 0 or node.module is None:
        return targets
    if node.module == "services":
        for alias in node.names:
            targets.append((f"services.{alias.name}", node.lineno))
        return targets
    targets.append((node.module, node.lineno))
    return targets


def _parse_module(path: Path, violations: list[str]) -> ast.Module | None:
    try:
        source = path.read_text(encoding="utf-8")
        return ast.parse(source, filename=str(path))
    except (OSError, UnicodeDecodeError, SyntaxError) as error:
        violations.append(f"{path}: unable to parse Python source: {error}")
        return None


def find_core_import_violations(core_root: Path) -> list[str]:
    violations: list[str] = []
    for path in _iter_python_files(core_root):
        tree = _parse_module(path, violations)
        if tree is None:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            for target, lineno in _import_targets(node):
                top_level = target.split(".", maxsplit=1)[0]
                if top_level in _FORBIDDEN_CORE_TOP_LEVEL:
                    violations.append(
                        f"{path}:{lineno}: forbidden import {target!r} in tovara_core"
                    )
    return violations


def _service_import_message(path: Path, lineno: int, target: str, service_name: str) -> str | None:
    parts = target.split(".")
    top_level = parts[0]
    if top_level == "apps":
        return f"{path}:{lineno}: import of {target!r} forbidden in services/{service_name}"
    if top_level == "services":
        target_service = parts[1] if len(parts) > 1 else ""
        if target_service != service_name:
            return (
                f"{path}:{lineno}: cross-service import {target!r} "
                f"forbidden in services/{service_name}"
            )
    return None


def find_service_import_violations(services_root: Path) -> list[str]:
    violations: list[str] = []
    if not services_root.is_dir():
        return violations
    service_dirs = sorted(
        entry for entry in services_root.iterdir() if entry.is_dir() and entry.name != "__pycache__"
    )
    for service_dir in service_dirs:
        service_name = service_dir.name
        for path in _iter_python_files(service_dir):
            tree = _parse_module(path, violations)
            if tree is None:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, (ast.Import, ast.ImportFrom)):
                    continue
                for target, lineno in _import_targets(node):
                    message = _service_import_message(path, lineno, target, service_name)
                    if message is not None:
                        violations.append(message)
    return violations


def find_import_violations(repo_root: Path) -> list[str]:
    violations = find_core_import_violations(repo_root / "packages" / "tovara_core")
    violations.extend(find_service_import_violations(repo_root / "services"))
    return violations


def test_core_import_of_services_is_reported(tmp_path: Path) -> None:
    core_root = tmp_path / "packages" / "tovara_core"
    core_root.mkdir(parents=True)
    offending = core_root / "leak.py"
    offending.write_text("from services.mcp_api.main import app\n", encoding="utf-8")

    violations = find_import_violations(tmp_path)

    assert len(violations) == 1
    assert "services.mcp_api.main" in violations[0]
    assert "leak.py" in violations[0]
    assert ":1:" in violations[0]


def test_core_import_of_apps_and_relative_imports(tmp_path: Path) -> None:
    core_root = tmp_path / "packages" / "tovara_core"
    core_root.mkdir(parents=True)
    (core_root / "bad_apps.py").write_text("import apps\n", encoding="utf-8")
    (core_root / "bad_video.py").write_text("from apps.video import z\n", encoding="utf-8")
    nested = core_root / "nested"
    nested.mkdir()
    (nested / "clean.py").write_text(
        "from __future__ import annotations\nfrom . import sibling\n", encoding="utf-8"
    )

    violations = find_import_violations(tmp_path)

    assert len(violations) == 2
    joined = "\n".join(violations)
    assert "apps" in joined
    assert "apps.video" in joined
    assert "clean.py" not in joined


def test_service_sibling_and_app_imports_are_reported(tmp_path: Path) -> None:
    service_root = tmp_path / "services" / "a"
    service_root.mkdir(parents=True)
    offending = service_root / "x.py"
    offending.write_text("from services.b import y\nimport apps.video\n", encoding="utf-8")

    violations = find_import_violations(tmp_path)

    assert len(violations) == 2
    joined = "\n".join(violations)
    assert "services.b" in joined
    assert "apps.video" in joined
    assert str(offending) in joined


def test_clean_core_and_service_imports_pass(tmp_path: Path) -> None:
    core_root = tmp_path / "packages" / "tovara_core"
    core_root.mkdir(parents=True)
    (core_root / "clean_core.py").write_text(
        "from __future__ import annotations\nimport sqlite3\n"
        "from tovara_core.clock import Clock\nfrom .clock import format_utc\n",
        encoding="utf-8",
    )
    service_root = tmp_path / "services" / "a"
    service_root.mkdir(parents=True)
    (service_root / "clean_service.py").write_text(
        "from __future__ import annotations\nfrom tovara_core.clock import Clock\n"
        "from services.a import internal\nfrom . import local_module\n",
        encoding="utf-8",
    )
    (tmp_path / "services" / "__init__.py").write_text("", encoding="utf-8")

    assert find_import_violations(tmp_path) == []


def test_repository_respects_import_boundaries() -> None:
    assert find_import_violations(REPO_ROOT) == []
