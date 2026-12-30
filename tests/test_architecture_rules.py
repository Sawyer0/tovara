"""Architecture rules: line caps, SQL isolation, async DB boundary, outbox parity."""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import cast

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_MAX_LINES = 250
FRONTEND_MAX_LINES = 200
_SERVICE_SQL_RATCHET: frozenset[str] = frozenset()
_SQL_STATEMENT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bSELECT\b[\s\S]*?\bFROM\b", re.IGNORECASE),
    re.compile(r"\bINSERT\s+(?:OR\s+\w+\s+)?INTO\b", re.IGNORECASE),
    re.compile(r"\bREPLACE\s+INTO\b", re.IGNORECASE),
    re.compile(r"\bUPDATE\s+[A-Za-z_]\w*\s+SET\b", re.IGNORECASE),
    re.compile(r"\bDELETE\s+FROM\b", re.IGNORECASE),
    re.compile(r"\bPRAGMA\s+\w+", re.IGNORECASE),
    re.compile(r"\bCREATE\s+(?:UNIQUE\s+)?(?:TABLE|INDEX)\b", re.IGNORECASE),
)
_BLOCKING_DB_ATTRS = frozenset(
    {
        "connect",
        "execute",
        "executemany",
        "executescript",
        "fetchone",
        "fetchall",
        "commit",
        "rollback",
        "immediate_transaction",
        "open_sqlite",
        "initialize_schema",
    }
)
_BLOCKING_DB_FUNCTIONS = frozenset(
    {"open_sqlite", "initialize_schema", "immediate_transaction", "connect"}
)
_REQUIRED_SECURITY_TOKENS: tuple[str, ...] = (
    "Referrer-Policy",
    "no-referrer",
    "X-Content-Type-Options",
    "nosniff",
    "Content-Security-Policy",
    "frame-ancestors 'none'",
)


def _iter_python_files(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    return sorted(path for path in root.rglob("*.py") if "__pycache__" not in path.parts)


def find_backend_line_violations(root: Path) -> list[str]:
    violations: list[str] = []
    for tree_name in (Path("packages") / "tovara_core", Path("services")):
        tree_root = root / tree_name
        for path in _iter_python_files(tree_root):
            text = path.read_text(encoding="utf-8")
            line_count = len(text.splitlines())
            if line_count > BACKEND_MAX_LINES:
                violations.append(
                    f"{path}: {line_count} lines exceeds {BACKEND_MAX_LINES}-line backend limit"
                )
    return violations


def find_frontend_line_violations(root: Path) -> list[str]:
    src_root = root / "apps" / "video" / "src"
    if not src_root.is_dir():
        return []
    violations: list[str] = []
    for path in sorted(src_root.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix not in {".ts", ".tsx"}:
            continue
        if ".test." in path.name or ".spec." in path.name:
            continue
        text = path.read_text(encoding="utf-8")
        line_count = len(text.splitlines())
        if line_count > FRONTEND_MAX_LINES:
            violations.append(
                f"{path}: {line_count} lines exceeds {FRONTEND_MAX_LINES}-line frontend limit"
            )
    return violations


_EXACT_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")


def _check_package_pin(
    pkg_path: Path,
    section_name: str,
    pkg_name: str,
    ver: str,
) -> list[str]:
    violations: list[str] = []
    if pkg_name == "@remotion/sfx":
        violations.append(f"{pkg_path}: {section_name}.@remotion/sfx is forbidden")
    if not _EXACT_SEMVER_RE.match(ver):
        violations.append(
            f"{pkg_path}: {section_name}.{pkg_name}={ver!r} must be an exact x.y.z pin"
        )
    if pkg_name.startswith("@remotion/") and ver != "4.0.552":
        violations.append(f"{pkg_path}: expected {pkg_name}==4.0.552, got {ver!r}")
    return violations


def _validate_pin_section(
    pkg_path: Path,
    section_name: str,
    raw_section: object,
    required_versions: dict[str, str],
) -> list[str]:
    if not isinstance(raw_section, dict):
        return [f"{pkg_path}: {section_name} must be an object"]
    section = cast(dict[str, object], raw_section)
    violations: list[str] = []
    for pkg_name, raw_ver in section.items():
        violations.extend(_check_package_pin(pkg_path, section_name, pkg_name, str(raw_ver)))
    for req_pkg, req_ver in required_versions.items():
        if section.get(req_pkg) != req_ver:
            violations.append(f"{pkg_path}: expected {req_pkg}=={req_ver}")
    return violations


def find_video_package_pin_violations(root: Path) -> list[str]:
    pkg_path = root / "apps" / "video" / "package.json"
    if not pkg_path.is_file():
        return []
    raw_decoded: object = json.loads(pkg_path.read_text(encoding="utf-8"))
    if not isinstance(raw_decoded, dict):
        return [f"{pkg_path}: package.json must be a JSON object"]
    decoded = cast(dict[str, object], raw_decoded)
    violations = _validate_pin_section(
        pkg_path,
        "dependencies",
        decoded.get("dependencies", {}),
        {"remotion": "4.0.552"},
    )
    violations.extend(
        _validate_pin_section(
            pkg_path,
            "devDependencies",
            decoded.get("devDependencies", {}),
            {"typescript": "5.9.3"},
        )
    )
    return violations


def _docstring_node_ids(tree: ast.AST) -> set[int]:
    docstring_ids: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not node.body:
            continue
        first = node.body[0]
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            docstring_ids.add(id(first.value))
    return docstring_ids


def _iter_non_docstring_strings(tree: ast.AST) -> Iterator[ast.Constant]:
    docstring_ids = _docstring_node_ids(tree)
    for node in ast.walk(tree):
        if id(node) in docstring_ids:
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node


def find_service_sql_violations(root: Path) -> list[str]:
    violations: list[str] = []
    for path in _iter_python_files(root / "services"):
        relative_path = path.relative_to(root).as_posix()
        if relative_path in _SERVICE_SQL_RATCHET:
            continue
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(path))
        except (OSError, UnicodeDecodeError, SyntaxError) as error:
            violations.append(f"{path}: unable to parse Python source: {error}")
            continue
        for node in _iter_non_docstring_strings(tree):
            value = node.value
            assert isinstance(value, str)
            for pattern in _SQL_STATEMENT_PATTERNS:
                for match in pattern.finditer(value):
                    statement = " ".join(match.group(0).upper().split())
                    violations.append(
                        f"{path}:{node.lineno}: raw SQL statement {statement!r} "
                        "forbidden in services/"
                    )
    return violations


def _receiver_chain(expr: ast.expr) -> list[str]:
    parts: list[str] = []
    current = expr
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if isinstance(current, ast.Name):
        parts.append(current.id)
    return parts


def _is_repo_receiver(expr: ast.expr) -> bool:
    for part in _receiver_chain(expr):
        lowered = part.lower()
        if (
            lowered in {"repo", "repository"}
            or lowered.endswith("_repo")
            or lowered.endswith("_repository")
            or lowered.endswith("repository")
        ):
            return True
    return False


def _is_allowed_offload(func: ast.expr) -> bool:
    if isinstance(func, ast.Name) and func.id == "run_in_threadpool":
        return True
    if not isinstance(func, ast.Attribute):
        return False
    if func.attr == "run_in_threadpool":
        return True
    return (
        func.attr == "to_thread" and isinstance(func.value, ast.Name) and func.value.id == "asyncio"
    )


def _is_blocking_db_call(func: ast.expr) -> bool:
    if isinstance(func, ast.Name):
        return func.id in _BLOCKING_DB_FUNCTIONS or func.id.endswith("Repository")
    if not isinstance(func, ast.Attribute):
        return False
    if func.attr in _BLOCKING_DB_ATTRS or func.attr.endswith("Repository"):
        return True
    return _is_repo_receiver(func.value)


class AsyncBodyVisitor(ast.NodeVisitor):
    """Flag blocking DB calls reached directly inside an async def body."""

    def __init__(self, path: str = "<snippet>") -> None:
        self.path = path
        self.violations: list[str] = []
        self._async_names: list[str] = []

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        if self._async_names:
            return
        self._async_names.append(node.name)
        for statement in node.body:
            self.visit(statement)
        self._async_names.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.generic_visit(node)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        return

    def visit_Call(self, node: ast.Call) -> None:
        if _is_allowed_offload(node.func):
            return
        if _is_blocking_db_call(node.func):
            function_name = self._async_names[-1] if self._async_names else "<module>"
            description = ast.unparse(node.func)
            self.violations.append(
                f"{self.path}:{node.lineno}: blocking DB call {description}() "
                f"inside async def {function_name}"
            )
        self.generic_visit(node)


def find_async_db_violations(source: str, path: str = "<snippet>") -> list[str]:
    tree = ast.parse(source, filename=path)
    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.AsyncFunctionDef):
            continue
        visitor = AsyncBodyVisitor(path)
        visitor.visit(node)
        violations.extend(visitor.violations)
    return violations


def find_async_db_violations_in_root(root: Path) -> list[str]:
    violations: list[str] = []
    for scan_root in (root / "packages" / "tovara_core", root / "services"):
        for path in _iter_python_files(scan_root):
            try:
                source = path.read_text(encoding="utf-8")
                ast.parse(source, filename=str(path))
            except (OSError, UnicodeDecodeError, SyntaxError) as error:
                violations.append(f"{path}: unable to parse Python source: {error}")
                continue
            violations.extend(find_async_db_violations(source, str(path)))
    return violations


def _call_target_name(func: ast.expr) -> str | None:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _enqueued_kind(node: ast.Call) -> str | None:
    for keyword in node.keywords:
        if keyword.arg == "kind":
            if isinstance(keyword.value, ast.Constant) and isinstance(keyword.value.value, str):
                return keyword.value.value
            return None
    if node.args:
        first = node.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            return first.value
    return None


def _assignment_pair(node: ast.AST) -> tuple[str, ast.expr] | None:
    if (
        isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
    ):
        return node.targets[0].id, node.value
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        if node.value is None:
            return None
        return node.target.id, node.value
    return None


def _literal_slice_values(value: ast.expr) -> list[str]:
    if not (
        isinstance(value, ast.Subscript)
        and isinstance(value.value, ast.Name)
        and value.value.id == "Literal"
    ):
        return []
    slice_node = value.slice
    if isinstance(slice_node, (ast.Tuple, ast.List)):
        return [
            element.value
            for element in slice_node.elts
            if isinstance(element, ast.Constant) and isinstance(element.value, str)
        ]
    if isinstance(slice_node, ast.Constant) and isinstance(slice_node.value, str):
        return [slice_node.value]
    return []


def _outbox_kind_literals(models_path: Path) -> set[str]:
    if not models_path.is_file():
        return set()
    tree = ast.parse(models_path.read_text(encoding="utf-8"), filename=str(models_path))
    kinds: set[str] = set()
    for node in ast.walk(tree):
        pair = _assignment_pair(node)
        if pair is not None and pair[0] == "OutboxJobKind":
            kinds.update(_literal_slice_values(pair[1]))
    return kinds


def _kind_expr_name(expr: ast.expr) -> str:
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute):
        return expr.attr
    return ""


def _compare_kinds(node: ast.Compare) -> set[str]:
    if not _kind_expr_name(node.left).lower().endswith("kind"):
        return set()
    found: set[str] = set()
    for operator, comparator in zip(node.ops, node.comparators, strict=False):
        if isinstance(operator, (ast.Eq, ast.Is)):
            if isinstance(comparator, ast.Constant) and isinstance(comparator.value, str):
                found.add(comparator.value)
        elif isinstance(operator, (ast.In, ast.NotIn)) and isinstance(
            comparator, (ast.Tuple, ast.List, ast.Set)
        ):
            for element in comparator.elts:
                if isinstance(element, ast.Constant) and isinstance(element.value, str):
                    found.add(element.value)
    return found


def _match_kinds(node: ast.Match) -> set[str]:
    if not _kind_expr_name(node.subject).lower().endswith("kind"):
        return set()
    found: set[str] = set()
    for case in node.cases:
        pattern = case.pattern
        if (
            isinstance(pattern, ast.MatchValue)
            and isinstance(pattern.value, ast.Constant)
            and isinstance(pattern.value.value, str)
        ):
            found.add(pattern.value.value)
    return found


def _claimed_kinds_from_runner(tree: ast.AST) -> set[str]:
    claimed: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            claimed.update(_compare_kinds(node))
        elif isinstance(node, ast.Match):
            claimed.update(_match_kinds(node))
        elif isinstance(node, ast.Dict):
            for key in node.keys:
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    claimed.add(key.value)
    return claimed


def _enqueued_kinds_from_source(source: str, path: str) -> set[str]:
    tree = ast.parse(source, filename=path)
    kinds: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _call_target_name(node.func) == "enqueue_outbox_job":
            kind = _enqueued_kind(node)
            if kind is not None:
                kinds.add(kind)
    return kinds


def find_outbox_parity_violations(packages_root: Path, services_root: Path) -> list[str]:
    runner_path = packages_root / "tovara_core" / "events" / "outbox_runner.py"
    if not runner_path.is_file():
        return []
    runner_tree = ast.parse(runner_path.read_text(encoding="utf-8"), filename=str(runner_path))
    claimed = _claimed_kinds_from_runner(runner_tree)
    required = _outbox_kind_literals(packages_root / "tovara_core" / "storage" / "models.py")
    violations: list[str] = []
    for scan_root in (packages_root, services_root):
        for path in _iter_python_files(scan_root):
            try:
                source = path.read_text(encoding="utf-8")
                required.update(_enqueued_kinds_from_source(source, str(path)))
            except (OSError, UnicodeDecodeError, SyntaxError) as error:
                violations.append(f"{path}: unable to parse Python source: {error}")
    for kind in sorted(required):
        if kind not in claimed:
            violations.append(f"enqueued outbox kind {kind!r} is not claimed in {runner_path}")
    return violations


def find_security_header_violations(source: str) -> list[str]:
    return [
        f"missing required security header token: {token!r}"
        for token in _REQUIRED_SECURITY_TOKENS
        if token not in source
    ]


def test_backend_line_limit(tmp_path: Path) -> None:
    services_root = tmp_path / "services"
    services_root.mkdir(parents=True)
    (services_root / "too_long.py").write_text(
        "".join(f"x_{index} = {index}\n" for index in range(251)),
        encoding="utf-8",
    )
    (services_root / "just_right.py").write_text(
        "".join(f"y_{index} = {index}\n" for index in range(250)),
        encoding="utf-8",
    )

    violations = find_backend_line_violations(tmp_path)

    assert len(violations) == 1
    assert "too_long.py" in violations[0]
    assert "251" in violations[0]


def test_frontend_line_limit(tmp_path: Path) -> None:
    src_root = tmp_path / "apps" / "video" / "src"
    src_root.mkdir(parents=True)
    (src_root / "TooLong.tsx").write_text(
        "".join(f"const line{index} = {index};\n" for index in range(201)),
        encoding="utf-8",
    )
    (src_root / "JustRight.tsx").write_text(
        "".join(f"const value{index} = {index};\n" for index in range(200)),
        encoding="utf-8",
    )
    (src_root / "TooLong.test.tsx").write_text(
        "".join(f"const testLine{index} = {index};\n" for index in range(205)),
        encoding="utf-8",
    )

    violations = find_frontend_line_violations(tmp_path)

    assert len(violations) == 1
    assert "TooLong.tsx" in violations[0]


def test_service_sql_isolation(tmp_path: Path) -> None:
    services_root = tmp_path / "services" / "mcp_api"
    services_root.mkdir(parents=True)
    (services_root / "bad_sql.py").write_text(
        "def query(conn):\n"
        '    conn.execute("SELECT * FROM x")\n'
        '    conn.execute("DELETE FROM x")\n'
        '    conn.execute("INSERT INTO x VALUES (1)")\n'
        '    conn.execute("UPDATE x SET a = 1")\n',
        encoding="utf-8",
    )
    (services_root / "clean_code.py").write_text(
        '"""Allow SELECT values from the UI."""\n'
        "def transform(value: int) -> int:\n"
        '    label = "Please choose your size from the chart"\n'
        "    return value * 2\n",
        encoding="utf-8",
    )

    violations = find_service_sql_violations(tmp_path)

    assert len(violations) == 4
    joined = "\n".join(violations)
    assert "SELECT" in joined
    assert "DELETE FROM" in joined
    assert "INSERT INTO" in joined
    assert "UPDATE" in joined
    assert all("bad_sql.py" in item for item in violations)


def test_sql_statement_patterns_catch_variants(tmp_path: Path) -> None:
    services_root = tmp_path / "services" / "mcp_api"
    services_root.mkdir(parents=True)
    (services_root / "variants.py").write_text(
        "def statements(conn):\n"
        '    conn.execute("INSERT OR IGNORE INTO t VALUES (1)")\n'
        '    conn.execute("REPLACE INTO t VALUES (1)")\n'
        '    conn.execute("PRAGMA journal_mode=WAL")\n'
        '    conn.execute("CREATE TABLE t (id INTEGER)")\n'
        '    conn.execute("CREATE UNIQUE INDEX idx_t ON t (id)")\n',
        encoding="utf-8",
    )
    (services_root / "docstring_only.py").write_text(
        '"""Run SELECT * FROM x and CREATE TABLE y."""\n'
        "def render() -> str:\n"
        '    return "Choose your size from the chart"\n',
        encoding="utf-8",
    )

    violations = find_service_sql_violations(tmp_path)

    joined = "\n".join(violations)
    assert "variants.py" in joined
    assert "docstring_only.py" not in joined
    assert "INSERT OR IGNORE INTO" in joined
    assert "REPLACE INTO" in joined
    assert "PRAGMA" in joined
    assert "CREATE TABLE" in joined
    assert "CREATE UNIQUE INDEX" in joined


def test_async_db_blocking_is_detected_and_offloads_allowed() -> None:
    bad_source = (
        "async def route(conn):\n"
        '    conn.execute("SELECT 1")\n'
        "async def boot():\n"
        "    open_sqlite(path)\n"
        "async def repo_call():\n"
        "    await repo.get_store_config()\n"
        "async def nested(conn):\n"
        "    def inner():\n"
        '        conn.execute("SELECT 1")\n'
        "    callback = lambda: conn.execute('SELECT 1')\n"
        "async def deep_repo(service):\n"
        "    service.state.events_repo.enqueue_outbox_job('manual')\n"
        "async def construct(conn):\n"
        "    StoreConfigRepository(conn)\n"
        "async def tx(conn):\n"
        "    with immediate_transaction(conn):\n"
        "        conn.rollback()\n"
        "async def connect_call():\n"
        "    connect(path)\n"
    )
    good_source = (
        "async def route(conn):\n"
        '    await asyncio.to_thread(conn.execute, "SELECT 1")\n'
        "async def wrapped(conn):\n"
        '    await run_in_threadpool(lambda: conn.execute("SELECT 1"))\n'
        "async def offloaded(repo):\n"
        "    await asyncio.to_thread(repo.get_store_config)\n"
        "def sync_worker(conn):\n"
        '    conn.execute("SELECT 1")\n'
    )

    bad = find_async_db_violations(bad_source)
    good = find_async_db_violations(good_source)

    bad_joined = "\n".join(bad)
    for expected in (
        "route",
        "boot",
        "repo_call",
        "nested",
        "deep_repo",
        "construct",
        "tx",
        "connect_call",
    ):
        assert expected in bad_joined
    assert good == []


def test_async_db_in_root_reports_blocking_call(tmp_path: Path) -> None:
    services_root = tmp_path / "services" / "mcp_api"
    services_root.mkdir(parents=True)
    (services_root / "routes.py").write_text(
        'async def route(conn):\n    conn.execute("SELECT 1")\n',
        encoding="utf-8",
    )
    core_root = tmp_path / "packages" / "tovara_core"
    core_root.mkdir(parents=True)
    (core_root / "leak.py").write_text(
        "async def core_route(conn):\n    open_sqlite(conn)\n",
        encoding="utf-8",
    )

    violations = find_async_db_violations_in_root(tmp_path)

    joined = "\n".join(violations)
    assert "routes.py:2" in joined
    assert "leak.py:2" in joined


def test_outbox_parity_checks_enqueued_kinds(tmp_path: Path) -> None:
    packages_root = tmp_path / "packages"
    services_root = tmp_path / "services"
    services_root.mkdir(parents=True)

    assert find_outbox_parity_violations(packages_root, services_root) == []

    events_dir = packages_root / "tovara_core" / "events"
    events_dir.mkdir(parents=True)
    runner_path = events_dir / "outbox_runner.py"
    runner_path.write_text(
        'def claim(kind: str) -> bool:\n    return kind == "deadman_check"\n',
        encoding="utf-8",
    )
    caller = services_root / "jobs.py"
    caller.write_text(
        'def schedule() -> None:\n    enqueue_outbox_job("deadman_check")\n',
        encoding="utf-8",
    )

    assert find_outbox_parity_violations(packages_root, services_root) == []

    caller.write_text(
        "def schedule() -> None:\n"
        '    enqueue_outbox_job("deadman_check")\n'
        '    enqueue_outbox_job(kind="debounce_flush")\n',
        encoding="utf-8",
    )

    violations = find_outbox_parity_violations(packages_root, services_root)

    assert len(violations) == 1
    assert "debounce_flush" in violations[0]

    runner_path.write_text(
        'def claim(kind: str) -> bool:\n    return kind in {"deadman_check", "debounce_flush"}\n',
        encoding="utf-8",
    )

    assert find_outbox_parity_violations(packages_root, services_root) == []


def test_outbox_parity_ignores_docstrings_and_reads_models_literals(tmp_path: Path) -> None:
    packages_root = tmp_path / "packages"
    services_root = tmp_path / "services"
    services_root.mkdir(parents=True)
    storage_dir = packages_root / "tovara_core" / "storage"
    storage_dir.mkdir(parents=True)
    (storage_dir / "models.py").write_text(
        'from typing import Literal\nOutboxJobKind = Literal["deadman_check", "debounce_flush"]\n',
        encoding="utf-8",
    )
    events_dir = packages_root / "tovara_core" / "events"
    events_dir.mkdir(parents=True)
    runner_path = events_dir / "outbox_runner.py"
    runner_path.write_text(
        '"""Handles deadman_check and debounce_flush later."""\n'
        "def dispatch(kind: str) -> None:\n"
        "    pass\n",
        encoding="utf-8",
    )

    violations = find_outbox_parity_violations(packages_root, services_root)

    assert len(violations) == 2
    joined = "\n".join(violations)
    assert "deadman_check" in joined
    assert "debounce_flush" in joined

    runner_path.write_text(
        '"""Dispatch table documentation."""\n'
        'DISPATCH = {"deadman_check": 1, "debounce_flush": 2}\n',
        encoding="utf-8",
    )

    assert find_outbox_parity_violations(packages_root, services_root) == []


def test_security_headers_required() -> None:
    complete = (
        "headers = {"
        '"Referrer-Policy": "no-referrer", '
        '"X-Content-Type-Options": "nosniff", '
        '"Content-Security-Policy": "frame-ancestors \'none\'"}'
    )

    assert find_security_header_violations(complete) == []

    missing = find_security_header_violations("headers = {}")
    assert len(missing) == len(_REQUIRED_SECURITY_TOKENS)
    joined = "\n".join(missing)
    for token in _REQUIRED_SECURITY_TOKENS:
        assert token in joined


def test_video_package_pin_enforcement(tmp_path: Path) -> None:
    video_root = tmp_path / "apps" / "video"
    video_root.mkdir(parents=True)
    (video_root / "package.json").write_text(
        json.dumps(
            {
                "dependencies": {
                    "remotion": "^4.0.552",
                    "@remotion/sfx": "4.0.552",
                    "@remotion/media": "4.0.500",
                },
                "devDependencies": {"typescript": "7.0.0"},
            }
        ),
        encoding="utf-8",
    )
    violations = find_video_package_pin_violations(tmp_path)
    assert len(violations) == 5
    joined = "\n".join(violations)
    assert "@remotion/sfx is forbidden" in joined
    assert "@remotion/media==4.0.552" in joined

    (video_root / "package.json").write_text(
        json.dumps(
            {
                "dependencies": {"remotion": "4.0.552", "@remotion/media": "4.0.552"},
                "devDependencies": {"typescript": "5.9.3"},
            }
        ),
        encoding="utf-8",
    )
    assert find_video_package_pin_violations(tmp_path) == []


def test_repository_architecture_rules_pass() -> None:
    assert find_backend_line_violations(REPO_ROOT) == []
    assert find_service_sql_violations(REPO_ROOT) == []
    assert find_async_db_violations_in_root(REPO_ROOT) == []
    assert find_outbox_parity_violations(REPO_ROOT / "packages", REPO_ROOT / "services") == []
    assert find_video_package_pin_violations(REPO_ROOT) == []
    src_root = REPO_ROOT / "apps" / "video" / "src"
    if not src_root.is_dir():
        pytest.skip("apps/video/src is not present in this slice")
    assert find_frontend_line_violations(REPO_ROOT) == []


def test_repository_connect_routes_security_headers() -> None:
    connect_routes = REPO_ROOT / "services" / "mcp_api" / "connect_routes.py"
    if not connect_routes.is_file():
        pytest.skip("connect_routes.py lands in Slice 4")
    source = connect_routes.read_text(encoding="utf-8")
    assert find_security_header_violations(source) == []
