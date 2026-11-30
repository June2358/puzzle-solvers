"""Return one logical wave from a single unchanged Sudoku snapshot."""

from collections.abc import Callable, Iterable
from itertools import chain, combinations
from operator import itemgetter
from typing import Final

from puzzle_common.constraints import locked_candidate_targets
from puzzle_common.coordinates import cell_name as _cell_name

from .board import Grid
from .solve_types import (
    Assignment,
    CandidateGrid,
    Elimination,
    Technique,
    TechniqueResult,
)
from .topology import (
    BOX_SIZE,
    BOXES,
    CELLS,
    COLS,
    DIGITS,
    PEERS,
    ROWS,
    UNITS,
    Cell,
    Unit,
)

type _TechniqueFinder = Callable[[Grid, CandidateGrid], TechniqueResult | None]


def _unit_name(unit_index: int) -> str:
    group, index = divmod(unit_index, len(ROWS))
    return f"{('행', '열', '박스')[group]} {index + 1}"


def _merge_cells(*groups: Unit) -> tuple[Cell, ...]:
    """Return cells in first-seen order without duplicates."""

    return tuple(dict.fromkeys(chain.from_iterable(groups)))


def _compatible_assignments(
    assignments: Iterable[Assignment],
) -> tuple[Assignment, ...]:
    """A failed probe can expose incompatible singles. Keep the first one."""
    compatible: list[Assignment] = []
    for assignment in assignments:
        if any(
            assignment.cell == accepted.cell
            or (
                assignment.value == accepted.value
                and assignment.cell in PEERS[accepted.cell]
            )
            for accepted in compatible
        ):
            continue
        compatible.append(assignment)
    return tuple(compatible)


def _candidate_positions(
    grid: Grid, candidates: CandidateGrid, unit: Unit
) -> dict[int, list[Cell]]:
    positions = {digit: [] for digit in DIGITS}
    for r, c in unit:
        if not grid[r][c]:
            for digit in candidates[r][c]:
                positions[digit].append((r, c))
    return positions


def _house_singles(
    technique: Technique, units: dict[Assignment, int]
) -> TechniqueResult | None:
    assignments = _compatible_assignments(units)
    if not assignments:
        return None
    count = len(assignments)
    first = assignments[0]
    name = _unit_name(units[first])
    if technique is Technique.FULL_HOUSE:
        explanation = (
            f"{name}에 빈칸이 하나뿐이며 빠진 숫자는 {first.value}입니다."
            if count == 1
            else f"표시된 {count}칸은 각각 해당 단위의 마지막 빈칸입니다."
        )
    else:
        explanation = (
            f"{name}에서 후보 {first.value}이 가능한 위치가 하나뿐입니다."
            if count == 1
            else f"표시된 {count}칸은 각 단위에서 해당 숫자가 가능한 유일한 위치입니다."
        )
    return TechniqueResult(
        technique,
        assignments=assignments,
        explanation=explanation,
        evidence_cells=tuple(assignment.cell for assignment in assignments),
        context_cells=_merge_cells(
            *(UNITS[units[assignment]] for assignment in assignments)
        ),
    )


def find_full_house(grid: Grid, candidates: CandidateGrid) -> TechniqueResult | None:
    units: dict[Assignment, int] = {}
    for index, unit in enumerate(UNITS):
        empty = [(row, col) for row, col in unit if grid[row][col] == 0]
        if len(empty) != 1:
            continue
        row, col = empty[0]
        missing = DIGITS.difference(grid[r][c] for r, c in unit)
        if len(missing) == 1 and missing <= candidates[row][col]:
            units.setdefault(Assignment((row, col), min(missing)), index)
    return _house_singles(Technique.FULL_HOUSE, units)


def find_naked_single(
    grid: Grid,
    candidates: CandidateGrid,
) -> TechniqueResult | None:
    """Find every Naked Single visible in one unchanged state snapshot."""

    assignments = _compatible_assignments(
        Assignment((row, col), min(candidates[row][col]))
        for row, col in CELLS
        if grid[row][col] == 0 and len(candidates[row][col]) == 1
    )
    if not assignments:
        return None

    if len(assignments) == 1:
        explanation = "표시된 칸에 가능한 후보가 하나뿐입니다."
    else:
        explanation = f"표시된 {len(assignments)}칸은 각각 가능한 후보가 하나뿐입니다."

    return TechniqueResult(
        technique=Technique.NAKED_SINGLE,
        assignments=assignments,
        evidence_cells=tuple(assignment.cell for assignment in assignments),
        explanation=explanation,
    )


def find_hidden_single(grid: Grid, candidates: CandidateGrid) -> TechniqueResult | None:
    units: dict[Assignment, int] = {}
    for index, unit in enumerate(UNITS):
        positions = _candidate_positions(grid, candidates, unit)
        for value in sorted(DIGITS):
            if len(positions[value]) == 1:
                units.setdefault(Assignment(positions[value][0], value), index)
    return _house_singles(Technique.HIDDEN_SINGLE, units)


def _box_index(cell: Cell) -> int:
    row, col = cell
    return (row // BOX_SIZE) * BOX_SIZE + col // BOX_SIZE


_LINES = (("행", ROWS, itemgetter(0)), ("열", COLS, itemgetter(1)))
_BOXES = (("박스", BOXES, _box_index),)


def _locked_candidates(
    grid: Grid, candidates: CandidateGrid, technique: Technique
) -> TechniqueResult | None:
    """Pointing looks from box to line; claiming swaps the source and target."""
    sources, targets = (
        (_BOXES, _LINES)
        if technique is Technique.LOCKED_CANDIDATES_POINTING
        else (_LINES, _BOXES)
    )
    for source_name, sources_by_index, _ in sources:
        for index, unit in enumerate(sources_by_index):
            positions = _candidate_positions(grid, candidates, unit)
            for value in sorted(DIGITS):
                evidence = tuple(positions[value])
                if len(evidence) < 2:
                    continue
                for target_name, target_units, target_index in targets:
                    locked = locked_candidate_targets(
                        unit,
                        evidence,
                        target_units,
                        target_index,
                        lambda cell, value=value: (
                            grid[cell[0]][cell[1]] == 0
                            and value in candidates[cell[0]][cell[1]]
                        ),
                    )
                    if locked is not None:
                        target, cells = locked
                        return TechniqueResult(
                            technique,
                            eliminations=tuple(
                                Elimination(cell, frozenset({value})) for cell in cells
                            ),
                            evidence_cells=evidence,
                            context_cells=_merge_cells(unit, target_units[target]),
                            explanation=(
                                f"{source_name} {index + 1}의 후보 {value}가 "
                                f"{target_name} {target + 1}에 고정되어 있습니다."
                            ),
                        )
    return None


def find_locked_candidates_pointing(
    grid: Grid, candidates: CandidateGrid
) -> TechniqueResult | None:
    return _locked_candidates(grid, candidates, Technique.LOCKED_CANDIDATES_POINTING)


def find_locked_candidates_claiming(
    grid: Grid, candidates: CandidateGrid
) -> TechniqueResult | None:
    return _locked_candidates(grid, candidates, Technique.LOCKED_CANDIDATES_CLAIMING)


def _remove_from(grid, candidates, cells, digits) -> tuple[Elimination, ...]:
    return tuple(
        Elimination((r, c), removed)
        for r, c in cells
        if not grid[r][c] and (removed := candidates[r][c] & digits)
    )


def _find_naked_subset(
    grid: Grid, candidates: CandidateGrid, size: int, technique: Technique
) -> TechniqueResult | None:
    locked = technique in (Technique.LOCKED_PAIR, Technique.LOCKED_TRIPLE)
    for index, unit in enumerate(ROWS + COLS if locked else UNITS):
        eligible = [
            cell
            for cell in unit
            if not grid[cell[0]][cell[1]]
            and 2 <= len(candidates[cell[0]][cell[1]]) <= size
        ]
        for group in combinations(eligible, size):
            digits = frozenset().union(*(candidates[r][c] for r, c in group))
            if len(digits) != size:
                continue
            rows, cols = zip(*group, strict=True)
            box = _box_index(group[0])
            in_crossing = (len(set(rows)) == 1 or len(set(cols)) == 1) and all(
                cell in BOXES[box] for cell in group
            )
            if locked != in_crossing:
                continue
            context = _merge_cells(unit, BOXES[box]) if locked else unit
            removals = _remove_from(
                grid, candidates, (c for c in context if c not in group), digits
            )
            if removals:
                cells = ", ".join(map(_cell_name, group))
                name = _unit_name(index)
                subject = (
                    f"{cells}가 {name}과 박스 {box + 1}에서"
                    if locked
                    else f"{name}의 {cells}가"
                )
                return TechniqueResult(
                    technique,
                    eliminations=removals,
                    evidence_cells=group,
                    context_cells=context,
                    explanation=f"{subject} 후보 {sorted(digits)}를 독점합니다.",
                )
    return None


def _find_hidden_subset(
    grid: Grid, candidates: CandidateGrid, size: int, technique: Technique
) -> TechniqueResult | None:
    for index, unit in enumerate(UNITS):
        positions = _candidate_positions(grid, candidates, unit)
        eligible = [
            digit for digit in sorted(DIGITS) if 0 < len(positions[digit]) <= size
        ]
        for digits in combinations(eligible, size):
            group = tuple(sorted(set().union(*(positions[d] for d in digits))))
            if len(group) != size:
                continue
            removals = _remove_from(grid, candidates, group, DIGITS.difference(digits))
            if removals:
                return TechniqueResult(
                    technique,
                    eliminations=removals,
                    evidence_cells=group,
                    context_cells=unit,
                    explanation=f"{_unit_name(index)}에서 후보 {list(digits)}가 표시된 {size}칸에만 존재합니다.",
                )
    return None


def find_locked_pair(grid: Grid, candidates: CandidateGrid) -> TechniqueResult | None:
    return _find_naked_subset(grid, candidates, 2, Technique.LOCKED_PAIR)


def find_naked_pair(grid: Grid, candidates: CandidateGrid) -> TechniqueResult | None:
    return _find_naked_subset(grid, candidates, 2, Technique.NAKED_PAIR)


def find_locked_triple(grid: Grid, candidates: CandidateGrid) -> TechniqueResult | None:
    return _find_naked_subset(grid, candidates, 3, Technique.LOCKED_TRIPLE)


def find_naked_triple(grid: Grid, candidates: CandidateGrid) -> TechniqueResult | None:
    return _find_naked_subset(grid, candidates, 3, Technique.NAKED_TRIPLE)


def find_hidden_pair(grid: Grid, candidates: CandidateGrid) -> TechniqueResult | None:
    return _find_hidden_subset(grid, candidates, 2, Technique.HIDDEN_PAIR)


def find_hidden_triple(grid: Grid, candidates: CandidateGrid) -> TechniqueResult | None:
    return _find_hidden_subset(grid, candidates, 3, Technique.HIDDEN_TRIPLE)


_TECHNIQUE_FINDERS: Final[tuple[_TechniqueFinder, ...]] = (
    find_full_house,
    find_naked_single,
    find_hidden_single,
    find_locked_pair,
    find_naked_pair,
    find_locked_candidates_pointing,
    find_locked_candidates_claiming,
    find_locked_triple,
    find_naked_triple,
    find_hidden_pair,
    find_hidden_triple,
)


def find_next_deduction(
    grid: Grid,
    candidates: CandidateGrid,
) -> TechniqueResult | None:
    """Return the first available deduction in stable easiest-first order."""

    if not any(0 in row for row in grid):
        return None
    for finder in _TECHNIQUE_FINDERS:
        result = finder(grid, candidates)
        if result is not None:
            return result
    return None
