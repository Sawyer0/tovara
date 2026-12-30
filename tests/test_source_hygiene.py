"""Source hygiene and determinism checks."""

from __future__ import annotations

import ast
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCANNER_PATH = Path(__file__).resolve()
REPO_SCAN_DIRS = ("packages", "services", "scripts", "evals", "tests")

BANNED_IDENTIFIERS = frozenset(
    {
        "util",
        "utils",
        "helper",
        "helpers",
        "common",
        "shared",
        "misc",
        "manager",
        "handler",
        "handlers",
    }
)
_ENVIRONMENT_NAMES = frozenset({"environ", "getenv"})
_HOME_PATH_PATTERN = re.compile(r"/(?:home|Users)/[A-Za-z0-9._-]+")
_SQL_CLOCK_PATTERN = re.compile(
    r"(?<![.\w])NOW\s*\(|\bCURRENT_TIMESTAMP\b|\blocaltime\b|\bcurrent_date\b|"
    r"\bunixepoch\s*\(",
    re.IGNORECASE,
)
_BANNED_COMMENT_PATTERN = re.compile(r"#.*\b(?:TODO|FIXME|XXX)\b")


def _iter_python_files(root: Path) -> list[Path]:
    if not root.exists():
        return []
    files: list[Path] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        if path.resolve() == SCANNER_PATH:
            continue
        files.append(path)
    return files


def _has_banned_token(name: str) -> bool:
    lowered = name.lower()
    tokens = [token for token in lowered.split("_") if token]
    return lowered in BANNED_IDENTIFIERS or any(token in BANNED_IDENTIFIERS for token in tokens)


def _parse_module(path: Path, violations: list[str]) -> ast.Module | None:
    try:
        source = path.read_text(encoding="utf-8")
        return ast.parse(source, filename=str(path))
    except (OSError, UnicodeDecodeError, SyntaxError) as error:
        violations.append(f"{path}: unable to parse Python source: {error}")
        return None


def find_banned_filename_violations(root: Path) -> list[str]:
    violations: list[str] = []
    for path in _iter_python_files(root):
        relative = path.relative_to(root)
        for directory in relative.parts[:-1]:
            if _has_banned_token(directory):
                violations.append(f"{path}: banned package directory {directory!r}")
        if _has_banned_token(path.stem):
            violations.append(f"{path}: banned filename identifier {path.stem!r}")
    return violations


class _IdentifierVisitor(ast.NodeVisitor):
    def __init__(self, path: Path) -> None:
        self.path = path
        self.violations: list[str] = []

    def _record(self, identifier: str, lineno: int) -> None:
        if identifier.lower() in BANNED_IDENTIFIERS:
            self.violations.append(f"{self.path}:{lineno}: banned identifier {identifier!r}")

    def _record_attribute_target(self, target: ast.expr) -> None:
        if isinstance(target, ast.Attribute):
            self._record(target.attr, target.lineno)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for element in target.elts:
                self._record_attribute_target(element)
        elif isinstance(target, ast.Starred):
            self._record_attribute_target(target.value)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._record(node.name, node.lineno)
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._record(node.name, node.lineno)
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._record(node.name, node.lineno)
        self.generic_visit(node)

    def visit_arg(self, node: ast.arg) -> None:
        self._record(node.arg, node.lineno)
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        self._record(node.id, node.lineno)

    def visit_Global(self, node: ast.Global) -> None:
        for name in node.names:
            self._record(name, node.lineno)

    def visit_Nonlocal(self, node: ast.Nonlocal) -> None:
        for name in node.names:
            self._record(name, node.lineno)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.asname is not None:
                self._record(alias.asname, node.lineno)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        for alias in node.names:
            if alias.asname is not None:
                self._record(alias.asname, node.lineno)

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            self._record_attribute_target(target)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self._record_attribute_target(node.target)
        self.generic_visit(node)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        self._record_attribute_target(node.target)
        self.generic_visit(node)

    def visit_NamedExpr(self, node: ast.NamedExpr) -> None:
        self._record_attribute_target(node.target)
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name is not None:
            self._record(node.name, node.lineno)
        self.generic_visit(node)


def find_banned_identifier_violations(root: Path) -> list[str]:
    violations: list[str] = []
    for path in _iter_python_files(root):
        tree = _parse_module(path, violations)
        if tree is None:
            continue
        visitor = _IdentifierVisitor(path)
        visitor.visit(tree)
        violations.extend(visitor.violations)
    return violations


def _is_packages_or_services_settings(path: Path, root: Path) -> bool:
    try:
        relative = path.relative_to(root)
    except ValueError:
        return False
    parts = relative.parts
    if len(parts) == 3 and parts[0] in {"packages", "services"} and parts[-1] == "settings.py":
        return True
    return root.name in {"packages", "services"} and len(parts) == 2 and parts[-1] == "settings.py"


class _EnvironmentAccessVisitor(ast.NodeVisitor):
    def __init__(
        self,
        path: Path,
        *,
        allow_env_access: bool,
        allow_pydantic_settings: bool,
    ) -> None:
        self.path = path
        self.allow_env_access = allow_env_access
        self.allow_pydantic_settings = allow_pydantic_settings
        self.violations: list[str] = []
        self._os_names: set[str] = {"os"}

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name == "os":
                self._os_names.add(alias.asname if alias.asname is not None else "os")
            is_pydantic_settings = alias.name == "pydantic_settings" or alias.name.startswith(
                "pydantic_settings."
            )
            if is_pydantic_settings and not self.allow_pydantic_settings:
                self.violations.append(
                    f"{self.path}:{node.lineno}: forbidden pydantic_settings import "
                    f"{alias.name!r} outside packages/*/settings.py or services/*/settings.py"
                )
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module == "os":
            for alias in node.names:
                if alias.name in _ENVIRONMENT_NAMES and not self.allow_env_access:
                    self.violations.append(
                        f"{self.path}:{node.lineno}: forbidden environment import "
                        f"{alias.name} outside settings.py"
                    )
        is_pydantic_settings = node.module is not None and (
            node.module == "pydantic_settings" or node.module.startswith("pydantic_settings.")
        )
        if is_pydantic_settings and not self.allow_pydantic_settings:
            self.violations.append(
                f"{self.path}:{node.lineno}: forbidden pydantic_settings import "
                f"{node.module!r} outside packages/*/settings.py or services/*/settings.py"
            )
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if (
            isinstance(node.value, ast.Name)
            and node.value.id in self._os_names
            and node.attr in _ENVIRONMENT_NAMES
            and not self.allow_env_access
        ):
            self.violations.append(
                f"{self.path}:{node.lineno}: forbidden environment access "
                f"{node.value.id}.{node.attr} outside settings.py"
            )
        self.generic_visit(node)


def find_environment_access_violations(root: Path) -> list[str]:
    violations: list[str] = []
    for path in _iter_python_files(root):
        tree = _parse_module(path, violations)
        if tree is None:
            continue
        visitor = _EnvironmentAccessVisitor(
            path,
            allow_env_access=path.name == "settings.py",
            allow_pydantic_settings=_is_packages_or_services_settings(path, root),
        )
        visitor.visit(tree)
        violations.extend(visitor.violations)
    return violations


def _line_number(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def find_text_hygiene_violations(root: Path) -> list[str]:
    violations: list[str] = []
    for path in _iter_python_files(root):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for match in _HOME_PATH_PATTERN.finditer(text):
            lineno = _line_number(text, match.start())
            violations.append(f"{path}:{lineno}: hardcoded home path {match.group(0)!r}")
        for match in _SQL_CLOCK_PATTERN.finditer(text):
            lineno = _line_number(text, match.start())
            violations.append(f"{path}:{lineno}: banned SQL clock token {match.group(0)!r}")
        for match in _BANNED_COMMENT_PATTERN.finditer(text):
            lineno = _line_number(text, match.start())
            violations.append(f"{path}:{lineno}: banned comment marker {match.group(0).strip()!r}")
    return violations


def scan_hygiene(root: Path) -> list[str]:
    violations = find_banned_filename_violations(root)
    violations.extend(find_banned_identifier_violations(root))
    violations.extend(find_environment_access_violations(root))
    violations.extend(find_text_hygiene_violations(root))
    return violations


def scan_repository(repo_root: Path = REPO_ROOT) -> list[str]:
    violations: list[str] = []
    for directory_name in REPO_SCAN_DIRS:
        directory = repo_root / directory_name
        if directory.exists():
            violations.extend(scan_hygiene(directory))
    return violations


def test_banned_filename_is_reported(tmp_path: Path) -> None:
    (tmp_path / ("utils" + ".py")).write_text("x = 1\n", encoding="utf-8")
    (tmp_path / ("my_" + "helper" + ".py")).write_text("x = 2\n", encoding="utf-8")

    violations = find_banned_filename_violations(tmp_path)

    assert len(violations) == 2
    assert all("banned filename identifier" in item for item in violations)


def test_banned_package_directory_is_reported(tmp_path: Path) -> None:
    package_dir = tmp_path / ("utils" + "_pkg")
    package_dir.mkdir()
    (package_dir / "__init__.py").write_text("", encoding="utf-8")
    banned_dir = tmp_path / "utils"
    banned_dir.mkdir()
    (banned_dir / "__init__.py").write_text("", encoding="utf-8")

    violations = find_banned_filename_violations(tmp_path)

    assert len(violations) == 2
    assert all("banned package directory" in item for item in violations)


def test_banned_identifiers_are_reported(tmp_path: Path) -> None:
    bad_arg = "handler"
    bad_attr = "manager"
    source = (
        "def compute(" + bad_arg + ": int) -> int:\n"
        "    " + bad_attr + " = " + bad_arg + " + 1\n"
        "    return " + bad_attr + "\n"
        "global " + bad_attr + "\n"
    )
    (tmp_path / "bad_names.py").write_text(source, encoding="utf-8")

    violations = find_banned_identifier_violations(tmp_path)

    joined = "\n".join(violations)
    assert bad_arg in joined
    assert bad_attr in joined


def test_banned_class_and_async_function_names_are_reported(tmp_path: Path) -> None:
    source = "class " + "shared" + ":\n    pass\nasync def " + "misc" + "() -> None:\n    pass\n"
    (tmp_path / "bad_classes.py").write_text(source, encoding="utf-8")

    violations = find_banned_identifier_violations(tmp_path)

    assert len(violations) == 2


def test_asname_assigned_attribute_and_except_name_are_reported(tmp_path: Path) -> None:
    source = (
        "import json as " + "util" + "\n"
        "from pathlib import Path as " + "helper" + "\n"
        "class Holder:\n"
        "    pass\n"
        "def build(target: Holder) -> None:\n"
        "    target." + "handler" + " = None\n"
        "    try:\n"
        "        pass\n"
        "    except ValueError as " + "common" + ":\n"
        "        pass\n"
    )
    (tmp_path / "bad_aliases.py").write_text(source, encoding="utf-8")

    violations = find_banned_identifier_violations(tmp_path)

    joined = "\n".join(violations)
    for banned in ("util", "helper", "handler", "common"):
        assert banned in joined


def test_environment_access_outside_settings_is_reported(tmp_path: Path) -> None:
    source = (
        "import os\n"
        "def read_value() -> str:\n"
        "    return os." + "environ" + "['TOVARA_TOKEN']\n"
        "from os import " + "getenv" + "\n"
    )
    (tmp_path / "not_settings.py").write_text(source, encoding="utf-8")
    (tmp_path / "settings.py").write_text(
        "import os\nvalue = os." + "environ" + "['DATA_DIR']\n",
        encoding="utf-8",
    )

    violations = find_environment_access_violations(tmp_path)

    assert len(violations) == 2
    assert all("not_settings.py" in item for item in violations)


def test_aliased_os_and_pydantic_settings_imports_are_reported(tmp_path: Path) -> None:
    packages_dir = tmp_path / "packages" / "demo"
    packages_dir.mkdir(parents=True)
    (packages_dir / "not_settings.py").write_text(
        "import os as _os\n"
        "from pydantic_settings import BaseSettings\n"
        "def read_value() -> str:\n"
        "    return _os." + "environ" + "['TOVARA_TOKEN']\n",
        encoding="utf-8",
    )
    (packages_dir / "settings.py").write_text(
        "from pydantic_settings import BaseSettings\n",
        encoding="utf-8",
    )

    violations = find_environment_access_violations(tmp_path)

    joined = "\n".join(violations)
    assert len(violations) == 2
    assert str(packages_dir / "not_settings.py") in joined
    assert "pydantic_settings" in joined
    assert "_os." in joined
    assert str(packages_dir / "settings.py") not in joined


def test_home_path_sql_clock_and_comment_markers_are_reported(
    tmp_path: Path,
) -> None:
    snippet = (
        'db_path = "' + "/ho" + 'me/alice/data/tovara.sqlite"\n'
        'query = "SELECT ' + "CURRENT" + '_TIMESTAMP"\n'
        'query_two = "SELECT ' + "NOW" + '()"\n'
        'query_three = "SELECT ' + "unix" + 'epoch()"\n'
        "# " + "TO" + "DO" + ": remove this note\n"
    )
    (tmp_path / "bad_text.py").write_text(snippet, encoding="utf-8")

    violations = find_text_hygiene_violations(tmp_path)

    joined = "\n".join(violations)
    assert "hardcoded home path" in joined
    assert "banned SQL clock token" in joined
    assert "banned comment marker" in joined
    assert len(violations) == 5


def test_clean_source_passes(tmp_path: Path) -> None:
    source = (
        "from __future__ import annotations\n"
        "\n"
        "def compute_total(first: int, second: int) -> int:\n"
        "    total = first + second\n"
        "    return total\n"
    )
    (tmp_path / "clean_module.py").write_text(source, encoding="utf-8")

    assert scan_hygiene(tmp_path) == []


def test_repository_source_hygiene_passes() -> None:
    assert scan_repository(REPO_ROOT) == []
