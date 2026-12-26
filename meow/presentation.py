"""Board views and playback explanations for meow."""

from dataclasses import replace

from puzzle_common.board import region_palette
from puzzle_common.coordinates import cell_name
from puzzle_common.engine import LogicStatus, SolveResult
from puzzle_common.presentation import FrameKind, PlaybackFrame, describe_frame
from puzzle_common.ui_style import ACCENT, BLACK, GRAY, ORANGE, RED
from puzzle_common.view import (
    BoardView,
    CellMark,
    CellView,
    FrameData,
    Grid,
    PlaybackDetails,
)

from .model import Cell, normalize_draft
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
    issue = (
        snapshot.contradiction()
        if frame.kind in (FrameKind.LOGIC_END, FrameKind.PROBE_END)
        and frame.status is LogicStatus.CONTRADICTION
        else None
    )
    return FrameData(
        source=snapshot,
        values=tuple(
            tuple(int(status is CellState.CAT) for status in row)
            for row in snapshot.status_grid
        ),
        excluded=frozenset(
            (r, c)
            for r, row in enumerate(snapshot.status_grid)
            for c, status in enumerate(row)
            if status is CellState.EXCLUDED
        ),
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
        blocked_unit=issue.blocked_unit if issue else "",
        contradiction_context=issue.cells if issue else (),
        region_labels=tuple(
            puzzle.region_labels[ref.index]
            for ref in deduction.evidence_units
            if ref.kind is UnitKind.REGION
        )
        if deduction
        else (),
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
    for decision in frame.candidates:
        frame.snapshot.puzzle.validate_cell(decision)
    if frame.assumption is not None:
        frame.snapshot.puzzle.validate_cell(frame.assumption)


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


def frame_view(grid: Grid, frame: PlaybackFrame, data: FrameData) -> BoardView:
    palette = region_palette(frame.snapshot.puzzle.region_labels)
    placed = {cell for cell, _ in data.placements}
    removed = {cell for cell, _ in data.eliminations}
    finished = frame.kind is FrameKind.FINAL and frame.snapshot.is_solved()
    active = frame.active_assumption
    focus = data.contradiction_context
    if data.blocked_unit:
        removed.update(focus)
    elif frame.deduction and len(frame.deduction.evidence_units) == 1:
        ref = frame.deduction.evidence_units[0]
        puzzle = frame.snapshot.puzzle
        focus = {
            UnitKind.ROW: puzzle.rows,
            UnitKind.COLUMN: puzzle.cols,
            UnitKind.REGION: puzzle.regions,
        }[ref.kind][ref.index]

    def cell_view(cell: Cell) -> CellView:
        r, c = cell
        status = frame.snapshot.status_grid[r][c]
        marks = ()
        if status is CellState.CAT:
            color = ACCENT if cell in placed else (30, 38, 68)
            marks = (
                CellMark(
                    kind="cat", text="1", color=ORANGE if cell == active else color
                ),
            )
        elif status is CellState.EXCLUDED and not finished:
            marks = (CellMark(kind="cross", color=RED if cell in removed else GRAY),)
        return CellView(
            background=palette[grid[r][c]],
            marks=marks,
            outline=ORANGE if cell == active else None,
        )

    cells = tuple(
        tuple(cell_view(cell) for cell in row) for row in frame.snapshot.puzzle.rows
    )
    return BoardView(frame.snapshot, cells, grid, focus, bool(data.blocked_unit))


def describe(
    frame: PlaybackFrame, result: SolveResult, data: FrameData
) -> PlaybackDetails:
    placed = tuple(f"{cell_name(cell)} = 고양이" for cell, _ in data.placements)
    excluded = tuple(f"{cell_name(cell)} = X" for cell, _ in data.eliminations)
    decision = (
        f"{cell_name(frame.assumption)} = 고양이"
        if frame.assumption is not None
        else ""
    )
    palette = (
        region_palette(frame.snapshot.puzzle.region_labels)
        if data.region_labels
        else {}
    )
    details = describe_frame(
        frame,
        result,
        data,
        decision=decision,
        probe_description=PROBE_DESCRIPTION,
        effects=(("고양이 확정", placed), ("X 기입", excluded)),
        region_colors=tuple(palette[label] for label in data.region_labels),
    )
    blocked = data.blocked_unit
    if blocked:
        reason = f"{blocked}에는 고양이가 한 마리 있어야 해요."
        if frame.active_assumption is not None:
            reason += (
                f"\n따라서 {cell_name(frame.active_assumption)}에는 놓을 수 없어요."
            )
        return replace(
            details,
            headline=f"{blocked}에 자리가 없어요",
            blocked_unit=blocked,
            reason=reason,
        )
    if frame.kind is FrameKind.DEDUCTION:
        if len(placed) == 1:
            headline = f"{cell_name(data.placements[0][0])}에 고양이를 놓아요"
        elif placed:
            headline = f"고양이 {len(placed)}마리를 놓아요"
        else:
            headline = f"{len(excluded)}칸을 제외해요"
        return replace(details, headline=headline)
    return details
