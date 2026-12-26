"""Mutable logical board state and immutable finder snapshots."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from itertools import combinations

from puzzle_common.constraints import has_distinct_representatives
from puzzle_common.coordinates import cell_name

from .model import Cell, Puzzle, Unit


class CellState(StrEnum):
    """The three states used by the logic engine."""

    POSSIBLE = "possible"
    EXCLUDED = "excluded"
    CAT = "cat"


type StatusGrid = tuple[tuple[CellState, ...], ...]


@dataclass(frozen=True, slots=True)
class Contradiction:
    message: str
    blocked_unit: str = ""
    cells: Unit = ()


class InvalidStateTransitionError(ValueError):
    """Raised when a requested state change contradicts current knowledge."""


def _normalize_status_grid(puzzle: Puzzle, value: object) -> StatusGrid:
    if not isinstance(value, (tuple, list)) or len(value) != puzzle.size:
        raise ValueError(f"상태에는 정확히 {puzzle.size}개 행이 있어야 합니다.")

    rows: list[tuple[CellState, ...]] = []
    for row_index, row in enumerate(value):
        if not isinstance(row, (tuple, list)) or len(row) != puzzle.size:
            raise ValueError(
                f"상태의 {row_index + 1}행에는 정확히 "
                f"{puzzle.size}개 셀이 있어야 합니다."
            )
        if any(not isinstance(status, CellState) for status in row):
            raise TypeError("모든 셀 상태는 CellState여야 합니다.")
        rows.append(tuple(row))
    return tuple(rows)


@dataclass(frozen=True, slots=True)
class LogicSnapshot:
    """An immutable board image safe to hand to deduction finders."""

    puzzle: Puzzle
    status_grid: StatusGrid

    def __post_init__(self) -> None:
        if not isinstance(self.puzzle, Puzzle):
            raise TypeError("LogicSnapshot은 Puzzle을 필요로 합니다.")
        object.__setattr__(
            self,
            "status_grid",
            _normalize_status_grid(self.puzzle, self.status_grid),
        )

    @property
    def possible_cells(self) -> tuple[Cell, ...]:
        return tuple(
            (r, c)
            for r, c in self.puzzle.cells
            if self.status_grid[r][c] is CellState.POSSIBLE
        )

    @property
    def cats(self) -> frozenset[Cell]:
        return frozenset(
            (r, c)
            for r, c in self.puzzle.cells
            if self.status_grid[r][c] is CellState.CAT
        )

    def status_at(self, cell: Cell) -> CellState:
        row, col = self.puzzle.validate_cell(cell)
        return self.status_grid[row][col]

    def is_possible(self, cell: Cell) -> bool:
        return self.status_at(cell) is CellState.POSSIBLE

    def is_excluded(self, cell: Cell) -> bool:
        return self.status_at(cell) is CellState.EXCLUDED

    def is_cat(self, cell: Cell) -> bool:
        return self.status_at(cell) is CellState.CAT

    def _filter_unit(self, unit: Iterable[Cell], status: CellState) -> tuple[Cell, ...]:
        if isinstance(unit, (str, bytes)):
            raise TypeError("unit은 셀 좌표의 iterable이어야 합니다.")
        cells = map(self.puzzle.validate_cell, unit)
        return tuple((r, c) for r, c in cells if self.status_grid[r][c] is status)

    def candidates_for(self, unit: Iterable[Cell]) -> tuple[Cell, ...]:
        return self._filter_unit(unit, CellState.POSSIBLE)

    def cats_in(self, unit: Iterable[Cell]) -> tuple[Cell, ...]:
        return self._filter_unit(unit, CellState.CAT)

    def open_units(self, units: tuple[Unit, ...]) -> Iterator[tuple[int, Unit, Unit]]:
        """Yield each unfilled puzzle unit and its available cells in board order."""
        cats = self.cats
        for index, unit in enumerate(units):
            if cats.isdisjoint(unit):
                candidates = tuple(
                    (r, c)
                    for r, c in unit
                    if self.status_grid[r][c] is CellState.POSSIBLE
                )
                yield index, unit, candidates

    def has_contradiction(self) -> bool:
        return self.contradiction() is not None

    def contradiction_message(self) -> str | None:
        issue = self.contradiction()
        return issue.message if issue else None

    def contradiction(self) -> Contradiction | None:
        """Report conflicts, empty units, or impossible region-to-line matching."""

        cats = self.cats
        for first, second in combinations(sorted(cats), 2):
            if second in self.puzzle.conflicts[first]:
                return Contradiction(
                    f"{cell_name(first)}과 {cell_name(second)}의 고양이가 충돌합니다."
                )

        named_groups = (
            ("행", self.puzzle.rows),
            ("열", self.puzzle.cols),
            ("색상 영역", self.puzzle.regions),
        )
        pending_single = False
        active_regions = []
        for name, units in named_groups:
            for index, cells, candidates in self.open_units(units):
                if not candidates:
                    if name == "색상 영역":
                        return Contradiction(
                            "표시된 색상 영역에 고양이를 놓을 칸이 없습니다.",
                            name,
                            cells,
                        )
                    return Contradiction(
                        f"{name} {index + 1}에 가능한 칸이 없습니다.",
                        f"{index + 1}{name}",
                        cells,
                    )
                pending_single |= len(candidates) == 1
                if name == "색상 영역":
                    active_regions.append(candidates)

        # Preserve direct deductions in the trace before testing remaining domains.
        if pending_single or any(
            self.is_possible(cell)
            for cat in cats
            for cell in self.puzzle.conflicts[cat]
        ):
            return None
        for axis, name in enumerate(("행", "열")):
            occupied = {cell[axis] for cell in cats}
            domains = tuple(
                sum(1 << index for index in {cell[axis] for cell in region} - occupied)
                for region in active_regions
            )
            if not has_distinct_representatives(domains):
                return Contradiction(
                    f"남은 색상 영역의 고양이들을 서로 다른 {name}에 놓을 수 없습니다."
                )
        return None

    def is_solved(self) -> bool:
        cats = self.cats
        # N nonconflicting cats fill all N rows, columns, and regions.
        return len(cats) == self.puzzle.size and not any(
            self.puzzle.conflicts[cell] & cats for cell in cats
        )


class LogicState:
    """Mutable cell states changed only through explicit primitive operations."""

    __slots__ = ("puzzle", "_statuses")

    def __init__(self, puzzle: Puzzle):
        if not isinstance(puzzle, Puzzle):
            raise TypeError("LogicState는 Puzzle에서 생성해야 합니다.")
        self.puzzle = puzzle
        self._statuses = [[CellState.POSSIBLE] * puzzle.size for _ in puzzle.rows]

    @classmethod
    def from_snapshot(cls, snapshot: LogicSnapshot) -> LogicState:
        if not isinstance(snapshot, LogicSnapshot):
            raise TypeError("LogicState.from_snapshot은 LogicSnapshot을 필요로 합니다.")
        state = cls(snapshot.puzzle)
        state._statuses = [list(row) for row in snapshot.status_grid]
        return state

    @property
    def status_grid(self) -> StatusGrid:
        return tuple(map(tuple, self._statuses))

    def exclude(self, cell: Cell) -> bool:
        """Mark a possible cell excluded; return whether state changed."""

        row, col = self.puzzle.validate_cell(cell)
        current = self._statuses[row][col]
        if current is CellState.EXCLUDED:
            return False
        if current is CellState.CAT:
            raise InvalidStateTransitionError(
                f"R{row + 1}C{col + 1}에는 이미 고양이가 있습니다."
            )
        self._statuses[row][col] = CellState.EXCLUDED
        return True

    def place_cat(self, cell: Cell) -> bool:
        """Place a cat without implicit propagation; return whether changed."""

        row, col = normalized = self.puzzle.validate_cell(cell)
        current = self._statuses[row][col]
        if current is CellState.CAT:
            return False
        if current is CellState.EXCLUDED:
            raise InvalidStateTransitionError(
                f"제외된 R{row + 1}C{col + 1}에는 고양이를 놓을 수 없습니다."
            )

        conflict = min(
            (
                (r, c)
                for r, c in self.puzzle.conflicts[normalized]
                if self._statuses[r][c] is CellState.CAT
            ),
            default=None,
        )
        if conflict is not None:
            raise InvalidStateTransitionError(
                f"{cell_name(normalized)}은 이미 놓인 {cell_name(conflict)}과 충돌합니다."
            )

        self._statuses[row][col] = CellState.CAT
        return True

    def snapshot(self) -> LogicSnapshot:
        return LogicSnapshot(self.puzzle, self.status_grid)

    def find_contradiction(self) -> str | None:
        return self.snapshot().contradiction_message()

    def is_complete(self) -> bool:
        return self.snapshot().is_solved()

    def clone(self) -> LogicState:
        clone = type(self)(self.puzzle)
        clone._statuses = [row[:] for row in self._statuses]
        return clone
