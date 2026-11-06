"""Frozen invocation semantics include helper code, not just its caller."""

import shutil

import pytest

from qurylys.evaluation import codehash


@pytest.mark.parametrize("module", ["invocation.py", "runner.py", "limits.py", "claim_lock.py"])
def test_invocation_helper_change_changes_frozen_code_hash(tmp_path, monkeypatch, module):
    original = codehash.SRC_ROOT
    before = codehash.evaluation_code_files()
    for relative in before:
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(original / relative, target)
    monkeypatch.setattr(codehash, "SRC_ROOT", tmp_path)
    assert codehash.evaluation_code_files() == before
    relative = f"qurylys/research/{module}"
    target = tmp_path / relative
    target.write_bytes(target.read_bytes() + b"\n# synthetic policy change\n")
    after = codehash.evaluation_code_files()
    assert codehash.combined_sha256(after) != codehash.combined_sha256(before)
    assert {path for path in before if before[path] != after[path]} == {relative}
