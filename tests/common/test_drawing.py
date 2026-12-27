import pytest


@pytest.mark.parametrize("cell, expected", [((0, 0), "R1C1"), ((25, 8), "R26C9")])
def test_shared_cell_labels_use_one_based_coordinates(cell, expected):
    from puzzle_common.coordinates import cell_name

    assert cell_name(cell) == expected
