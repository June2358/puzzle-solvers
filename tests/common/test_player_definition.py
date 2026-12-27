from dataclasses import replace

import pygame
import pytest

from meow.definition import DEFINITION
from puzzle_common.playback import PlaybackScreen


def test_player_rejects_display_data_from_another_puzzle():
    def foreign_board(grid, frame, data):
        return replace(DEFINITION.build_board(grid, frame, data), source=object())

    definition = replace(DEFINITION, build_board=foreign_board)
    grid = (("A",),)
    pygame.init()
    try:
        player = PlaybackScreen(definition, grid, definition.solve(grid))
        with pytest.raises(ValueError, match="문제"):
            player.draw()
    finally:
        pygame.quit()
