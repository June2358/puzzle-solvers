from __future__ import annotations

from collections.abc import Iterable

import pygame

from .board import draw_board
from .engine import Outcome, SolveResult
from .layout import TOUCH_SIZE, get_board_layout
from .presentation import PlaybackFrame, build_frames
from .puzzle import PuzzleDefinition
from .runtime import next_frame
from .ui_components import Button, draw_panel
from .ui_style import (
    ACCENT,
    ACCENT_LIGHT,
    APP_BACKGROUND,
    BLACK,
    GRAY,
    LIGHT_GRAY,
    ORANGE,
    ORANGE_LIGHT,
    PRIMARY,
    PRIMARY_DARK,
    RED,
    RED_LIGHT,
    Color,
    configure_display,
    get_fonts,
    wrap_text,
)
from .view import Grid, PlaybackDetails

_HOLD_DELAY = 0.36
_HOLD_INTERVAL = 0.08
_AUTOPLAY_INTERVAL = 0.9

type _NavigationSource = tuple[str, int]


class PlaybackScreen:
    def __init__(
        self, definition: PuzzleDefinition, grid: Grid, result: SolveResult
    ) -> None:
        if not isinstance(result, SolveResult):
            raise TypeError("풀이 결과는 SolveResult여야 합니다.")
        self.definition = definition
        self.grid = grid
        self.result = result
        self._frames = build_frames(result)
        definition.validate_frames(grid, self._frames)

        self.current_step_index = 0
        self.running = True
        self.autoplay_enabled = False
        self.autoplay_timer = 0.0
        self.details_scroll = 0
        self.details_max_scroll = 0
        self.details_page_size = 1
        self._held_navigation_sources: dict[_NavigationSource, int] = {}
        self._repeat_remaining = _HOLD_DELAY
        self._timer_generation = 0
        self._refresh_layout()

    def _refresh_layout(self) -> bool:
        layout = get_board_layout(len(self.grid))
        if layout == getattr(self, "layout", None):
            return False
        self.layout = layout
        self.cell_size = layout.cell_size
        self.board_rect = layout.board_rect
        self.board_origin = self.board_rect.topleft
        self.panel_rect = layout.panel_rect
        self.screen = configure_display(
            layout.window_size, f"{self.definition.title} · 풀이 과정"
        )
        self.fonts = get_fonts(number_size=layout.number_font_size)
        self._init_buttons()
        return True

    def _init_buttons(self) -> None:
        panel = self.panel_rect
        x = panel.left + 16
        width = panel.width - 32
        height = TOUCH_SIZE if self.layout.stacked else 38
        edit_y = panel.bottom - 24 - height
        y = edit_y - 12 - height
        w = (width - 16) // 3

        def button(rect, text, color):
            return Button(pygame.Rect(rect), text, color, self.fonts.button)

        self.previous_button = button((x, y, w, height), "이전", PRIMARY)
        self.play_button = button((x + w + 8, y, w, height), "재생", ACCENT)
        self.next_button = button((x + 2 * (w + 8), y, w, height), "다음", PRIMARY)
        self.edit_button = button(
            (x, edit_y, width, height), "문제 입력으로 돌아가기", PRIMARY_DARK
        )
        arrow_x = panel.right - 24 - TOUCH_SIZE
        arrow_y = panel.top + 169
        self.scroll_down_button = button(
            (arrow_x, arrow_y, TOUCH_SIZE, TOUCH_SIZE), "↓", PRIMARY
        )
        self.scroll_up_button = button(
            (arrow_x - TOUCH_SIZE - 6, arrow_y, TOUCH_SIZE, TOUCH_SIZE), "↑", PRIMARY
        )
        self.details_rect = pygame.Rect(x + 2, arrow_y + TOUCH_SIZE + 6, width - 4, 1)

    @property
    def frames(self) -> tuple[PlaybackFrame, ...]:
        return self._frames

    @property
    def frame_count(self) -> int:
        return len(self._frames)

    @property
    def current_frame(self) -> PlaybackFrame:
        return self._frames[self.current_step_index]

    @property
    def outcome(self) -> Outcome:
        return self.result.outcome

    def _draw_board(self, frame: PlaybackFrame) -> None:
        view = self.definition.frame_view(self.grid, frame)
        if view.source is not frame.snapshot or view.size != len(self.grid):
            raise ValueError("전달된 문제와 표시할 보드의 출처가 다릅니다.")
        pygame.draw.rect(
            self.screen, LIGHT_GRAY, self.board_rect.move(0, 4), border_radius=5
        )
        draw_board(self.screen, self.layout, view, self.fonts)

    def _presentation(self, frame: PlaybackFrame) -> PlaybackDetails:
        return self.definition.describe(self.grid, frame, self.result)

    def _status_badge(self) -> tuple[str, Color, Color]:
        if self.outcome is Outcome.UNIQUE:
            return "유일해", ACCENT, ACCENT_LIGHT
        if self.outcome is Outcome.MULTIPLE:
            return "복수해 · 가능한 해 중 하나 표시", ORANGE, ORANGE_LIGHT
        return "해 없음 · 유효한 배치 없음", RED, RED_LIGHT

    def draw(self) -> None:
        self.screen.fill(APP_BACKGROUND)
        frame = self.current_frame
        last_column_right = last_row_bottom = -1
        for index in range(len(self.grid)):
            offset = (index * self.cell_size) + self.cell_size // 2
            for text, center in (
                (
                    f"C{index + 1}",
                    (self.board_rect.left + offset, self.board_rect.top - 13),
                ),
                (
                    f"R{index + 1}",
                    (self.board_rect.left - 18, self.board_rect.top + offset),
                ),
            ):
                image = self.fonts.info.render(text, True, GRAY)
                rect = image.get_rect(center=center)
                if text.startswith("C"):
                    if rect.left <= last_column_right + 3:
                        continue
                    last_column_right = rect.right
                else:
                    if rect.top <= last_row_bottom + 3:
                        continue
                    last_row_bottom = rect.bottom
                self.screen.blit(image, rect)
        self._draw_board(frame)
        self._draw_panel(frame)
        pygame.display.flip()

    def _draw_panel(self, frame: PlaybackFrame) -> None:
        panel = self.panel_rect
        fonts = self.fonts
        details = self._presentation(frame)
        x, top = panel.left + 18, panel.top
        right = panel.right - 18
        draw_panel(self.screen, panel)

        def label(text, font, color, left, y):
            self.screen.blit(font.render(text, True, color), (left, y))

        label("풀이 과정", fonts.title, PRIMARY_DARK, x, top + 18)
        text, color, background = self._status_badge()
        badge = pygame.Rect(x, top + 56, fonts.info.size(text)[0] + 18, 28)
        pygame.draw.rect(self.screen, background, badge, border_radius=8)
        glyphs = fonts.info.render(text, True, color)
        self.screen.blit(glyphs, glyphs.get_rect(center=badge.center))
        label(
            f"{self.current_step_index + 1} / {self.frame_count} 단계",
            fonts.heading,
            BLACK,
            x,
            top + 96,
        )
        label(details.title, fonts.heading, PRIMARY, x, top + 126)

        y = top + 151
        for annotation, ink in details.annotations:
            label(annotation, fonts.info, ink, x, y)
            y += 20
        if details.region_colors:
            y += 6
            label("관련 색상 영역", fonts.info, GRAY, x, y)
            chip_x = x + fonts.info.size("관련 색상 영역")[0] + 10
            for ink in details.region_colors:
                if chip_x + 17 > right:
                    chip_x = x
                    y += 21
                chip = pygame.Rect(chip_x, y - 1, 17, 17)
                pygame.draw.rect(self.screen, ink, chip, border_radius=4)
                pygame.draw.rect(self.screen, BLACK, chip, 2, border_radius=4)
                chip_x += 23
            y += 25
        divider_y = y + 4
        pygame.draw.line(self.screen, LIGHT_GRAY, (x, divider_y), (right, divider_y))
        arrow_y = divider_y + 14
        for button in (self.scroll_up_button, self.scroll_down_button):
            button.rect.y = arrow_y
            button.draw(self.screen)
        footer_y = self.previous_button.rect.top - 41
        body_y = arrow_y + TOUCH_SIZE + 6
        bottom = footer_y - 1
        if details.assumption:
            bottom -= 36
            label(
                f"활성 가정 · {details.assumption}", fonts.body, ORANGE, x, bottom + 11
            )
        self.details_rect = pygame.Rect(x, body_y, right - x, max(1, bottom - body_y))
        rows = self._detail_rows(details, self.details_rect.width)
        spacing = fonts.body.get_height() + 2
        visible = max(1, self.details_rect.height // spacing)
        self.details_page_size = max(1, visible - 1)
        self.details_max_scroll = max(0, len(rows) - visible)
        self._scroll_details(0)
        heading = "사유 · 결과"
        if self.details_max_scroll:
            heading += f" {self.details_scroll + 1}/{len(rows)}줄"
        label(
            heading,
            fonts.info,
            PRIMARY,
            x,
            arrow_y - 1 + (TOUCH_SIZE - fonts.info.get_height()) // 2,
        )
        clip = self.screen.get_clip()
        self.screen.set_clip(self.details_rect.clip(clip))
        try:
            for line, ink in rows[self.details_scroll : self.details_scroll + visible]:
                label(line, fonts.body, ink, x, body_y)
                body_y += spacing
        finally:
            self.screen.set_clip(clip)

        for i, hint in enumerate(("←/→ · Home/End 이동", "Space 재생 · Esc 편집")):
            glyphs = fonts.info.render(hint, True, GRAY)
            self.screen.blit(
                glyphs, glyphs.get_rect(midtop=(panel.centerx, footer_y + 18 * i))
            )
        self.play_button.text = "일시정지" if self.autoplay_enabled else "재생"
        for button in (
            self.previous_button,
            self.play_button,
            self.next_button,
            self.edit_button,
        ):
            button.draw(self.screen)

    def _detail_rows(
        self, details: PlaybackDetails, width: int
    ) -> tuple[tuple[str, Color], ...]:
        rows = []

        def add(text, color):
            rows.extend(
                (line, color) for line in wrap_text(text, self.fonts.body, width)
            )

        add(details.reason or details.title, GRAY)
        for title, items in details.effects:
            add(title, PRIMARY)
            line = ""
            for item in items:
                joined = f"{line}   {item}" if line else item
                if line and self.fonts.body.size(joined)[0] > width:
                    add(line, GRAY)
                    line = item
                else:
                    line = joined
            if line:
                add(line, GRAY)
        return tuple(rows)

    def _scroll_details(self, offset: int) -> None:
        self.details_scroll = min(
            self.details_max_scroll, max(0, self.details_scroll + offset)
        )

    def _navigate(self, offset: int) -> bool:
        old = self.current_step_index
        self.autoplay_enabled = False
        self.autoplay_timer = 0.0
        self._set_index(old + offset)
        return self.current_step_index != old

    def _set_index(self, index: int) -> None:
        index = max(0, min(index, self.frame_count - 1))
        if index != self.current_step_index:
            self.current_step_index = index
            self.details_scroll = 0

    def _toggle_autoplay(self) -> None:
        self._held_navigation_sources.clear()
        self._timer_generation += 1
        self.autoplay_enabled = not self.autoplay_enabled
        self.autoplay_timer = 0.0
        if self.autoplay_enabled and self.current_step_index == self.frame_count - 1:
            self._set_index(0)

    def _press_navigation(self, source: _NavigationSource, direction: int) -> None:
        if source not in self._held_navigation_sources:
            self._held_navigation_sources[source] = direction
            self._repeat_remaining = _HOLD_DELAY
            self._timer_generation += 1
            self._navigate(direction)

    def _release_navigation(self, source: _NavigationSource) -> None:
        held = self._held_navigation_sources
        if held and next(reversed(held)) == source:
            self._repeat_remaining = _HOLD_DELAY
            self._timer_generation += 1
        held.pop(source, None)

    def _update_navigation_hold(self, elapsed: float) -> bool:
        held = self._held_navigation_sources
        if not held:
            return False
        self._repeat_remaining -= max(0.0, elapsed)
        if self._repeat_remaining > 1e-10:
            return False
        count = 1 + int((1e-10 - self._repeat_remaining) / _HOLD_INTERVAL)
        self._repeat_remaining += count * _HOLD_INTERVAL
        return self._navigate(count * held[next(reversed(held))])

    def _update_autoplay(self, elapsed: float) -> bool:
        if not self.autoplay_enabled:
            return False
        self.autoplay_timer += max(0.0, elapsed)
        if self.autoplay_timer < _AUTOPLAY_INTERVAL:
            return False
        self.autoplay_timer = 0.0
        self._set_index(self.current_step_index + 1)
        if self.current_step_index == self.frame_count - 1:
            self.autoplay_enabled = False
            self.autoplay_timer = 0.0
        return True

    def _handle_keydown(self, event: pygame.event.Event) -> str | None:
        key = event.key
        if key == pygame.K_ESCAPE:
            self._held_navigation_sources.clear()
            return "edit"
        if key in (pygame.K_LEFT, pygame.K_RIGHT):
            self._press_navigation(("key", key), -1 if key == pygame.K_LEFT else 1)
        elif key in (pygame.K_HOME, pygame.K_END):
            self._held_navigation_sources.clear()
            self._timer_generation += 1
            self._navigate(
                -self.frame_count if key == pygame.K_HOME else self.frame_count
            )
        elif key == pygame.K_SPACE:
            self._toggle_autoplay()
        elif key in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
            self._scroll_details(
                self.details_page_size * (-1 if key == pygame.K_PAGEUP else 1)
            )
        return None

    def _press_at(self, pos: tuple[int, int], source: _NavigationSource) -> str | None:
        if self.previous_button.is_clicked(pos):
            self._press_navigation(source, -1)
        elif self.next_button.is_clicked(pos):
            self._press_navigation(source, 1)
        elif self.play_button.is_clicked(pos):
            self._toggle_autoplay()
        elif self.edit_button.is_clicked(pos):
            self._held_navigation_sources.clear()
            return "edit"
        elif self.scroll_up_button.is_clicked(pos):
            self._scroll_details(-1)
        elif self.scroll_down_button.is_clicked(pos):
            self._scroll_details(1)
        return None

    def _handle_events(self, events: Iterable[pygame.event.Event]) -> str | None:
        events = tuple(events)
        if any(event.type in (pygame.QUIT, pygame.WINDOWCLOSE) for event in events):
            self.running = False
            self._held_navigation_sources.clear()
            return None
        action = None
        for event in events:
            kind = event.type
            if kind == pygame.KEYDOWN:
                action = self._handle_keydown(event)
            elif kind == pygame.KEYUP:
                self._release_navigation(("key", event.key))
            elif kind == pygame.WINDOWFOCUSLOST:
                self._held_navigation_sources.clear()
            elif kind == pygame.MOUSEWHEEL:
                self._scroll_details(-3 * event.y)
            elif kind == pygame.MOUSEBUTTONDOWN and not getattr(event, "touch", False):
                if event.button == 1:
                    action = self._press_at(event.pos, ("mouse", 1))
            elif kind == pygame.MOUSEBUTTONUP and not getattr(event, "touch", False):
                self._release_navigation(("mouse", event.button))
            elif kind == pygame.FINGERDOWN:
                width, height = self.screen.get_size()
                pos = int(event.x * width), int(event.y * height)
                action = self._press_at(pos, ("finger", event.finger_id))
            elif kind == pygame.FINGERUP:
                self._release_navigation(("finger", event.finger_id))
            if action:
                return action
        return None

    async def run(self) -> bool:
        clock = pygame.time.Clock()
        self.draw()
        while self.running:
            generation = self._timer_generation
            elapsed = await next_frame(clock)
            resized = self._refresh_layout()
            events = pygame.event.get()
            action = self._handle_events(events)
            if not self.running:
                return False
            if action == "edit":
                return True
            advanced = False
            if generation == self._timer_generation:
                if self.autoplay_enabled:
                    advanced = self._update_autoplay(elapsed)
                else:
                    advanced = self._update_navigation_hold(elapsed)
            if resized or events or advanced:
                self.draw()
        return False
