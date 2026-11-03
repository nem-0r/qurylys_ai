import os
from pathlib import Path

from qurylys.core.config import BACKEND_DIR, Settings


def test_relative_storage_root_does_not_depend_on_cwd(tmp_path: Path) -> None:
    old = Path.cwd()
    try:
        os.chdir(tmp_path)
        s = Settings(storage_root=Path("../var/storage"))
    finally:
        os.chdir(old)
    assert s.storage_root == (BACKEND_DIR / "../var/storage").resolve()
    assert (BACKEND_DIR / "pyproject.toml").exists()


def test_absolute_storage_root_kept(tmp_path: Path) -> None:
    assert Settings(storage_root=tmp_path).storage_root == tmp_path
