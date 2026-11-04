"""B4: the architecture import check passes on the real tree and catches planted violations."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_imports.py"


@pytest.fixture(scope="module")
def ci() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_imports", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["check_imports"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_real_tree_has_no_violations(ci: ModuleType) -> None:
    violations, _ = ci.check(ci.collect_edges())
    assert violations == []


def _tree(tmp_path: Path, files: dict[str, str]) -> Path:
    src = tmp_path / "src"
    for rel, body in files.items():
        p = src / "qurylys" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)
    for d in {p.parent for p in (src / "qurylys").rglob("*.py")}:
        (d / "__init__.py").touch()
    return src


def _violations(ci: ModuleType, src: Path) -> list[str]:
    # Exceptions refer to the real tree; ignore their staleness here.
    violations, _ = ci.check(ci.collect_edges(src))
    return [v for v in violations if not v.startswith("stale")]


def test_domain_importing_api_is_flagged(ci: ModuleType, tmp_path: Path) -> None:
    src = _tree(
        tmp_path,
        {"documents/svc.py": "from qurylys.api.errors import ApiProblem\n", "api/errors.py": ""},
    )
    assert any("may not depend on 'api'" in v for v in _violations(ci, src))


def test_lazy_import_inside_function_is_still_flagged(ci: ModuleType, tmp_path: Path) -> None:
    src = _tree(
        tmp_path,
        {
            "retrieval/x.py": "def f():\n    from qurylys.agents import tools\n",
            "agents/tools.py": "",
        },
    )
    assert any("'retrieval' may not depend on 'agents'" in v for v in _violations(ci, src))


def test_pure_rules_must_not_touch_db(ci: ModuleType, tmp_path: Path) -> None:
    src = _tree(
        tmp_path,
        {"extraction/rules/r.py": "from qurylys.db.models import Document\n", "db/models.py": ""},
    )
    vs = _violations(ci, src)
    assert any("pure module" in v for v in vs)


def test_vendor_sdk_outside_adapter_is_flagged(ci: ModuleType, tmp_path: Path) -> None:
    src = _tree(tmp_path, {"documents/x.py": "import qdrant_client\n"})
    assert any("third-party 'qdrant_client'" in v for v in _violations(ci, src))


def test_new_cycle_is_flagged(
    ci: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(ci.ALLOWED, "document_processing", {"core", "retrieval"})
    src = _tree(
        tmp_path,
        {
            "retrieval/a.py": "import qurylys.document_processing.p\n",
            "document_processing/p.py": "import qurylys.retrieval.a\n",
        },
    )
    assert any("new package import cycle" in v for v in _violations(ci, src))
