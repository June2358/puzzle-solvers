"""결정적 추론, 한 단계 가정, 분기 탐색을 순서대로 실행하는 풀이 코어.

Exact verifier는 해의 개수만 독립적으로 판정한다. 실제 풀이는 exact가
찾은 좌표를 읽지 않고, 마지막에 해의 존재 여부만 교차 검증한다.
"""

from __future__ import annotations

from puzzle_common.engine import Engine, LogicRun, LogicStatus, Outcome, SolveResult

from .engine_adapter import MeowDomain
from .exact_solver import verify_exact
from .model import Cell, Puzzle
from .state import LogicState


def _valid_solution(puzzle: Puzzle, cats: frozenset[Cell]) -> bool:
    return (
        len(cats) == puzzle.size
        and all(len(cats.intersection(unit)) == 1 for unit in puzzle.units)
        and all(cats.isdisjoint(puzzle.conflicts[cell]) for cell in cats)
    )


def solve(puzzle: Puzzle) -> SolveResult:
    """퍼즐 하나를 풀고 해의 개수를 검증한다."""

    if not isinstance(puzzle, Puzzle):
        raise TypeError("solve는 Puzzle을 필요로 합니다.")
    exact_result = verify_exact(puzzle)
    run = Engine(MeowDomain()).solve(LogicState(puzzle), solution_limit=1)
    outcome = Outcome[exact_result.status.name]
    result = SolveResult(outcome, run)

    # 풀이가 exact 해 좌표를 읽지 않은 채 해의 존재 여부를 교차 검증한다.
    if (outcome is not Outcome.UNSOLVABLE) != (result.solution is not None):
        raise RuntimeError("Exact 판정과 솔버의 해 존재 여부가 다릅니다.")
    if result.solution is not None and not _valid_solution(
        puzzle, result.solution.cats
    ):
        raise RuntimeError("솔버가 유효하지 않은 해를 반환했습니다.")
    if (
        result.run.initial_logic_result.status is LogicStatus.SOLVED
        and outcome is not Outcome.UNIQUE
    ):
        raise RuntimeError("결정적 추론 완성과 exact 유일해 판정이 일치하지 않습니다.")
    return result


def solve_logically(
    puzzle: Puzzle,
    initial_state: LogicState | None = None,
) -> LogicRun:
    """호출자의 상태를 복제해 결정적 추론을 고정점까지 적용한다."""

    if initial_state is None:
        state = LogicState(puzzle)
    else:
        if initial_state.puzzle != puzzle:
            raise ValueError("initial_state는 같은 퍼즐에 속해야 합니다.")
        state = initial_state.clone()
    return Engine(MeowDomain()).propagate(state)
