"""Verify up to two solutions directly from the region grid."""

from dataclasses import dataclass
from enum import StrEnum

from puzzle_common.constraints import has_distinct_representatives

from .model import Cell, Puzzle

type Solution = tuple[Cell, ...]


class ExactStatus(StrEnum):
    UNSOLVABLE = "UNSOLVABLE"
    UNIQUE = "UNIQUE"
    MULTIPLE = "MULTIPLE"


@dataclass(frozen=True, slots=True)
class ExactResult:
    status: ExactStatus
    solutions: tuple[Solution, ...]


def _can_match(sources: list[int], targets: list[int]) -> bool:
    domains = tuple(
        sum(1 << index for index, target in enumerate(targets) if source & target)
        for source in sources
    )
    return has_distinct_representatives(domains)


class ExactVerifier:
    def __init__(self, puzzle: Puzzle) -> None:
        self.puzzle = puzzle

    def verify(self) -> ExactResult:
        grid = self.puzzle.region_grid
        size = len(grid)
        labels = {}
        units = [0] * (3 * size)
        memberships = []
        for row, values in enumerate(grid):
            for col, label in enumerate(values):
                region = labels.setdefault(label, len(labels))
                triple = (row, size + col, 2 * size + region)
                memberships.append(triple)
                for unit in triple:
                    units[unit] |= 1 << (row * size + col)

        forbidden = []
        for index, (row_unit, col_unit, region_unit) in enumerate(memberships):
            row, col = divmod(index, size)
            mask = units[row_unit] | units[col_unit] | units[region_unit]
            for r in (row - 1, row + 1):
                for c in (col - 1, col + 1):
                    if 0 <= r < size and 0 <= c < size:
                        mask |= 1 << (r * size + c)
            forbidden.append(mask)

        chosen = []
        solutions = []

        def visit(available, remaining):
            if not remaining:
                solutions.append(tuple(sorted(chosen)))
                return
            best = 0
            fewest = size * size + 1
            families = [[], [], []]
            for unit in remaining:
                choices = units[unit] & available
                count = choices.bit_count()
                if not count:
                    return
                families[unit // size].append(choices)
                if count < fewest:
                    fewest, best = count, choices

            # A completion matches every open row, column and region bijectively
            # to each other family. Reject Hall violations before branching.
            if fewest > 1 and not all(
                _can_match(families[a], families[b])
                for a, b in ((0, 1), (0, 2), (1, 2))
            ):
                return
            while best and len(solutions) < 2:
                bit = best & -best
                best ^= bit
                index = bit.bit_length() - 1
                chosen.append(divmod(index, size))
                visit(
                    available & ~forbidden[index],
                    tuple(u for u in remaining if u not in memberships[index]),
                )
                chosen.pop()

        visit((1 << (size * size)) - 1, tuple(range(3 * size)))
        status = (ExactStatus.UNSOLVABLE, ExactStatus.UNIQUE, ExactStatus.MULTIPLE)[
            len(solutions)
        ]
        return ExactResult(status, tuple(solutions))


def verify_exact(puzzle: Puzzle) -> ExactResult:
    return ExactVerifier(puzzle).verify()
