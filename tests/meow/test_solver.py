from __future__ import annotations

from itertools import combinations

from meow.definition import load_preset
from meow.model import Puzzle
from meow.solve_types import Technique
from meow.solver import solve
from meow.state import LogicSnapshot
from puzzle_common.engine import LogicStatus, Outcome


def _puzzle(*rows: str) -> Puzzle:
    return Puzzle.from_region_grid(tuple(tuple(row) for row in rows))


PROBING_UNIQUE = load_preset("전문가")

MULTIPLE = _puzzle(
    "AAACB",
    "AACCB",
    "DDCBB",
    "EECCB",
    "EECCB",
)

BACKTRACK_SEARCH_MULTIPLE = _puzzle(
    "ABCDE",
    "ABCDE",
    "ABCDE",
    "ABCDE",
    "ABCDE",
)

BACKTRACK_SEARCH_UNSOLVABLE = _puzzle(
    "ABCDDDDD",
    "AACDDEDE",
    "AACFEEDE",
    "AACFFEEE",
    "GACCFFEH",
    "GAACGGEH",
    "GGGGGGEC",
    "GGGGGHHH",
)


def _is_valid_solution(
    puzzle: Puzzle,
    solution: LogicSnapshot | None,
) -> bool:
    if solution is None:
        return False
    cells = solution.cats
    return (
        len(cells) == puzzle.size
        and {row for row, _ in cells} == set(range(puzzle.size))
        and {column for _, column in cells} == set(range(puzzle.size))
        and {puzzle.region_of(cell) for cell in cells} == set(range(puzzle.size))
        and all(
            not puzzle.conflict(first, second)
            for first, second in combinations(cells, 2)
        )
    )


def test_probing_solves_after_deterministic_logic_stalls() -> None:
    result = solve(PROBING_UNIQUE)

    assert result.run.initial_logic_result.status is LogicStatus.STALLED
    assert result.outcome is Outcome.UNIQUE
    assert result.run.probing_rounds
    assert not result.run.used_backtrack_search
    assert _is_valid_solution(PROBING_UNIQUE, result.solution)


def test_no_ranked_probe_candidate_switches_to_backtrack_search() -> None:
    result = solve(BACKTRACK_SEARCH_MULTIPLE)

    assert result.run.initial_logic_result.status is LogicStatus.STALLED
    assert result.outcome is Outcome.MULTIPLE
    assert result.run.used_backtrack_search
    assert result.run.probing_rounds[-1].candidates == ()
    assert result.run.probing_rounds[-1].probes == ()
    assert result.run.probing_rounds[-1].elimination is None
    assert _is_valid_solution(BACKTRACK_SEARCH_MULTIPLE, result.solution)


def test_stalled_ranked_probes_switch_to_backtrack_search(
    stalled_probe_puzzle: Puzzle,
) -> None:
    result = solve(stalled_probe_puzzle)

    assert result.outcome is Outcome.MULTIPLE
    assert result.run.used_backtrack_search
    assert _is_valid_solution(stalled_probe_puzzle, result.solution)


def test_multiple_puzzle_returns_one_valid_solution() -> None:
    result = solve(MULTIPLE)

    assert result.outcome is Outcome.MULTIPLE
    assert _is_valid_solution(MULTIPLE, result.solution)
    assert result.run.probing_rounds
    assert not result.run.used_backtrack_search
    round_ = result.run.probing_rounds[-1]
    assert round_.elimination is None
    assert round_.probes[-1].logic_result.status is LogicStatus.SOLVED
    assert result.solution == round_.probes[-1].logic_result.final_state


def test_unsolvable_puzzle_returns_no_solution() -> None:
    result = solve(BACKTRACK_SEARCH_UNSOLVABLE)

    assert result.outcome is Outcome.UNSOLVABLE
    assert result.solution is None
    assert not result.run.used_backtrack_search
    elimination = result.run.probing_rounds[-1].elimination
    assert elimination is not None
    assert elimination.status is LogicStatus.CONTRADICTION


def test_probing_is_not_nested_and_a_contradiction_becomes_x() -> None:
    result = solve(PROBING_UNIQUE)

    assert all(
        step.deduction.technique is not Technique.PROBE_ELIMINATION
        for round_ in result.run.probing_rounds
        for probe in round_.probes
        for step in probe.logic_result.steps
    )

    eliminated_rounds = [
        round_ for round_ in result.run.probing_rounds if round_.elimination is not None
    ]
    assert eliminated_rounds
    for round_ in eliminated_rounds:
        contradiction = next(
            probe
            for probe in round_.probes
            if probe.logic_result.status is LogicStatus.CONTRADICTION
        )
        elimination = round_.elimination
        assert elimination is not None
        probing_step = next(
            step
            for step in elimination.steps
            if step.deduction.technique is Technique.PROBE_ELIMINATION
        )
        assert probing_step.deduction.exclusions == (contradiction.assumption,)
        assert probing_step.after.is_excluded(contradiction.assumption)
