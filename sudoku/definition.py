"""Sudoku rules and native trace data for the common app."""

from puzzle_common.catalog import load_catalog
from puzzle_common.json_input import decode_json
from puzzle_common.puzzle import PuzzleDefinition
from puzzle_common.view import Grid

from . import presentation
from .board import InvalidBoardError, Puzzle, validate_grid
from .solver import solve as solve_native

OCR_MATRIX_PROMPT = """Transcribe the Sudoku puzzle in the attached image.

Rules:
1. Do not solve the puzzle or infer any missing digit.
2. Read cells from top to bottom and left to right.
3. Copy only clearly visible fixed/given digits.
4. Use 0 for every blank or unreadable cell.
5. Ignore pencil marks, candidate notes, highlights, and surrounding text.
6. Return exactly one 9x9 JSON array of integers from 0 to 9.
7. Return raw JSON only: no explanation, Markdown code fence, or object wrapper.

The following example demonstrates the output format only. Do not copy its
digits unless they are actually visible in the attached image.

Example visible grid:
53..7....
6..195...
.98....6.
8...6...3
4..8.3..1
7...2...6
.6....28.
...419..5
....8..79

Required example output:
[
  [5, 3, 0, 0, 7, 0, 0, 0, 0],
  [6, 0, 0, 1, 9, 5, 0, 0, 0],
  [0, 9, 8, 0, 0, 0, 0, 6, 0],
  [8, 0, 0, 0, 6, 0, 0, 0, 3],
  [4, 0, 0, 8, 0, 3, 0, 0, 1],
  [7, 0, 0, 0, 2, 0, 0, 0, 6],
  [0, 6, 0, 0, 0, 0, 2, 8, 0],
  [0, 0, 0, 4, 1, 9, 0, 0, 5],
  [0, 0, 0, 0, 8, 0, 0, 7, 9]
]"""


class MatrixParseError(ValueError):
    """Raised when AI/OCR JSON is not one raw 9x9 integer matrix."""


def parse_matrix_json(text: str) -> Grid:
    """Parse a raw JSON 9x9 integer array without applying Sudoku rules."""

    decoded = decode_json(text, MatrixParseError)

    if type(decoded) is not list:
        raise MatrixParseError("최상위 JSON 값은 9개 행을 가진 배열이어야 합니다.")
    if any(type(row) is not list for row in decoded):
        raise MatrixParseError("JSON의 각 행은 배열이어야 합니다.")

    try:
        return validate_grid(decoded)
    except InvalidBoardError as exc:
        raise MatrixParseError(str(exc)) from exc


def _validate_preset(grid: object) -> Grid:
    puzzle = Puzzle(grid)
    if not puzzle.givens:
        raise InvalidBoardError("퍼즐에는 초기 단서가 없습니다.")
    return puzzle.grid


def load_puzzle_catalog():
    return load_catalog(__package__, _validate_preset)


def solve(grid: Grid):
    puzzle = Puzzle(grid)
    if not puzzle.givens:
        raise InvalidBoardError("최소 한 개 이상의 초기 숫자를 입력하세요.")
    return solve_native(puzzle)


DEFINITION = PuzzleDefinition(
    key="sudoku",
    title="스도쿠",
    symbols=tuple(range(1, 10)),
    empty=0,
    default_size=9,
    size_range=(9, 9),
    prompt=OCR_MATRIX_PROMPT,
    presets=load_puzzle_catalog(),
    normalize=validate_grid,
    parse=parse_matrix_json,
    solve=solve,
    frame_data=presentation.frame_data,
    validate_frame=presentation.validate_frame,
    editor_view=presentation.editor_view,
    build_board=presentation.frame_view,
    build_details=presentation.describe,
)
