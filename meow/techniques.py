from collections.abc import Iterator
from functools import partial
from itertools import combinations

from puzzle_common.constraints import (
    has_distinct_representatives,
    locked_candidate_targets,
)
from puzzle_common.coordinates import cell_name

from .model import Cell, Puzzle, Unit
from .solve_types import Deduction, Technique, UnitKind, UnitRef
from .state import LogicSnapshot


def _units(puzzle: Puzzle, kind: UnitKind) -> tuple[Unit, ...]:
    return {
        UnitKind.ROW: puzzle.rows,
        UnitKind.COLUMN: puzzle.cols,
        UnitKind.REGION: puzzle.regions,
    }[kind]


def _index(puzzle: Puzzle, kind: UnitKind, cell: Cell) -> int:
    if kind is UnitKind.REGION:
        return puzzle.region_of(cell)
    return cell[0 if kind is UnitKind.ROW else 1]


def _name(kind: UnitKind, i: int) -> str:
    if kind is UnitKind.REGION:
        return "표시된 색상 영역"
    return f"{'행' if kind is UnitKind.ROW else '열'} {i + 1}"


def _names(kind: UnitKind, indices: tuple[int, ...] | list[int]) -> str:
    if kind is UnitKind.REGION:
        return f"표시된 {len(indices)}개 색상 영역"
    return ", ".join(_name(kind, i) for i in indices)


def _active_units(
    state: LogicSnapshot, kind: UnitKind
) -> Iterator[tuple[int, Unit, tuple[Cell, ...]]]:
    for index, unit, cells in state.open_units(_units(state.puzzle, kind)):
        if cells:
            yield index, unit, cells


def find_placed_cat_elimination(state: LogicSnapshot) -> Deduction | None:
    for cat in sorted(state.cats):
        targets = tuple(sorted(filter(state.is_possible, state.puzzle.conflicts[cat])))
        if targets:
            reason = f"{cell_name(cat)}에 고양이가 있으므로, 같은 행·열·색상 영역 또는 인접한 칸에는 고양이를 놓을 수 없습니다."
            return Deduction(
                Technique.PLACED_CAT_ELIMINATION,
                exclusions=targets,
                evidence_cells=(cat,),
                explanation=reason,
            )


def _single(
    state: LogicSnapshot, kind: UnitKind, technique: Technique
) -> Deduction | None:
    for i, _, cells in _active_units(state, kind):
        if len(cells) == 1:
            name = cell_name(cells[0])
            return Deduction(
                technique,
                placements=cells,
                evidence_cells=cells,
                evidence_units=(UnitRef(kind, i),),
                explanation=f"{_name(kind, i)}에서 고양이를 놓을 수 있는 칸은 {name} 하나뿐입니다. 따라서 {name}에 고양이를 놓습니다.",
            )


def find_row_single(state: LogicSnapshot) -> Deduction | None:
    return _single(state, UnitKind.ROW, Technique.ROW_SINGLE)


def find_column_single(state: LogicSnapshot) -> Deduction | None:
    return _single(state, UnitKind.COLUMN, Technique.COLUMN_SINGLE)


def find_region_single(state: LogicSnapshot) -> Deduction | None:
    return _single(state, UnitKind.REGION, Technique.REGION_SINGLE)


def find_region_line_lock(state: LogicSnapshot) -> Deduction | None:
    row, col, region = UnitKind.ROW, UnitKind.COLUMN, UnitKind.REGION
    for source, target, technique in (
        (region, row, Technique.REGION_TO_ROW_LOCK),
        (region, col, Technique.REGION_TO_COLUMN_LOCK),
        (row, region, Technique.ROW_TO_REGION_LOCK),
        (col, region, Technique.COLUMN_TO_REGION_LOCK),
    ):
        for i, unit, cells in _active_units(state, source):
            lock = locked_candidate_targets(
                unit,
                cells,
                _units(state.puzzle, target),
                partial(_index, state.puzzle, target),
                state.is_possible,
            )
            if lock is not None:
                j, targets = lock
                a, b = _name(source, i), _name(target, j)
                return Deduction(
                    technique,
                    exclusions=targets,
                    evidence_cells=cells,
                    evidence_units=(UnitRef(source, i), UnitRef(target, j)),
                    explanation=f"{a}의 남은 후보가 모두 {b}에 있습니다. 따라서 {b}의 고양이는 {a}에 있어야 하므로, 다른 후보를 제외합니다.",
                )


def find_unit_support(state: LogicSnapshot) -> Deduction | None:
    conflicts = state.puzzle.conflicts
    for kind in (UnitKind.REGION, UnitKind.ROW, UnitKind.COLUMN):
        for i, _, cells in _active_units(state, kind):
            blocked = conflicts[cells[0]].intersection(
                *(conflicts[c] for c in cells[1:])
            )
            targets = tuple(sorted(filter(state.is_possible, blocked)))
            if targets:
                label = _name(kind, i)
                where = (
                    cell_name(targets[0]) if len(targets) == 1 else "표시된 각 대상 칸"
                )
                effect = (
                    f"{where}는 X입니다."
                    if len(targets) == 1
                    else "이 칸들을 X로 표시합니다."
                )
                return Deduction(
                    Technique.UNIT_SUPPORT,
                    exclusions=targets,
                    evidence_cells=cells,
                    evidence_units=(UnitRef(kind, i),),
                    explanation=f"{where}에 고양이를 놓으면 {label}의 남은 후보가 모두 막힙니다. {label}에는 반드시 고양이 하나가 필요하므로 {effect}",
                )


def find_hall_lock(state: LogicSnapshot) -> Deduction | None:
    puzzle = state.puzzle
    active = {kind: tuple(_active_units(state, kind)) for kind in UnitKind}
    row, col, reg = UnitKind.ROW, UnitKind.COLUMN, UnitKind.REGION
    for source, target in (
        (row, col),
        (col, row),
        (reg, row),
        (row, reg),
        (reg, col),
        (col, reg),
    ):
        entries = [
            (i, cells, {_index(puzzle, target, c) for c in cells})
            for i, _, cells in active[source]
        ]
        for size in range(2, min(3, len(entries)) + 1):
            eligible = [entry for entry in entries if len(entry[2]) <= size]
            for group in combinations(eligible, size):
                indices = sorted(set.union(*(indices for _, _, indices in group)))
                if len(indices) != size or not has_distinct_representatives(
                    tuple(sum(1 << j for j in targets) for _, _, targets in group)
                ):
                    continue
                evidence = tuple(sorted(c for _, cells, _ in group for c in cells))
                excluded = tuple(
                    sorted(
                        c
                        for j in indices
                        for c in _units(puzzle, target)[j]
                        if c not in evidence and state.is_possible(c)
                    )
                )
                if excluded:
                    sources = tuple(i for i, _, _ in group)
                    refs = tuple(UnitRef(source, i) for i in sources) + tuple(
                        UnitRef(target, j) for j in indices
                    )
                    a, b = _names(source, sources), _names(target, indices)
                    return Deduction(
                        Technique.HALL_LOCK,
                        exclusions=excluded,
                        evidence_cells=evidence,
                        evidence_units=refs,
                        explanation=f"{a}의 남은 후보가 {b}에만 있습니다. 이 단위들에는 고양이 {size}마리가 필요하므로 {b}은 이 고양이들이 차지합니다. 따라서 다른 후보를 제외합니다.",
                    )


DIRECT_PROPAGATION_FINDERS = (
    find_placed_cat_elimination,
    find_row_single,
    find_column_single,
    find_region_single,
)
CONTAINER_MATCHING_FINDERS = (find_region_line_lock, find_hall_lock)
UNIT_SUPPORT_FINDERS = (find_unit_support,)
TECHNIQUE_FINDERS = (
    DIRECT_PROPAGATION_FINDERS + CONTAINER_MATCHING_FINDERS + UNIT_SUPPORT_FINDERS
)


def find_next_deduction(state: LogicSnapshot) -> Deduction | None:
    for finder in TECHNIQUE_FINDERS:
        if deduction := finder(state):
            return deduction
