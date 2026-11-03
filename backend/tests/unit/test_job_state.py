import itertools

import pytest

from qurylys.db.models import JOB_STATUSES
from qurylys.jobs import state


def test_table_covers_every_status_exactly() -> None:
    assert set(state.LEGAL_TRANSITIONS) == set(JOB_STATUSES)


def test_terminal_states_have_no_outgoing_transitions() -> None:
    for status in state.TERMINAL:
        assert state.LEGAL_TRANSITIONS[status] == frozenset()


@pytest.mark.parametrize(
    ("src", "dst"),
    [
        ("PENDING", "QUEUED"),
        ("QUEUED", "PROCESSING"),
        ("PROCESSING", "COMPLETED"),
        ("PROCESSING", "PARTIALLY_COMPLETED"),
        ("PROCESSING", "RETRYING"),
        ("RETRYING", "QUEUED"),
        ("PROCESSING", "FAILED"),
        ("PENDING", "CANCELLED"),
        ("QUEUED", "CANCELLED"),
        ("RETRYING", "CANCELLED"),
        ("RETRYING", "PROCESSING"),
        ("PROCESSING", "CANCELLED"),
        ("RETRYING", "FAILED"),
    ],
)
def test_documented_transitions_are_legal(src: str, dst: str) -> None:
    state.check_transition(src, dst)


@pytest.mark.parametrize(
    ("src", "dst"),
    [
        ("COMPLETED", "PROCESSING"),
        ("FAILED", "QUEUED"),
        ("CANCELLED", "QUEUED"),
        ("PENDING", "PROCESSING"),
        ("QUEUED", "COMPLETED"),
        ("PROCESSING", "QUEUED"),
        ("RETRYING", "COMPLETED"),
        ("PENDING", "PENDING"),
    ],
)
def test_illegal_transitions_raise(src: str, dst: str) -> None:
    with pytest.raises(state.IllegalTransition):
        state.check_transition(src, dst)


def test_nothing_transitions_into_pending() -> None:
    for src, dst in itertools.product(state.LEGAL_TRANSITIONS, ["PENDING"]):
        with pytest.raises(state.IllegalTransition):
            state.check_transition(src, dst)
