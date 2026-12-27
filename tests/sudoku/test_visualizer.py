from dataclasses import replace
from unittest.mock import Mock

import pygame
import pytest
from sample_puzzles import UNIQUE_GRID, UNIQUE_SOLUTION

from puzzle_common.playback import PlaybackScreen
from puzzle_common.presentation import FrameKind
from sudoku.board import Puzzle
from sudoku.definition import DEFINITION, load_puzzle_catalog
from sudoku.solve_types import Assignment
from sudoku.solver import solve as solve_sudoku


@pytest.fixture(autouse=True)
def pygame_display() -> None:
    pygame.init()
    yield
    pygame.display.quit()


def test_presentation_keeps_assumption_reason_and_structured_effects() -> None:
    puzzle = Puzzle(load_puzzle_catalog()["극한"])
    visualizer = PlaybackScreen(DEFINITION, puzzle.grid, solve_sudoku(puzzle))
    visualizer.current_step_index = next(
        index
        for index, frame in enumerate(visualizer.frames)
        if frame.deduction is not None
        and Assignment((1, 6), 5) in frame.deduction.assignments
        and frame.active_assumption == Assignment((1, 2), 1)
    )

    details = visualizer._presentation(visualizer.current_frame)

    assert details.title == "논리 기법"
    assert details.reason == "표시된 칸에 가능한 후보가 하나뿐입니다."
    assert details.effects == (("확정 칸 · 1", ("R2C7 = 5",)),)
    assert details.assumption == "R2C3 = 1"
    assert details.technique == "Naked Single"
    visualizer.draw()


def test_multiple_solution_shows_assumptions_and_last_digit() -> None:
    grid = [list(row) for row in UNIQUE_SOLUTION]
    for row, col in ((0, 3), (0, 4), (3, 3), (3, 4)):
        grid[row][col] = 0
    puzzle = Puzzle(grid)
    visualizer = PlaybackScreen(DEFINITION, puzzle.grid, solve_sudoku(puzzle))

    assert "복수해" in visualizer._status_badge()[0]
    visualizer.current_step_index = next(
        index
        for index, step in enumerate(visualizer.frames)
        if step.deduction is not None
        and all(value for row in step.snapshot[0] for value in row)
    )
    details = visualizer._presentation(visualizer.current_frame)
    assert details.technique == "Last Digit"
    visualizer.draw()

    for kind in (FrameKind.PROBE_START, FrameKind.DEDUCTION):
        step = next(
            frame
            for frame in visualizer.frames
            if frame.kind is kind and frame.active_assumption is not None
        )
        details = visualizer._presentation(step)
        assert details.reason
        assert details.assumption


def test_restore_explains_the_failed_attempt_without_orange_highlighting() -> None:
    puzzle = Puzzle(load_puzzle_catalog()["극한"])
    visualizer = PlaybackScreen(DEFINITION, puzzle.grid, solve_sudoku(puzzle))
    frame = next(
        frame for frame in visualizer.frames if frame.kind is FrameKind.RESTORE
    )

    details = visualizer._presentation(frame)
    assert frame.assumption is not None
    assert frame.active_assumption is None
    assert details.title == "원래 상태 복원"
    assert "원래 상태" in details.reason
    assert details.assumption == ""

    visualizer._draw_board(frame)
    with_decision = pygame.image.tobytes(visualizer.screen, "RGB")
    visualizer._draw_board(replace(frame, assumption=None))
    assert pygame.image.tobytes(visualizer.screen, "RGB") == with_decision


def test_refutation_marks_the_rejected_candidate() -> None:
    puzzle = Puzzle(load_puzzle_catalog()["전문가"])
    visualizer = PlaybackScreen(DEFINITION, puzzle.grid, solve_sudoku(puzzle))
    frame = next(
        frame for frame in visualizer.frames if frame.kind is FrameKind.REFUTATION
    )
    details = visualizer._presentation(frame)

    assert frame.assumption is not None
    assert frame.active_assumption is None
    assert details.title == "귀류 결론"
    assert details.assumption == ""
    visualizer._draw_board(frame)

    view = DEFINITION.frame_view(puzzle.grid, frame)
    row, column = frame.assumption.cell
    cell = view.cells[row][column]
    assert cell.highlights
    assert cell.outline is None


def test_long_reason_preserves_effects_and_active_assumption(monkeypatch):
    puzzle = Puzzle(UNIQUE_GRID)
    result = solve_sudoku(puzzle)
    visualizer = PlaybackScreen(DEFINITION, puzzle.grid, result)
    details = replace(
        DEFINITION.describe(visualizer.current_frame, result),
        reason="표시된 칸에 가능한 후보가 하나뿐입니다. " * 100,
        effects=(("후보 제거 · 1", ("R1C3: 5",)),),
        assumption="R1C3 = 1",
    )
    monkeypatch.setattr(visualizer, "_presentation", lambda frame: details)
    body = Mock(wraps=visualizer.fonts.body)
    visualizer.fonts = replace(visualizer.fonts, body=body)

    visualizer.draw()

    rendered = [call.args[0] for call in body.render.call_args_list]
    assert "…" not in rendered
    assert any(details.assumption in text for text in rendered)
    visualizer._scroll_details(10_000)
    body.render.reset_mock()

    visualizer.draw()

    rendered = [call.args[0] for call in body.render.call_args_list]
    assert "R1C3: 5" in rendered
    assert any(details.assumption in text for text in rendered)


def test_hidden_single_uses_original_candidates_when_seeking_backwards():
    grid = DEFINITION.presets["극한"]
    player = PlaybackScreen(DEFINITION, grid, DEFINITION.solve(grid))
    player._set_index(player.frame_count - 1)
    player._set_index(2)
    player.draw()
    frame = player.current_frame
    view = DEFINITION.frame_view(grid, frame)
    details = player._presentation(frame)
    assert view.focus == tuple((6, i) for i in range(9))
    assert not view.conflict
    assert details.change.cell == (6, 0)
    assert details.change.candidates == {1, 3, 4, 8}
    assert details.change.value == 8
    assert "7행" in details.headline and "R7C1" in details.reason
    # The preceding wave assigns six cells, so one illustration would mislead.
    assert player._presentation(player.frames[1]).change is None
