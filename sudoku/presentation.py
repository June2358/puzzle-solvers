"""Board views and playback explanations for sudoku."""

from puzzle_common.coordinates import cell_name
from puzzle_common.engine import SolveResult
from puzzle_common.presentation import FrameKind, PlaybackFrame, describe_frame
from puzzle_common.ui_style import (
    ACCENT,
    ACCENT_YELLOW,
    BLACK,
    CANDIDATE_GRAY,
    ORANGE,
    PRIMARY_DARK,
    PRIMARY_LIGHT,
    RED,
)
from puzzle_common.view import (
    BoardView,
    CellMark,
    CellView,
    FrameData,
    Grid,
    PlaybackDetails,
)

from .board import find_conflicting_cells, validate_grid
from .solve_types import (
    Assignment,
    ContradictionKind,
    ContradictionWitness,
    Technique,
    TechniqueResult,
)
from .topology import COLS, ROWS, SIZE, UNITS

REGIONS = tuple(
    tuple((row // 3) * 3 + column // 3 for column in range(SIZE)) for row in range(SIZE)
)
_TECHNIQUE_LABELS = {
    Technique.FULL_HOUSE: "Full House",
    Technique.NAKED_SINGLE: "Naked Single",
    Technique.HIDDEN_SINGLE: "Hidden Single",
    Technique.LOCKED_PAIR: "Locked Pair",
    Technique.NAKED_PAIR: "Naked Pair",
    Technique.LOCKED_CANDIDATES_POINTING: "Locked Candidates — Pointing",
    Technique.LOCKED_CANDIDATES_CLAIMING: "Locked Candidates — Claiming",
    Technique.LOCKED_TRIPLE: "Locked Triple",
    Technique.NAKED_TRIPLE: "Naked Triple",
    Technique.HIDDEN_PAIR: "Hidden Pair",
    Technique.HIDDEN_TRIPLE: "Hidden Triple",
    Technique.REFUTATION: "귀류법",
}


PROBE_DESCRIPTION = (
    "2후보 셀의 가정을 H1 점수 순으로 살펴봅니다. "
    "같은 점수에서는 정체된 가정보다 새 가정을 먼저 시도합니다."
)


def _contradiction_message(witness: ContradictionWitness) -> str:
    if witness.kind is ContradictionKind.EMPTY_CELL and len(witness.cells) == 1:
        cell = witness.cells[0]
        return (
            f"모순을 발견했습니다. R{cell[0] + 1}C{cell[1] + 1}에 남은 후보가 없습니다."
        )
    if (
        witness.kind is ContradictionKind.MISSING_DIGIT
        and witness.unit_index is not None
        and len(witness.digits) == 1
    ):
        index = witness.unit_index
        unit_name = (
            f"{index + 1}행"
            if index < len(ROWS)
            else f"{index - len(ROWS) + 1}열"
            if index < len(ROWS) + len(COLS)
            else f"{index - len(ROWS) - len(COLS) + 1}번 박스"
        )
        return (
            f"모순을 발견했습니다. {unit_name}에 숫자 {min(witness.digits)}가 "
            "들어갈 곳이 없습니다."
        )
    raise RuntimeError("구조가 잘못된 모순 witness입니다.")


def frame_data(grid: Grid, frame: PlaybackFrame) -> FrameData:
    deduction = frame.deduction
    contradiction = frame.contradiction
    technique = ""
    if deduction is not None:
        technique = (
            "Last Digit"
            if deduction.technique is Technique.FULL_HOUSE
            and len(deduction.assignments) == 1
            and all(value != 0 for row in frame.snapshot[0] for value in row)
            else _TECHNIQUE_LABELS[deduction.technique]
        )
    return FrameData(
        source=frame.snapshot,
        values=frame.snapshot[0],
        candidates=frame.snapshot[1],
        placements=tuple((item.cell, item.value) for item in deduction.assignments)
        if deduction
        else (),
        eliminations=tuple(
            (item.cell, tuple(sorted(item.values))) for item in deduction.eliminations
        )
        if deduction
        else (),
        context=deduction.context_cells if deduction else (),
        evidence=deduction.evidence_cells if deduction else (),
        contradiction_context=UNITS[contradiction.unit_index]
        if contradiction is not None and contradiction.unit_index is not None
        else (),
        contradiction_cells=contradiction.cells if contradiction else (),
        decision=(frame.assumption.cell, frame.assumption.value)
        if frame.assumption is not None
        else None,
        technique=technique,
        reason=deduction.explanation if deduction else "",
        contradiction=_contradiction_message(contradiction) if contradiction else "",
    )


def validate_frame(grid: Grid, frame: PlaybackFrame) -> None:
    snapshot = frame.snapshot
    if (
        not isinstance(snapshot, tuple)
        or len(snapshot) != 2
        or any(
            not isinstance(board, tuple)
            or len(board) != SIZE
            or any(not isinstance(row, tuple) or len(row) != SIZE for row in board)
            for board in snapshot
        )
    ):
        raise TypeError("스도쿠 grid/candidates가 필요합니다.")
    values, candidates = snapshot
    if any(
        type(value) is not int or not 0 <= value <= SIZE
        for row in values
        for value in row
    ):
        raise TypeError("스도쿠 grid는 0~9 정수로 구성되어야 합니다.")
    if any(
        not isinstance(values, frozenset)
        or any(type(value) is not int or not 1 <= value <= SIZE for value in values)
        for row in candidates
        for values in row
    ):
        raise TypeError("스도쿠 후보는 1~9 정수의 frozenset이어야 합니다.")
    if (
        frame.deduction is not None
        and not isinstance(frame.deduction, TechniqueResult)
        or frame.contradiction is not None
        and not isinstance(frame.contradiction, ContradictionWitness)
        or frame.assumption is not None
        and not isinstance(frame.assumption, Assignment)
        or any(not isinstance(decision, Assignment) for decision in frame.candidates)
    ):
        raise TypeError("스도쿠 추론과 가정이 필요합니다.")
    if frame.kind is FrameKind.START and values != grid:
        raise ValueError("풀이 결과가 전달된 문제에서 생성되지 않았습니다.")


def editor_view(grid: Grid) -> BoardView:
    grid = validate_grid(grid)
    conflicts = find_conflicting_cells(grid)
    rows = []
    for row, values in enumerate(grid):
        cells = []
        for column, value in enumerate(values):
            conflict = (row, column) in conflicts
            cells.append(
                CellView(
                    marks=(CellMark(text=str(value), color=RED if conflict else BLACK),)
                    if value
                    else (),
                    highlights=((*RED, 45),) if conflict else (),
                )
            )
        rows.append(tuple(cells))
    return BoardView(grid, tuple(rows), REGIONS)


def frame_view(grid: Grid, frame: PlaybackFrame) -> BoardView:
    data = frame_data(grid, frame)
    placed = {cell for cell, _ in data.placements}
    removed = dict(data.eliminations)
    active = (
        frame.active_assumption.cell if frame.active_assumption is not None else None
    )
    groups = (
        (set(data.context), (*PRIMARY_LIGHT, 42)),
        (set(data.contradiction_context), (*RED, 35)),
        (set(data.evidence), (*ACCENT_YELLOW, 70)),
        (removed, (*RED, 65)),
        (placed, (*ACCENT, 70)),
        (set(data.contradiction_cells), (*RED, 80)),
    )
    rows = []
    for row, values in enumerate(data.values):
        cells = []
        for column, value in enumerate(values):
            cell = (row, column)
            highlights = [color for group, color in groups if cell in group]
            if cell == active:
                highlights.append((*ORANGE, 80))
            elif (
                frame.kind is FrameKind.REFUTATION
                and frame.assumption is not None
                and cell == frame.assumption.cell
            ):
                highlights.append((*RED, 80))
            if value:
                color = (
                    ORANGE
                    if cell == active
                    else BLACK
                    if grid[row][column]
                    else ACCENT
                    if cell in placed
                    else PRIMARY_DARK
                )
                marks = (CellMark(text=str(value), color=color),)
            else:
                eliminated = set(removed.get(cell, ()))
                marks = tuple(
                    CellMark(
                        text=str(candidate),
                        slot=candidate - 1,
                        color=RED if candidate in eliminated else CANDIDATE_GRAY,
                        struck=candidate in eliminated,
                    )
                    for candidate in sorted(data.candidates[row][column] | eliminated)
                )
            cells.append(
                CellView(
                    marks=marks,
                    highlights=tuple(highlights),
                    outline=ORANGE if cell == active else None,
                )
            )
        rows.append(tuple(cells))
    return BoardView(data.source, tuple(rows), REGIONS)


def describe(grid: Grid, frame: PlaybackFrame, result: SolveResult) -> PlaybackDetails:
    data = frame_data(grid, frame)
    placed = tuple(f"{cell_name(cell)} = {value}" for cell, value in data.placements)
    eliminated = tuple(
        f"{cell_name(cell)}: {', '.join(map(str, values))}"
        for cell, values in data.eliminations
    )
    assumption = frame.assumption
    decision = (
        f"{cell_name(assumption.cell)} = {assumption.value}"
        if assumption is not None
        else ""
    )
    return describe_frame(
        frame,
        result,
        data,
        decision=decision,
        probe_description=PROBE_DESCRIPTION,
        effects=(("확정 칸", placed), ("후보 제거", eliminated)),
    )
