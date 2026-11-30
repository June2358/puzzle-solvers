"""Board views and playback explanations for meow."""

from puzzle_common.board import region_palette
from puzzle_common.coordinates import cell_name
from puzzle_common.engine import LogicStatus, SolveResult
from puzzle_common.presentation import FrameKind, PlaybackFrame, describe_frame
from puzzle_common.ui_style import ACCENT, BLACK, GRAY, ORANGE, PRIMARY_DARK, RED, WHITE
from puzzle_common.view import (
    BoardView,
    CellMark,
    CellView,
    FrameData,
    Grid,
    PlaybackDetails,
)

from .model import normalize_draft
from .solve_types import SOLVER_ALGORITHM_LABELS, TECHNIQUE_LABELS, Deduction, UnitKind
from .state import CellState, LogicSnapshot

PROBE_DESCRIPTION = (
    "가정 직후 다른 미완성 단위에서 새 고양이가 즉시 확정되는 후보를 "
    "새 고양이 수, 새 2후보 단위 수, 좌표 순으로 선택합니다."
)


def frame_data(grid: Grid, frame: PlaybackFrame) -> FrameData:
    snapshot = frame.snapshot
    puzzle = snapshot.puzzle
    deduction = frame.deduction
    if deduction is not None:
        region_indices = tuple(
            dict.fromkeys(
                ref.index
                for ref in deduction.evidence_units
                if ref.kind is UnitKind.REGION
            )
        )
    elif frame.kind in (FrameKind.LOGIC_END, FrameKind.PROBE_END) and (
        frame.status is LogicStatus.CONTRADICTION
    ):
        region_indices = tuple(
            index
            for index, region in enumerate(puzzle.regions)
            if not snapshot.cats_in(region) and not snapshot.candidates_for(region)
        )
    else:
        region_indices = ()
    return FrameData(
        source=snapshot,
        values=tuple(
            tuple(int(status is CellState.CAT) for status in row)
            for row in snapshot.status_grid
        ),
        excluded=frozenset(cell for cell in puzzle.cells if snapshot.is_excluded(cell)),
        placements=tuple((cell, None) for cell in deduction.placements)
        if deduction
        else (),
        eliminations=tuple((cell, ()) for cell in deduction.exclusions)
        if deduction
        else (),
        evidence=deduction.evidence_cells if deduction else (),
        decision=(frame.assumption, None) if frame.assumption is not None else None,
        technique=SOLVER_ALGORITHM_LABELS[deduction.algorithm] if deduction else "",
        reason=(
            deduction.explanation
            or f"{TECHNIQUE_LABELS[deduction.technique]}을 적용했습니다."
        )
        if deduction
        else "",
        contradiction=frame.contradiction or "",
        region_labels=tuple(puzzle.region_labels[index] for index in region_indices),
    )


def validate_frame(grid: Grid, frame: PlaybackFrame) -> None:
    if not isinstance(frame.snapshot, LogicSnapshot):
        raise TypeError("MEOW 정의는 MEOW 상태를 받아야 합니다.")
    if frame.snapshot.puzzle.region_grid != grid:
        raise ValueError("풀이 결과가 전달된 문제에서 생성되지 않았습니다.")
    if (
        frame.deduction is not None
        and not isinstance(frame.deduction, Deduction)
        or frame.contradiction is not None
        and not isinstance(frame.contradiction, str)
    ):
        raise TypeError("MEOW 추론과 모순 설명이 필요합니다.")
    for decision in (
        *frame.candidates,
        *((frame.assumption,) if frame.assumption is not None else ()),
    ):
        frame.snapshot.puzzle.validate_cell(decision)


def _palette(grid: Grid):
    labels = tuple(
        dict.fromkeys(label for row in grid for label in row if label is not None)
    )
    return region_palette(labels)


def editor_view(grid: Grid) -> BoardView:
    grid = normalize_draft(grid)
    palette = _palette(grid)
    cells = tuple(
        tuple(
            CellView(
                background=palette[label], marks=(CellMark(text=label, color=BLACK),)
            )
            if label is not None
            else CellView()
            for label in row
        )
        for row in grid
    )
    return BoardView(grid, cells, grid)


def frame_view(grid: Grid, frame: PlaybackFrame) -> BoardView:
    data = frame_data(grid, frame)
    palette = _palette(grid)
    placed = {cell for cell, _ in data.placements}
    removed = {cell for cell, _ in data.eliminations}
    active = frame.active_assumption
    rows = []
    for row, values in enumerate(data.values):
        cells = []
        for column, value in enumerate(values):
            cell = (row, column)
            marks = ()
            if value:
                color = (
                    ORANGE
                    if cell == active
                    else ACCENT
                    if cell in placed
                    else PRIMARY_DARK
                )
                marks = (CellMark(kind="cat", text=str(value), color=color),)
            elif cell in data.excluded:
                marks = (
                    CellMark(kind="cross", color=RED if cell in removed else GRAY),
                )
            cells.append(
                CellView(
                    background=palette.get(grid[row][column], WHITE),
                    marks=marks,
                    outline=ORANGE if cell == active else None,
                )
            )
        rows.append(tuple(cells))
    return BoardView(data.source, tuple(rows), grid)


def describe(grid: Grid, frame: PlaybackFrame, result: SolveResult) -> PlaybackDetails:
    data = frame_data(grid, frame)
    placed = tuple(f"{cell_name(cell)} = 고양이" for cell, _ in data.placements)
    excluded = tuple(f"{cell_name(cell)} = X" for cell, _ in data.eliminations)
    decision = (
        f"{cell_name(frame.assumption)} = 고양이"
        if frame.assumption is not None
        else ""
    )
    palette = _palette(grid) if data.region_labels else {}
    return describe_frame(
        frame,
        result,
        data,
        decision=decision,
        probe_description=PROBE_DESCRIPTION,
        effects=(("고양이 확정", placed), ("X 기입", excluded)),
        region_colors=tuple(palette[label] for label in data.region_labels),
    )
