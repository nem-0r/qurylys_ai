"""Findings #21 (storage permissions), #8 (decimal bombs), #20 later in integration."""

import os
import stat
import time
from pathlib import Path

import pytest

from qurylys.api.errors import ApiProblem
from qurylys.documents.review import normalize_correction
from qurylys.storage import LocalStorage


def _mode(p: Path) -> int:
    return stat.S_IMODE(p.stat().st_mode)


def test_original_is_owner_read_only_and_dirs_private(tmp_path: Path) -> None:
    root = tmp_path / "store"
    st = LocalStorage(root)
    staged = st.stage([b"%PDF-1.4 hello"], max_bytes=100)
    st.promote(staged, "originals", "proj/doc/original.pdf")
    f = st.local_path("originals", "proj/doc/original.pdf")
    assert _mode(f) == 0o400
    for d in (root, root / "tmp", root / "originals", root / "originals/proj", f.parent):
        assert _mode(d) == 0o700, d


def test_derived_files_not_world_readable(tmp_path: Path) -> None:
    st = LocalStorage(tmp_path / "s")
    staged = st.stage([b"x"], max_bytes=10)
    st.promote(staged, "derived", "a/b.bin")
    assert _mode(st.local_path("derived", "a/b.bin")) & 0o077 == 0


def test_existing_loose_root_is_tightened(tmp_path: Path) -> None:
    root = tmp_path / "loose"
    root.mkdir(mode=0o755)
    os.chmod(root, 0o755)
    LocalStorage(root)
    assert _mode(root) == 0o700


@pytest.mark.parametrize("value", ["1e1000000000", "1E+999999999", "-1e999999", "1e-999999999"])
def test_decimal_exponent_bomb_rejected_fast(value: str) -> None:
    t = time.monotonic()
    with pytest.raises(ApiProblem) as ei:
        normalize_correction("decimal", value)
    assert ei.value.status == 422
    assert time.monotonic() - t < 0.5


def test_decimal_huge_length_rejected() -> None:
    with pytest.raises(ApiProblem):
        normalize_correction("decimal", "1" * 5000)


def test_decimal_normal_values_still_work() -> None:
    assert normalize_correction("decimal", "1 234,50") == "1234.50"
    assert normalize_correction("decimal", "1e3") == "1000"
