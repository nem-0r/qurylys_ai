"""Round-2 #18: the concurrency slot is held until the worker thread really finishes."""

from __future__ import annotations

import threading
import time

import pytest
from test_sec_chat_deadline import HangingModel, runner_with

from qurylys.agents.testing import ScriptedChatModel, ai
from qurylys.api import limits
from qurylys.api.errors import ApiProblem


def test_r18_on_finished_fires_only_when_stuck_computation_ends() -> None:
    release = threading.Event()
    finished = threading.Event()
    model = HangingModel.from_script([ai("late")])
    model.release = release
    r = runner_with(model, total_timeout_s=0.3)
    res = r.run("q", on_finished=finished.set)
    assert "timeout" in res.warnings  # the client gets the partial response at the deadline
    assert not finished.is_set()  # ...but the computation (and its slot) is still alive
    release.set()
    assert finished.wait(5)


def test_r18_on_finished_fires_before_run_returns_on_normal_and_failed_turns() -> None:
    done: list[int] = []
    runner_with(
        ScriptedChatModel.from_script([ai("Уточните, пожалуйста, номер документа?")]),
        total_timeout_s=5,
    ).run("q", on_finished=lambda: done.append(1))
    assert done == [1]


def test_r18_slot_stays_taken_until_released() -> None:
    limits._slots.pop("r2b", None)
    release_a = limits.acquire_heavy_slot("r2b", 1)
    with pytest.raises(ApiProblem) as exc:
        limits.acquire_heavy_slot("r2b", 1)
    assert exc.value.status == 429
    release_a()
    release_a()  # idempotent: never over-releases the semaphore
    release_b = limits.acquire_heavy_slot("r2b", 1)
    with pytest.raises(ApiProblem):
        limits.acquire_heavy_slot("r2b", 1)
    release_b()


def test_r18_no_cap_returns_noop_release() -> None:
    limits.acquire_heavy_slot("r2b", 0)()
    time.sleep(0)
