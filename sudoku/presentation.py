"""Board views and playback explanations for sudoku."""

from dataclasses import replace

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
    WHITE,
)
from puzzle_common.view import (
    BoardView,
    CandidateChange,
    CellMark,
    CellView,
    FrameData,
    Grid,
    PlaybackDetails,
)

from .board import _find_conflicts_in_valid_grid, validate_grid
from .solve_types import (
    Assignment,
    ContradictionKind,
    ContradictionWitness,
    Technique,
    TechniqueResult,
)
from .topology import BOX_SIZE, ROWS, SIZE, UNITS

REGIONS = tuple(
    tuple((row // BOX_SIZE) * BOX_SIZE + column // BOX_SIZE for column in range(SIZE))
    for row in range(SIZE)
)
_TECHNIQUE_LABELS = {
    **{technique: technique.value.replace("_", " ").title() for technique in Technique},
    Technique.LOCKED_CANDIDATES_POINTING: "Locked Candidates — Pointing",
    Technique.LOCKED_CANDIDATES_CLAIMING: "Locked Candidates — Claiming",
    Technique.HIDDEN_SINGLE: "숨은 싱글  ·  Hidden Single",
    Technique.REFUTATION: "귀류법",
}

PROBE_DESCRIPTION = (
    "2후보 셀의 가정을 H1 점수 순으로 살펴봅니다. "
    "같은 점수에서는 정체된 가정보다 새 가정을 먼저 시도합니다."
)


def _unit_name(index: int) -> str:
    group, number = divmod(index, SIZE)
    return f"{number + 1}{('행', '열', '번 구역')[group]}"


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
        unit_name = _unit_name(witness.unit_index)
        return (
            f"모순을 발견했습니다. {unit_name}에 숫자 {min(witness.digits)}가 "
            "들어갈 곳이 없습니다."
        )
    raise RuntimeError("구조가 잘못된 모순 witness입니다.")


def frame_data(frame: PlaybackFrame) -> FrameData:
    deduction = frame.deduction
    contradiction = frame.contradiction
    technique = ""
    if deduction is not None:
        technique = (
            "Last Digit"
            if deduction.technique is Technique.FULL_HOUSE
            and len(deduction.assignments) == 1
            and all(0 not in row for row in frame.snapshot[0])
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
    conflicts = _find_conflicts_in_valid_grid(grid)
    empty = CellView()

    def cell_view(row: int, column: int) -> CellView:
        value = grid[row][column]
        if not value:
            return empty
        conflict = (row, column) in conflicts
        return CellView(
            marks=(CellMark(text=str(value), color=RED if conflict else BLACK),),
            highlights=((*RED, 45),) if conflict else (),
        )

    return BoardView(
        grid, tuple(tuple(cell_view(r, c) for r, c in row) for row in ROWS), REGIONS
    )


def frame_view(grid: Grid, frame: PlaybackFrame, data: FrameData) -> BoardView:
    placed = {cell for cell, _ in data.placements}
    removed = dict(data.eliminations)
    active = (
        frame.active_assumption.cell if frame.active_assumption is not None else None
    )
    focus = data.contradiction_context or data.contradiction_cells
    if not focus and data.context in UNITS:
        focus = data.context
    groups = (
        (set(data.context), (*PRIMARY_LIGHT, 42)),
        (set(data.contradiction_context), (*RED, 35)),
        (set(data.evidence), (*ACCENT_YELLOW, 70)),
        (removed, (*RED, 65)),
        (placed, (*ACCENT, 70)),
        (set(data.contradiction_cells), (*RED, 80)),
    )

    def cell_view(row: int, column: int) -> CellView:
        value = data.values[row][column]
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
            color = PRIMARY_DARK
            if cell == active:
                color = ORANGE
            elif grid[row][column]:
                color = BLACK
            elif cell in placed:
                color = ACCENT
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
        background = WHITE
        if cell in placed and cell != active:
            background = (210, 250, 166)
            highlights = []
        elif (
            cell in focus
            and not frame.contradiction
            and cell not in removed
            and cell != active
            and cell not in data.evidence
        ):
            background = (236, 249, 223)
            highlights = []
        return CellView(
            background=background,
            marks=marks,
            highlights=tuple(highlights),
            outline=ORANGE if cell == active else ACCENT if cell in placed else None,
        )

    cells = tuple(tuple(cell_view(r, c) for r, c in row) for row in ROWS)
    return BoardView(frame.snapshot, cells, REGIONS, focus, bool(frame.contradiction))


def describe(
    frame: PlaybackFrame, result: SolveResult, data: FrameData
) -> PlaybackDetails:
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
    details = describe_frame(
        frame,
        result,
        data,
        decision=decision,
        probe_description=PROBE_DESCRIPTION,
        effects=(("확정 칸", placed), ("후보 제거", eliminated)),
    )
    if frame.kind is not FrameKind.DEDUCTION:
        return details
    if len(placed) == 1:
        assignment = frame.deduction.assignments[0]
        (r, c), digit = assignment.cell, assignment.value
        ends_in_consonant = digit in (1, 3, 6, 7, 8)
        target = cell_name(assignment.cell)
        if data.context in UNITS:
            unit = _unit_name(UNITS.index(data.context))
            target = unit
            if frame.deduction.technique is Technique.HIDDEN_SINGLE:
                subject = "이" if ends_in_consonant else "가"
                position = (
                    "첫",
                    "두",
                    "세",
                    "네",
                    "다섯",
                    "여섯",
                    "일곱",
                    "여덟",
                    "아홉",
                )[data.context.index(assignment.cell)]
                details = replace(
                    details,
                    reason=f"{unit}에서 {digit}{subject} 후보로 남은 칸은\n{position} 번째 칸({cell_name(assignment.cell)})뿐이에요.",
                )
        change = None
        if frame.before is not None:
            candidates = frame.before[1][r][c]
            if digit in candidates:
                change = CandidateChange(assignment.cell, candidates, digit)
        particle = "을" if ends_in_consonant else "를"
        return replace(
            details, headline=f"{target}에서 {digit}{particle} 확정해요", change=change
        )
    if placed:
        return replace(details, headline=f"{len(placed)}칸을 확정해요")
    return replace(details, headline=f"{len(eliminated)}칸에서 후보를 지워요")
