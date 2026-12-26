from __future__ import annotations

import pygame

from .layout import BoardLayout
from .ui_style import (
    APP_BACKGROUND,
    BLACK,
    CONTROL,
    CONTROL_HOVER,
    EDGE,
    LILAC,
    LIME,
    MUTED,
    PANEL,
    WHITE,
    Color,
    Fonts,
)


def draw_panel(screen: pygame.Surface, rect: pygame.Rect) -> None:
    pygame.draw.rect(screen, PANEL, rect, border_radius=14)
    pygame.draw.rect(screen, CONTROL, rect, width=1, border_radius=14)


def _shade(color: Color, amount: int) -> Color:
    return tuple(max(0, min(255, c + amount)) for c in color)


class Button:
    def __init__(
        self,
        rect: pygame.Rect,
        text: str,
        color: Color,
        font: pygame.font.Font,
        *,
        text_color: Color = WHITE,
        hover_color: Color | None = None,
        border_color: Color | None = None,
        icon: str = "",
    ) -> None:
        self.rect = pygame.Rect(rect)
        self.text = text
        self.base_color = color
        self.font = font
        self.text_color = text_color
        self.hover_color = hover_color
        self.border_color = border_color
        self.enabled = True
        self.icon = icon

    @classmethod
    def secondary(cls, rect: pygame.Rect, text: str, font: pygame.font.Font) -> Button:
        return cls(
            rect, text, CONTROL, font, hover_color=CONTROL_HOVER, border_color=EDGE
        )

    def is_clicked(self, mouse_pos: tuple[int, int]) -> bool:
        return self.enabled and self.rect.collidepoint(mouse_pos)

    def draw(
        self,
        screen: pygame.Surface,
        *,
        selected: bool = False,
        swatch: Color | None = None,
        quiet: bool = False,
    ) -> None:
        fill = self.base_color
        ink = self.text_color
        outline = self.border_color or self.base_color
        if quiet:
            fill, outline = PANEL, PANEL
            ink = LILAC
        hovered = self.is_clicked(pygame.mouse.get_pos())
        if hovered:
            fill = self.hover_color or _shade(fill, 12)
        if selected:
            fill, ink, outline = LILAC, BLACK, LILAC
        if swatch is not None:
            fill, ink = swatch, BLACK
            if hovered:
                fill = _shade(fill, 10)
            outline = WHITE if selected else fill
        if hovered and pygame.display.get_init() and pygame.mouse.get_pressed()[0]:
            fill = _shade(fill, -22)
        if not self.enabled:
            fill, ink, outline = PANEL, MUTED, CONTROL
        pygame.draw.rect(screen, fill, self.rect, border_radius=9)
        pygame.draw.rect(
            screen, outline, self.rect, width=2 if selected else 1, border_radius=9
        )
        label = self.font.render(self.text, True, ink)
        if selected and swatch is not None:
            pygame.draw.rect(
                screen, BLACK, self.rect.inflate(-6, -6), 2, border_radius=6
            )
        cx, cy = self.rect.center
        if self.icon:
            direction = -1 if self.icon == "back" else 1
            x = cx + direction * (label.get_width() // 2 + 5)
            cx -= direction * 10
            if self.icon == "play":
                pygame.draw.polygon(
                    screen, ink, [(x - 4, cy - 6), (x + 5, cy), (x - 4, cy + 6)]
                )
            elif self.icon == "pause":
                for off in (-4, 2):
                    pygame.draw.rect(
                        screen, ink, (x + off, cy - 6, 3, 12), border_radius=1
                    )
            else:
                tail = x - 2 * direction
                tip = x + 3 * direction
                arrow = [(tail, cy - 5), (tip, cy), (tail, cy + 5)]
                pygame.draw.lines(screen, ink, False, arrow, 2)
        screen.blit(label, label.get_rect(center=(cx, cy)))


def draw_logo(screen: pygame.Surface, x: int, y: int, step: int) -> None:
    for i in range(9):
        color = LIME if i == 4 else LILAC if i % 2 else WHITE
        rect = (x + i % 3 * step, y + i // 3 * step, step - 2, step - 2)
        pygame.draw.rect(screen, color, rect, border_radius=2)


def header_action(screen: pygame.Surface, fonts: Fonts, text: str) -> Button:
    narrow = screen.get_width() < 640
    rect = pygame.Rect(0, 4 if narrow else 10, 114, 44)
    rect.right = screen.get_width() - (16 if narrow else 45)
    return Button(
        rect,
        text,
        PANEL,
        fonts.button,
        border_color=EDGE,
        hover_color=CONTROL_HOVER,
        icon="back",
    )


def draw_header(
    screen: pygame.Surface, fonts: Fonts, title: str, stage: str, action: Button
) -> None:
    compact = screen.get_width() < 640
    x = 16 if compact else 45
    draw_logo(screen, x, action.rect.centery - 11, 8)
    name = (fonts.heading if compact else fonts.title).render(title, True, WHITE)
    rect = name.get_rect(midleft=(x + 34, action.rect.centery))
    screen.blit(name, rect)
    if not compact:
        label = fonts.button.render(stage, True, LILAC)
        screen.blit(label, label.get_rect(midleft=(rect.right + 22, rect.centery)))
        divider = rect.right + 11
        pygame.draw.line(
            screen, EDGE, (divider, rect.y + 4), (divider, rect.bottom - 4)
        )
    action.draw(screen)


def draw_coordinates(
    screen: pygame.Surface,
    layout: BoardLayout,
    fonts: Fonts,
    focus: tuple[int | None, int | None],
    color: Color,
) -> None:
    """Always show the focused labels, skipping neighbors on dense boards."""
    board = layout.board_rect
    size = board.width // layout.cell_size
    for axis, prefix in enumerate("RC"):
        hot = focus[axis]
        previous = None
        selected = None
        for index in ([hot] if hot is not None else []) + [
            i for i in range(size) if i != hot
        ]:
            offset = (index * layout.cell_size) + layout.cell_size // 2
            pt = (
                (board.left - 17, board.top + offset)
                if axis == 0
                else (board.left + offset, board.top - 13)
            )
            glyph = fonts.info.render(
                f"{prefix}{index + 1}", True, BLACK if index == hot else MUTED
            )
            rect = glyph.get_rect(center=pt)
            if index == hot:
                selected = rect.inflate(6, 3).clamp(screen.get_rect())
                pygame.draw.rect(screen, color, selected, border_radius=5)
                rect.center = selected.center
            else:
                if (selected and selected.colliderect(rect)) or (
                    previous and previous.colliderect(rect)
                ):
                    continue
                previous = rect.inflate(6, 4)
                screen.fill(APP_BACKGROUND, rect)
            screen.blit(glyph, rect)
