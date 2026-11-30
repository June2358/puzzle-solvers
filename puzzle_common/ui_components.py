from __future__ import annotations

import pygame

from .ui_style import BLACK, BORDER, LIGHT_GRAY, WHITE, Color


def draw_panel(screen: pygame.Surface, rect: pygame.Rect) -> None:
    pygame.draw.rect(screen, LIGHT_GRAY, rect.move(0, 4), border_radius=14)
    pygame.draw.rect(screen, WHITE, rect, border_radius=14)
    pygame.draw.rect(screen, BORDER, rect, width=1, border_radius=14)


def _shade(color: Color, amount: int) -> Color:
    r, g, b = color
    return (
        max(0, min(255, r + amount)),
        max(0, min(255, g + amount)),
        max(0, min(255, b + amount)),
    )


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
    ) -> None:
        self.rect = pygame.Rect(rect)
        self.text = text
        self.base_color = color
        self.font = font
        self.text_color = text_color
        self.hover_color = hover_color
        self.border_color = border_color
        self._shadow = pygame.Surface(self.rect.size, pygame.SRCALPHA)
        pygame.draw.rect(
            self._shadow, (*BLACK, 24), self._shadow.get_rect(), border_radius=10
        )

    def is_clicked(self, mouse_pos: tuple[int, int]) -> bool:
        return self.rect.collidepoint(mouse_pos)

    def draw(self, screen: pygame.Surface) -> None:
        fill = self.base_color
        if self.is_clicked(pygame.mouse.get_pos()):
            fill = self.hover_color or _shade(fill, 12)

        outline = self.border_color or _shade(self.base_color, -22)
        screen.blit(self._shadow, self.rect.move(2, 2))
        pygame.draw.rect(screen, fill, self.rect, border_radius=10)
        pygame.draw.rect(screen, outline, self.rect, width=1, border_radius=10)

        label = self.font.render(self.text, True, self.text_color)
        screen.blit(label, label.get_rect(center=self.rect.center))
