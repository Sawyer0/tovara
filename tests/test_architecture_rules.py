"""Architecture rules: line caps, SQL isolation, async DB boundary, outbox parity."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_MAX_LINES = 250
FRONTEND_MAX_LINES = 200
_SERVICE_SQL_RATCHET: frozenset[str] = frozenset()
_SQL_KEYWORD_PATTERN = re.compile(
    r"\b(SELECT|INSERT\s+INTO|UPDATE|DELETE\s+FROM)\b",
    re.IGNORECASE,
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
    }
)
_BLOCKING_DB_FUNCTIONS = frozenset({"open_sqlite", "initialize_schema"})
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
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                continue
            for match in _SQL_KEYWORD_PATTERN.finditer(node.value):
                keyword = " ".join(match.group(1).upper().split())
                violations.append(
                    f"{path}:{node.lineno}: raw SQL keyword {keyword!r} forbidden in services/"
                )
    return violations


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
        return func.id in _BLOCKING_DB_FUNCTIONS
    if not isinstance(func, ast.Attribute):
        return False
    if func.attr in _BLOCKING_DB_ATTRS:
        return True
    if isinstance(func.value, ast.Name):
        receiver = func.value.id
        return receiver == "repo" or receiver.endswith("_repo") or receiver == "repository"
    return False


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
        return

    def visit_Lambda(self, node: ast.Lambda) -> None:
        return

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
    for path in _iter_python_files(root / "services"):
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


def find_outbox_parity_violations(packages_root: Path, services_root: Path) -> list[str]:
    runner_path = packages_root / "tovara_core" / "events" / "outbox_runner.py"
    if not runner_path.is_file():
        return []
    runner_tree = ast.parse(runner_path.read_text(encoding="utf-8"), filename=str(runner_path))
    runner_literals = {
        node.value
        for node in ast.walk(runner_tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    violations: list[str] = []
    for scan_root in (packages_root, services_root):
        for path in _iter_python_files(scan_root):
            try:
                source = path.read_text(encoding="utf-8")
                tree = ast.parse(source, filename=str(path))
            except (OSError, UnicodeDecodeError, SyntaxError) as error:
                violations.append(f"{path}: unable to parse Python source: {error}")
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                if _call_target_name(node.func) != "enqueue_outbox_job":
                    continue
                kind = _enqueued_kind(node)
                if kind is None:
                    continue
                if kind not in runner_literals:
                    violations.append(
                        f"{path}:{node.lineno}: enqueued outbox kind {kind!r} "
                        f"is not claimed in {runner_path}"
                    )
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
        "def transform(value: int) -> int:\n    return value * 2\n",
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


def test_async_db_blocking_is_detected_and_offloads_allowed() -> None:
    bad_source = (
        "async def route():\n"
        '    conn.execute("SELECT 1")\n'
        "async def boot():\n"
        "    open_sqlite(path)\n"
        "async def repo_call():\n"
        "    await repo.get_store_config()\n"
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

    assert len(bad) == 3
    bad_joined = "\n".join(bad)
    assert "route" in bad_joined
    assert "boot" in bad_joined
    assert "repo_call" in bad_joined
    assert good == []


def test_async_db_in_root_reports_blocking_call(tmp_path: Path) -> None:
    services_root = tmp_path / "services" / "mcp_api"
    services_root.mkdir(parents=True)
    (services_root / "routes.py").write_text(
        'async def route(conn):\n    conn.execute("SELECT 1")\n',
        encoding="utf-8",
    )

    violations = find_async_db_violations_in_root(tmp_path)

    assert len(violations) == 1
    assert "routes.py:2" in violations[0]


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


def test_repository_architecture_rules_pass() -> None:
    assert find_backend_line_violations(REPO_ROOT) == []
    assert find_service_sql_violations(REPO_ROOT) == []
    assert find_async_db_violations_in_root(REPO_ROOT) == []
    assert find_outbox_parity_violations(REPO_ROOT / "packages", REPO_ROOT / "services") == []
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
