from dataclasses import replace

import pygame
import pytest

from puzzle_common.board import draw_board
from puzzle_common.layout import get_board_layout
from puzzle_common.ui_style import WHITE, get_fonts
from puzzle_common.view import BoardView, CellMark, CellView


def test_renderer_rejects_mismatched_layout():
    cell = CellView()
    with pytest.raises(ValueError):
        draw_board(
            pygame.Surface((600, 600)),
            get_board_layout(9),
            BoardView(None, ((cell,),), ((0,),)),
            get_fonts(),
        )


def test_renderer_fits_long_labels_before_allocating_a_text_surface():
    font = get_fonts().number

    class BoundedFont:
        size = font.size
        get_height = font.get_height

        @staticmethod
        def render(text, antialias, color):
            assert len(text) < 100
            return font.render(text, antialias, color)

    layout = get_board_layout(1)
    view = BoardView(None, ((CellView(marks=(CellMark(text="A" * 10000),)),),), ((0,),))
    draw_board(
        pygame.Surface(layout.window_size),
        layout,
        view,
        replace(get_fonts(), number=BoundedFont()),
    )


def test_two_digit_region_label_remains_visible_on_a_26_cell_board():
    size = 26
    layout = get_board_layout(size)
    cell = CellView(marks=(CellMark(text="10"),))
    view = BoardView(
        None,
        tuple((cell,) * size for _ in range(size)),
        tuple((0,) * size for _ in range(size)),
    )
    surface = pygame.Surface(layout.window_size)

    draw_board(surface, layout, view, get_fonts())

    interior = layout.cell_rect((10, 10)).inflate(-4, -4)
    assert any(
        surface.get_at((x, y))[:3] != cell.background
        for x in range(interior.left, interior.right)
        for y in range(interior.top, interior.bottom)
    )


def test_sudoku_focus_highlights_peers_and_matching_digits_without_changing_input():
    from sudoku.definition import DEFINITION

    layout = get_board_layout(9)
    surface = pygame.Surface(layout.window_size)
    grid = DEFINITION.presets["쉬움"]
    view = DEFINITION.editor_view(grid)
    draw_board(surface, layout, view, get_fonts(), (0, 0))

    def background(row, col):
        rect = layout.cell_rect((row, col))
        return surface.get_at((rect.left + 8, rect.top + 8))[:3]

    assert background(0, 4) == background(4, 0) == background(1, 1) != WHITE
    assert background(3, 3) == WHITE
    assert background(6, 2) not in (WHITE, background(1, 1))
    draw_board(surface, layout, view, get_fonts())
    assert background(6, 2) == background(1, 1) == WHITE
