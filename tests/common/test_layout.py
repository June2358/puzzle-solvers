import pytest

from puzzle_common.layout import get_board_layout


@pytest.mark.parametrize("size", (0, -1, 541))
def test_invalid_layout_size_is_rejected(size):
    with pytest.raises(ValueError):
        get_board_layout(size)


@pytest.mark.parametrize("size", (True, 9.0, "9"))
def test_layout_size_must_be_an_integer(size):
    with pytest.raises(TypeError):
        get_board_layout(size)


@pytest.mark.parametrize("size", (1, 8, 9, 26))
def test_board_clicks_match_cells_and_exclude_outer_edges(size):
    layout = get_board_layout(size)
    first = layout.board_rect.topleft
    cell = (size - 1, size - 1)
    rect = layout.cell_rect(cell)

    assert layout.cell_at(first) == (0, 0)
    assert layout.cell_at(rect.center) == cell
    assert layout.cell_at((rect.right - 1, rect.bottom - 1)) == cell
    for position in (
        (first[0] - 1, first[1]),
        (first[0], first[1] - 1),
        (rect.right, rect.bottom - 1),
        (rect.right - 1, rect.bottom),
    ):
        assert layout.cell_at(position) is None
