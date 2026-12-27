import pytest

from meow.definition import load_preset
from meow.solver import solve_logically
from meow.state import InvalidStateTransitionError, LogicState
from puzzle_common.engine import LogicStatus


def test_snapshots_remain_independent_after_branching() -> None:
    state = LogicState(load_preset("보통"))
    state.exclude((0, 1))
    initial = state.snapshot()
    branch = state.clone()
    assert not branch.exclude((0, 1))
    with pytest.raises(InvalidStateTransitionError):
        branch.place_cat((0, 1))

    branch.place_cat((0, 0))
    state.exclude((0, 0))

    assert initial.is_possible((0, 0))
    assert branch.snapshot().cats == {(0, 0)}
    assert branch.snapshot().is_excluded((0, 1))
    assert state.snapshot().is_excluded((0, 0))
    assert not state.snapshot().cats


def test_logical_solve_preserves_input_board() -> None:
    puzzle = load_preset("보통")
    state = LogicState(puzzle)
    state.place_cat((0, 0))
    before = state.snapshot()

    result = solve_logically(puzzle, state)

    assert state.snapshot() == before
    assert result.initial_state == before
    assert result.status is LogicStatus.SOLVED
    assert len(result.final_state.cats) == 7
    assert result.steps
