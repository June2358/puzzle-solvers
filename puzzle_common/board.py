"""The single renderer for immutable puzzle board projections."""

import colorsys
from functools import cache, lru_cache

import pygame

from .layout import BoardLayout
from .ui_style import (
    ACCENT,
    BLACK,
    GRAY,
    GRID_LINE,
    GRID_REGION_LINE,
    WHITE,
    Color,
    Fonts,
    draw_grid_lines,
)
from .view import BoardView, Cell


@cache
def region_palette(labels: tuple[str, ...]) -> dict[str, Color]:
    """Return stable, distinct pastel colors for an arbitrary region count."""

    palette: dict[str, Color] = {}
    for index, label in enumerate(labels):
        hue = ((index * 137.508) + 8.0) % 360.0
        saturation = 0.25 + (index % 3) * 0.035
        value = 0.97 - (index % 2) * 0.025
        red, green, blue = colorsys.hsv_to_rgb(hue / 360.0, saturation, value)
        palette[label] = (
            round(red * 255),
            round(green * 255),
            round(blue * 255),
        )
    return palette


@lru_cache(maxsize=64)
def _cat_icon(size: int, color: Color) -> pygame.Surface:
    """Draw once at high resolution so ears and facial features stay smooth."""
    icon = pygame.Surface((320, 320), pygame.SRCALPHA)
    for side in (-1, 1):
        pygame.draw.polygon(
            icon,
            color,
            [
                (160 + side * x, y)
                for x, y in ((44, 95), (96, 51), (104, 51), (109, 140))
            ],
        )
        pygame.draw.circle(icon, color, (160 + side * 100, 56), 5)
    pygame.draw.ellipse(icon, color, (44, 83, 232, 181))
    for side in (-1, 1):
        pygame.draw.ellipse(icon, WHITE, (149 + side * 50, 150, 22, 35))
        if size >= 32:
            pygame.draw.circle(icon, (252, 153, 159), (160 + side * 80, 198), 10)
    pygame.draw.polygon(icon, (255, 187, 197), [(147, 187), (173, 187), (160, 201)])
    if size >= 32:
        pygame.draw.lines(
            icon,
            WHITE,
            False,
            [(136, 204), (146, 210), (160, 202), (174, 210), (184, 204)],
            6,
        )
    return pygame.transform.smoothscale(icon, (size, size))


def draw_cat(screen: pygame.Surface, rect: pygame.Rect, color: Color) -> None:
    size = min(100, rect.width, rect.height)
    icon = _cat_icon(size, color)
    screen.blit(icon, icon.get_rect(center=rect.center))


def draw_cross(screen: pygame.Surface, rect: pygame.Rect, color: Color) -> None:
    old = color == GRAY
    half = max(2, round(rect.width * (0.105 if old else 0.17)))
    x, y = rect.center
    width = 1 if rect.width < 30 else 2 if old else 3
    for sign in (1, -1):
        pygame.draw.line(
            screen,
            color,
            (x - half, y + sign * half),
            (x + half, y - sign * half),
            width,
        )


def candidate_center(rect: pygame.Rect, slot: int) -> tuple[int, int]:
    row, col = divmod(slot, 3)
    stride = (rect.width - 6) // 3
    return rect.centerx + (col - 1) * stride, rect.centery + (row - 1) * stride


def _fit_text(text: str, font: pygame.font.Font, width: int) -> str:
    if len(text) == 1 or font.size(text)[0] <= width:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if font.size(text[:middle] + "…")[0] <= width:
            low = middle
        else:
            high = middle - 1
    return text[:low] + "…" if low else ""


def draw_board(
    screen: pygame.Surface,
    layout: BoardLayout,
    view: BoardView,
    fonts: Fonts,
    selected_cell: Cell | None = None,
) -> None:
    """Draw cells, fixed marks, highlights and boundaries from display data."""
    if selected_cell is not None and not all(
        0 <= index < view.size for index in selected_cell
    ):
        raise ValueError("선택한 셀이 보드 밖에 있습니다.")
    if layout.board_rect.size != (view.size * layout.cell_size,) * 2:
        raise ValueError("보드 표시와 레이아웃 크기가 일치해야 합니다.")
    for row_index, row in enumerate(view.cells):
        for column, cell in enumerate(row):
            rect = layout.cell_rect((row_index, column))
            background = cell.background
            if selected_cell is not None and background == WHITE:
                sr, sc = selected_cell
                if (
                    row_index == sr
                    or column == sc
                    or view.regions[row_index][column] == view.regions[sr][sc]
                ):
                    background = (237, 234, 255)
                if cell.marks and cell.marks == view.cells[sr][sc].marks:
                    background = (216, 208, 255)
                if (row_index, column) == selected_cell:
                    background = (202, 191, 255)
            pygame.draw.rect(screen, background, rect)
            for color in cell.highlights:
                overlay = pygame.Surface(rect.size, pygame.SRCALPHA)
                overlay.fill(color)
                screen.blit(overlay, rect.topleft)
            for mark in cell.marks:
                if mark.slot is not None:
                    x, y = candidate_center(rect, mark.slot)
                    digit = fonts.candidate.render(mark.text, True, mark.color)
                    screen.blit(digit, digit.get_rect(center=(x, y)))
                    if mark.struck:
                        half = min(5, rect.width // 6 - 1)
                        pygame.draw.line(
                            screen, mark.color, (x - half, y), (x + half, y), 2
                        )
                    continue
                if mark.kind == "cat":
                    draw_cat(screen, rect, mark.color)
                elif mark.kind == "cross":
                    draw_cross(screen, rect, mark.color)
                elif mark.text:
                    font = (
                        fonts.candidate
                        if fonts.number.get_height() > rect.height - 4
                        else fonts.number
                    )
                    text = _fit_text(mark.text, font, max(1, rect.width - 5))
                    if not font.size(text)[0]:
                        continue
                    rendered = font.render(text, True, mark.color)
                    width, height = rendered.get_size()
                    scale = min(
                        1,
                        max(1, rect.width - 5) / max(1, width),
                        max(1, rect.height - 4) / max(1, height),
                    )
                    if scale < 1:
                        rendered = pygame.transform.smoothscale(
                            rendered,
                            (
                                max(1, round(width * scale)),
                                max(1, round(height * scale)),
                            ),
                        )
                    screen.blit(rendered, rendered.get_rect(center=rect.center))
            if cell.outline is not None:
                pygame.draw.rect(screen, cell.outline, rect.inflate(-4, -4), width=3)
    draw_boundaries(screen, layout.board_rect, view)
    if view.focus:
        _draw_focus(screen, layout, view)
    if selected_cell is not None:
        rect = layout.cell_rect(selected_cell).inflate(-4, -4)
        pygame.draw.rect(screen, WHITE, rect, 3, border_radius=4)
        pygame.draw.rect(screen, BLACK, rect, 2, border_radius=4)


def draw_boundaries(
    screen: pygame.Surface,
    board: pygame.Rect,
    view: BoardView,
    *,
    width: int | None = None,
) -> None:
    cell_size = board.width // view.size
    draw_grid_lines(
        screen,
        board.topleft,
        cell_size,
        view.size,
        color=GRID_LINE,
        width=1,
    )
    width = width or max(2, min(4, cell_size // 12))
    for row, regions in enumerate(view.regions):
        for column, region in enumerate(regions):
            rect = pygame.Rect(
                board.x + column * cell_size,
                board.y + row * cell_size,
                cell_size,
                cell_size,
            )
            if column == 0 or regions[column - 1] != region:
                pygame.draw.line(
                    screen, GRID_REGION_LINE, rect.topleft, rect.bottomleft, width
                )
            if row == 0 or view.regions[row - 1][column] != region:
                pygame.draw.line(
                    screen, GRID_REGION_LINE, rect.topleft, rect.topright, width
                )
    pygame.draw.line(screen, GRID_REGION_LINE, board.topright, board.bottomright, width)
    pygame.draw.line(
        screen, GRID_REGION_LINE, board.bottomleft, board.bottomright, width
    )


def _draw_focus(screen: pygame.Surface, layout: BoardLayout, view: BoardView) -> None:
    """Trace just the perimeter, preserving the original region colors."""
    cells = set(view.focus)
    color = (178, 43, 56) if view.conflict else ACCENT
    width = 2 if layout.cell_size < 46 else 3
    for row, col in cells:
        box = layout.cell_rect((row, col))
        if (row - 1, col) not in cells:
            pygame.draw.line(screen, color, box.topleft, box.topright, width)
        if (row + 1, col) not in cells:
            pygame.draw.line(screen, color, box.bottomleft, box.bottomright, width)
        if (row, col - 1) not in cells:
            pygame.draw.line(screen, color, box.topleft, box.bottomleft, width)
        if (row, col + 1) not in cells:
            pygame.draw.line(screen, color, box.topright, box.bottomright, width)
