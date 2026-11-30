"""Coordinate tables for the three Sudoku constraint families."""

from types import MappingProxyType

type Cell = tuple[int, int]
type Unit = tuple[Cell, ...]
SIZE = 9
BOX_SIZE = 3
DIGITS = frozenset(range(1, SIZE + 1))
ROWS = tuple(tuple((r, c) for c in range(SIZE)) for r in range(SIZE))
COLS = tuple(zip(*ROWS, strict=True))
CELLS = tuple(cell for row in ROWS for cell in row)
BOXES = tuple(
    tuple((r + dr, c + dc) for dr in range(BOX_SIZE) for dc in range(BOX_SIZE))
    for r in range(0, SIZE, BOX_SIZE)
    for c in range(0, SIZE, BOX_SIZE)
)
UNITS = ROWS + COLS + BOXES
PEERS = MappingProxyType(
    {
        cell: frozenset(x for unit in UNITS if cell in unit for x in unit if x != cell)
        for cell in CELLS
    }
)
