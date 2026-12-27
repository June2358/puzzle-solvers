from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

import pygame

from .board import candidate_center, draw_board, draw_cat, draw_cross
from .coordinates import cell_name
from .engine import Outcome, SolveResult
from .layout import TOUCH_SIZE, get_board_layout, window_width
from .presentation import FrameKind, PlaybackFrame, build_frames
from .puzzle import PuzzleDefinition
from .runtime import browser_viewport, next_frame
from .ui_components import (
    Button,
    draw_coordinates,
    draw_header,
    draw_panel,
    header_action,
)
from .ui_style import (
    ACCENT,
    ACCENT_LIGHT,
    APP_BACKGROUND,
    BLACK,
    CORAL,
    EDGE,
    LILAC,
    LIME,
    MUTED,
    ORANGE,
    ORANGE_LIGHT,
    RED,
    RED_LIGHT,
    WHITE,
    Color,
    configure_display,
    get_fonts,
    wrap_text,
)
from .view import BoardView, CandidateChange, Grid, PlaybackDetails

_HOLD_DELAY = 0.36
_HOLD_INTERVAL = 0.08
_AUTOPLAY_INTERVAL = 0.9

type _NavigationSource = tuple[str, int]
type _DetailRow = tuple[str, Literal["reason", "heading", "item"]]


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
        self._checkpoints = tuple(
            i
            for i, frame in enumerate(self._frames)
            if frame.kind in (FrameKind.PROBING_SELECT, FrameKind.SEARCH)
        )
        definition.validate_frames(grid, self._frames)

        self.current_step_index = 0
        self._projected_frame: PlaybackFrame | None = None
        self.running = True
        self.autoplay_enabled = False
        self.autoplay_timer = 0.0
        self.details_scroll = 0
        self.details_max_scroll = 0
        self.details_page_size = 1
        self._held_navigation_sources: dict[_NavigationSource, int] = {}
        self._repeat_remaining = _HOLD_DELAY
        self._timer_generation = 0
        self.layout = None
        self._refresh_layout()

    def _refresh_layout(self) -> bool:
        viewport = browser_viewport()
        width = window_width(viewport)
        if self.layout is not None and self.layout.window_size[0] == width:
            return False
        layout = get_board_layout(len(self.grid), viewport, panel_height=420)
        self.layout = layout
        self.board_rect = layout.board_rect
        self.panel_rect = layout.panel_rect
        self.screen = configure_display(
            layout.window_size, f"{self.definition.title} · 풀이 과정"
        )
        self.fonts = get_fonts(
            number_size=layout.number_font_size,
            candidate_size=max(10, min(14, layout.cell_size // 4 + 1)),
        )
        self._init_buttons()
        return True

    def _init_buttons(self) -> None:
        panel = self.panel_rect
        x, width = panel.left + 18, panel.width - 36
        self.edit_button = header_action(self.screen, self.fonts, "문제 편집")
        self.controls_top = panel.top if self.layout.stacked else panel.bottom - 160
        self.track = pygame.Rect(x, self.controls_top + 41, width, TOUCH_SIZE)
        self._knob_path = self.track.inflate(-12, 0)
        self._scrubbing = None
        y = self.track.bottom + 2
        w = (width - 16) // 3

        def button(left, top, width, text):
            return Button.secondary(
                pygame.Rect(left, top, width, TOUCH_SIZE), text, self.fonts.button
            )

        self.previous_button = button(x, y, w, "이전")
        self.play_button = Button(
            pygame.Rect(x + w + 8, y, w, TOUCH_SIZE),
            "재생",
            LIME,
            self.fonts.button,
            text_color=BLACK,
        )
        self.next_button = button(x + 2 * (w + 8), y, w, "다음")
        self.previous_button.icon = "back"
        self.next_button.icon = "next"
        bottom = panel.bottom - 16 if self.layout.stacked else self.controls_top - 8
        self.scroll_up_button = button(
            panel.right - 166, bottom - TOUCH_SIZE, 70, "위로"
        )
        self.scroll_down_button = button(
            panel.right - 88, bottom - TOUCH_SIZE, 70, "아래로"
        )
        self.details_rect = pygame.Rect(x, 0, width, 0)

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

    def _project(self, frame: PlaybackFrame) -> tuple[BoardView, PlaybackDetails]:
        if frame is not self._projected_frame:
            data = self.definition.frame_data(frame)
            view = self.definition.build_board(self.grid, frame, data)
            if view.source is not frame.snapshot or view.size != len(self.grid):
                raise ValueError("전달된 문제와 표시할 보드의 출처가 다릅니다.")
            details = self.definition.build_details(frame, self.result, data)
            self._projection = view, details
            self._projected_frame = frame
        return self._projection

    def _draw_board(self, frame: PlaybackFrame) -> None:
        view, _ = self._project(frame)
        draw_board(self.screen, self.layout, view, self.fonts)
        focus = [None, None]
        if len(view.focus) == view.size:
            for axis in range(2):
                indices = {cell[axis] for cell in view.focus}
                if len(indices) == 1:
                    focus[axis] = indices.pop()
        draw_coordinates(
            self.screen,
            self.layout,
            self.fonts,
            tuple(focus),
            CORAL if view.conflict else LIME,
        )

    def _presentation(self, frame: PlaybackFrame) -> PlaybackDetails:
        _, details = self._project(frame)
        return details

    def _status_badge(self) -> tuple[str, Color, Color]:
        if self.outcome is Outcome.UNIQUE:
            return "유일해", ACCENT, ACCENT_LIGHT
        if self.outcome is Outcome.MULTIPLE:
            return "복수해 · 가능한 해 중 하나 표시", ORANGE, ORANGE_LIGHT
        return "해 없음 · 유효한 배치 없음", RED, RED_LIGHT

    def draw(self) -> None:
        self.screen.fill(APP_BACKGROUND)
        draw_header(
            self.screen,
            self.fonts,
            self.definition.title,
            "풀이 과정",
            self.edit_button,
        )
        frame = self.current_frame
        self._draw_board(frame)
        self._draw_panel(frame)
        if not self.layout.stacked:
            hint = self.fonts.info.render(
                "방향키로 이동     Home / End 처음과 끝     Space 재생     Esc 편집",
                True,
                MUTED,
            )
            self.screen.blit(
                hint,
                hint.get_rect(
                    midtop=(self.board_rect.centerx, self.board_rect.bottom + 22)
                ),
            )
        pygame.display.flip()

    def _draw_controls(self) -> None:
        panel = self.panel_rect
        fonts = self.fonts
        x, right, top = self.track.left, self.track.right, self.controls_top
        draw_panel(self.screen, panel)

        divider = self.next_button.rect.bottom + 10 if self.layout.stacked else top
        pygame.draw.line(self.screen, EDGE, (x, divider), (right, divider))
        step = fonts.heading.render(str(self.current_step_index + 1), True, WHITE)
        total = fonts.info.render(f"/ {self.frame_count} 단계", True, MUTED)
        self.screen.blit(step, step.get_rect(midleft=(x, top + 29)))
        count_end = x + step.get_width() + 6
        self.screen.blit(total, total.get_rect(midleft=(count_end, top + 30)))
        text, color, background = self._status_badge()
        if fonts.caption.size(text)[0] + 24 > right - count_end - total.get_width():
            text = text.split(" · ")[0]
        glyphs = fonts.caption.render(text, True, color)
        badge = glyphs.get_rect().inflate(16, 10)
        badge.topright = right, top + 14
        pygame.draw.rect(self.screen, background, badge, border_radius=7)
        self.screen.blit(glyphs, glyphs.get_rect(center=badge.center))
        self._draw_track()

        self.previous_button.enabled = self.current_step_index > 0
        self.next_button.enabled = self.current_step_index < self.frame_count - 1
        if self.autoplay_enabled:
            self.play_button.text, self.play_button.icon = "일시정지", "pause"
        elif self.next_button.enabled:
            self.play_button.text, self.play_button.icon = "재생", "play"
        else:
            self.play_button.text, self.play_button.icon = "다시 재생", ""
        for button in (self.previous_button, self.play_button, self.next_button):
            button.draw(self.screen)

    def _step_x(self, index: int) -> int:
        path = self._knob_path
        return path.left + round(path.width * index / (self.frame_count - 1))

    def _draw_track(self) -> None:
        track = self.track
        knob = self._step_x(self.current_step_index)
        for end, ink in ((track.right, EDGE), (knob, LILAC)):
            bar = (track.left, track.centery - 3, end - track.left, 6)
            pygame.draw.rect(self.screen, ink, bar, border_radius=3)
        last = track.left
        for index in self._checkpoints:
            at = self._step_x(index)
            if at - last >= 10 and abs(knob - at) > 10:
                pygame.draw.circle(self.screen, WHITE, (at, track.centery), 3)
                last = at
        pygame.draw.circle(self.screen, LILAC, (knob, track.centery), 8)

    def _draw_panel(self, frame: PlaybackFrame) -> None:
        self._draw_controls()
        panel = self.panel_rect
        details = self._presentation(frame)
        x, right = panel.left + 18, panel.right - 18
        y = self.next_button.rect.bottom + 20 if self.layout.stacked else panel.top + 26
        if (
            frame.kind in (FrameKind.START, FrameKind.FINAL)
            and not details.effects
            and not details.assumption
        ):
            self._reset_details(x, y, right)
            self._draw_overview(frame, details, x, y, right)
            return
        y = self._draw_heading(details, x, y, right)
        if details.blocked_unit:
            self._reset_details(x, y, right)
            self._draw_blocked(details, x, y, right)
        else:
            self._draw_details(details, x, y, right)

    def _reset_details(self, x: int, y: int, right: int) -> None:
        self.details_rect = pygame.Rect(
            x, y, right - x, self.scroll_down_button.rect.bottom - y
        )
        self.details_scroll = self.details_max_scroll = 0
        self.details_page_size = 1

    def _draw_heading(
        self, details: PlaybackDetails, x: int, y: int, right: int
    ) -> int:
        fonts = self.fonts

        def label(text, font, color, top):
            self.screen.blit(font.render(text, True, color), (x, top))

        headline = details.headline or details.title
        title_font = (
            fonts.title if fonts.title.size(headline)[0] <= right - x else fonts.heading
        )
        label(headline, title_font, WHITE, y)
        y += 36
        if details.blocked_unit:
            label("모순 발견", fonts.caption, CORAL, y)
            y += 24
        elif details.technique or (details.headline and not details.assumption):
            label(details.technique or details.title, fonts.caption, LILAC, y)
            y += 24
        if details.assumption and not details.blocked_unit:
            label(f"가정 중 · {details.assumption}", fonts.body, ORANGE_LIGHT, y)
            y += 24
        if details.region_colors and not details.blocked_unit:
            label("관련 영역", fonts.info, MUTED, y + 2)
            chip_x = x + 72
            for ink in details.region_colors:
                if chip_x + 16 > right:
                    chip_x = x
                    y += 20
                pygame.draw.rect(self.screen, ink, (chip_x, y, 16, 16), border_radius=4)
                chip_x += 21
            y += 22
        pygame.draw.line(self.screen, EDGE, (x, y + 6), (right, y + 6))
        return y + (18 if self.layout.stacked else 28)

    def _draw_details(
        self, details: PlaybackDetails, x: int, body_y: int, right: int
    ) -> None:
        fonts = self.fonts
        spacing = fonts.body.get_height() + 5
        bottom = self.scroll_down_button.rect.bottom
        gap = 10 if self.layout.stacked else 46
        diagram_rows = 0
        if details.change and len(details.effects) == 1:
            diagram_rows = (bottom - body_y - gap - 88) // spacing
        rows = self._detail_rows(details, right - x, diagram_rows)
        if details.change and len(rows) <= diagram_rows:
            self._draw_change(
                details.change, x, body_y + len(rows) * spacing + gap, right
            )
        if len(rows) * spacing > bottom - body_y:
            bottom = self.scroll_down_button.rect.top - 6
        self.details_rect = pygame.Rect(x, body_y, right - x, max(1, bottom - body_y))
        visible = max(1, self.details_rect.height // spacing)
        self.details_page_size = max(1, visible - 1)
        self.details_max_scroll = max(0, len(rows) - visible)
        self._scroll_details(0)
        if self.details_max_scroll:
            counter = f"{self.details_scroll + 1}–{self.details_scroll + visible} / {len(rows)}줄"
            self.screen.blit(
                fonts.info.render(counter, True, MUTED),
                (x, self.scroll_down_button.rect.y + 12),
            )
            self.scroll_up_button.enabled = self.details_scroll > 0
            self.scroll_down_button.enabled = (
                self.details_scroll < self.details_max_scroll
            )
            self.scroll_up_button.draw(self.screen)
            self.scroll_down_button.draw(self.screen)
        page = rows[self.details_scroll : self.details_scroll + visible]
        # Separate effects from the explanation without costing a visible line.
        spare = self.details_rect.height - len(page) * spacing
        styles = {
            "reason": (fonts.body, WHITE),
            "heading": (fonts.caption, LILAC),
            "item": (fonts.body, MUTED),
        }
        for i, (line, role) in enumerate(page):
            if i and role == "heading" and spare > 0:
                gap = min(spare, 10)
                body_y += gap
                spare -= gap
            font, ink = styles[role]
            self.screen.blit(font.render(line, True, ink), (x, body_y))
            body_y += spacing

    def _draw_overview(
        self, frame: PlaybackFrame, details: PlaybackDetails, x: int, y: int, right: int
    ) -> None:
        """Explain the board at entry and summarize the recorded trace at the end."""
        fonts = self.fonts
        start = frame.kind is FrameKind.START
        bottom = self.details_rect.bottom
        title = "풀이 보는 법" if start else details.title
        self.screen.blit(fonts.title.render(title, True, WHITE), (x, y))
        y += 42
        if start:
            reason = "‘다음’을 누르면 한 단계씩, ‘재생’을 누르면 자동으로 진행돼요."
            if self.definition.key == "meow":
                rows = (
                    ("고양이", "한 행·열·영역에 한 마리"),
                    ("작은 X", "이미 제외된 칸"),
                    ("빨간 X", "이번 제외 또는 모순"),
                )
            else:
                rows = (
                    ("작은 숫자", "빈칸에 들어갈 수 있는 후보"),
                    ("파란 숫자", "풀이 중에 채운 숫자"),
                    ("초록 숫자", "지금 확정한 숫자"),
                )
        else:
            reason = details.reason
            deductions = sum(f.deduction is not None for f in self.frames)
            probes = sum(f.kind is FrameKind.PROBE_START for f in self.frames)
            rows = (
                ("논리 추론", f"{deductions}단계"),
                ("가정 시도", f"{probes}회"),
                (
                    "백트래킹 탐색",
                    "사용" if self.result.run.used_backtrack_search else "사용 안 함",
                ),
            )
        for line in wrap_text(reason, fonts.body, right - x):
            self.screen.blit(fonts.body.render(line, True, WHITE), (x, y))
            y += 26
        y += 12 if self.layout.stacked else 32
        height = min(55, (bottom - y) // len(rows))
        for name, value in rows:
            pygame.draw.line(self.screen, EDGE, (x, y), (right, y))
            cy = y + height // 2
            name_img = fonts.info.render(name, True, MUTED)
            self.screen.blit(name_img, name_img.get_rect(midleft=(x, cy)))
            value_img = (fonts.body if start else fonts.button).render(
                value, True, WHITE
            )
            self.screen.blit(value_img, value_img.get_rect(midright=(right, cy)))
            y += height

    def _draw_change(self, change: CandidateChange, x: int, y: int, right: int) -> None:
        fonts = self.fonts
        self.screen.blit(
            fonts.button.render(cell_name(change.cell), True, LILAC), (x, y + 19)
        )
        before = pygame.Rect(x + 82, y, 60, 60)
        after = pygame.Rect(right - 100, y, 60, 60)
        pygame.draw.rect(self.screen, WHITE, before, border_radius=6)
        for value in change.candidates:
            center = candidate_center(before, value - 1)
            if value == change.value:
                pygame.draw.circle(self.screen, LIME, center, 10)
            digit = fonts.info.render(str(value), True, BLACK)
            self.screen.blit(digit, digit.get_rect(center=center))
        pygame.draw.rect(self.screen, (210, 250, 166), after, border_radius=6)
        digit = fonts.display.render(str(change.value), True, ACCENT)
        self.screen.blit(digit, digit.get_rect(center=after.center))
        cx, cy = (before.right + after.left) // 2, before.centery
        pygame.draw.line(self.screen, MUTED, (cx - 12, cy), (cx + 12, cy), 2)
        pygame.draw.lines(
            self.screen,
            MUTED,
            False,
            [(cx + 5, cy - 7), (cx + 12, cy), (cx + 5, cy + 7)],
            2,
        )
        for rect, text in ((before, "후보"), (after, "확정")):
            glyph = fonts.info.render(text, True, MUTED)
            self.screen.blit(
                glyph, glyph.get_rect(midtop=(rect.centerx, rect.bottom + 8))
            )

    def _draw_blocked(
        self, details: PlaybackDetails, x: int, y: int, right: int
    ) -> None:
        fonts = self.fonts
        unit = details.blocked_unit
        bottom = self.details_rect.bottom
        if details.assumption:
            self.screen.blit(fonts.button.render("가정", True, ORANGE_LIGHT), (x, y))
            self.screen.blit(
                fonts.body.render(details.assumption, True, WHITE), (x + 54, y)
            )
            y += 34
        self.screen.blit(fonts.button.render("결과", True, CORAL), (x, y))
        self.screen.blit(
            fonts.body.render(f"{unit}의 모든 칸이 막혔어요.", True, WHITE), (x + 54, y)
        )
        y += 48 if self.layout.stacked else 68
        for line in wrap_text(details.reason, fonts.body, right - x):
            self.screen.blit(fonts.body.render(line, True, WHITE), (x, y))
            y += 27
        if details.assumption and y + 86 <= bottom:
            pygame.draw.line(self.screen, EDGE, (x, y + 21), (right, y + 21))
            draw_cat(self.screen, pygame.Rect(x, y + 40, 32, 32), ORANGE)
            draw_cross(self.screen, pygame.Rect(x + 155, y + 40, 32, 32), RED)
            self.screen.blit(
                fonts.info.render("가정한 위치", True, MUTED), (x + 40, y + 47)
            )
            self.screen.blit(
                fonts.info.render(f"막힌 {unit}", True, MUTED), (x + 194, y + 47)
            )

    def _detail_rows(
        self, details: PlaybackDetails, width: int, diagram_rows: int = 0
    ) -> list[_DetailRow]:
        font = self.fonts.body
        rows: list[_DetailRow] = []

        def add(text, role):
            lines = (
                (text,)
                if "\n" not in text and font.size(text)[0] <= width
                else wrap_text(text, font, width)
            )
            rows.extend((line, role) for line in lines)

        add(details.reason or details.title, "reason")
        # The diagram replaces a single written effect except during a hypothesis.
        if not details.assumption and len(rows) <= diagram_rows:
            return rows
        for title, items in details.effects:
            add(title, "heading")
            line = ""
            for item in items:
                joined = f"{line}   {item}" if line else item
                if line and font.size(joined)[0] > width:
                    add(line, "item")
                    line = item
                else:
                    line = joined
            if line:
                add(line, "item")
        return rows

    def _scroll_details(self, offset: int) -> None:
        self.details_scroll = min(
            self.details_max_scroll, max(0, self.details_scroll + offset)
        )

    def _navigate_to(self, index: int) -> bool:
        old = self.current_step_index
        self.autoplay_enabled = False
        self.autoplay_timer = 0.0
        self._set_index(index)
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
            self._navigate_to(self.current_step_index + direction)

    def _release_navigation(self, source: _NavigationSource) -> None:
        if source == self._scrubbing:
            self._scrubbing = None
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
        direction = held[next(reversed(held))]
        return self._navigate_to(self.current_step_index + count * direction)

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
            self._navigate_to(0 if key == pygame.K_HOME else self.frame_count - 1)
        elif key == pygame.K_SPACE:
            self._toggle_autoplay()
        elif key in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
            self._scroll_details(
                self.details_page_size * (-1 if key == pygame.K_PAGEUP else 1)
            )
        return None

    def _seek(self, x: int) -> None:
        path = self._knob_path
        ratio = (x - path.left) / path.width
        self._navigate_to(round(ratio * (self.frame_count - 1)))

    def _press_at(self, pos: tuple[int, int], source: _NavigationSource) -> str | None:
        if self.track.collidepoint(pos):
            if self._scrubbing is not None and self._scrubbing != source:
                return None
            self._held_navigation_sources.clear()
            self._scrubbing = source
            self._seek(pos[0])
        elif self.previous_button.is_clicked(pos):
            self._press_navigation(source, -1)
        elif self.next_button.is_clicked(pos):
            self._press_navigation(source, 1)
        elif self.play_button.is_clicked(pos):
            self._toggle_autoplay()
        elif self.edit_button.is_clicked(pos):
            self._held_navigation_sources.clear()
            return "edit"
        elif self.details_max_scroll and self.scroll_up_button.is_clicked(pos):
            self._scroll_details(-1)
        elif self.details_max_scroll and self.scroll_down_button.is_clicked(pos):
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
                self._scrubbing = None
                self._held_navigation_sources.clear()
            elif kind == pygame.MOUSEWHEEL:
                self._scroll_details(-3 * event.y)
            elif kind == pygame.FINGERDOWN:
                width, height = self.screen.get_size()
                pos = int(event.x * width), int(event.y * height)
                action = self._press_at(pos, ("finger", event.finger_id))
            elif kind in (pygame.FINGERMOTION, pygame.FINGERUP):
                source = ("finger", event.finger_id)
                if self._scrubbing == source and hasattr(event, "x"):
                    self._seek(round(event.x * self.screen.get_width()))
                if kind == pygame.FINGERUP:
                    self._release_navigation(source)
            elif not getattr(event, "touch", False):
                if kind == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    action = self._press_at(event.pos, ("mouse", 1))
                elif kind in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONUP):
                    source = ("mouse", getattr(event, "button", 1))
                    if self._scrubbing == source and hasattr(event, "pos"):
                        self._seek(event.pos[0])
                    if kind == pygame.MOUSEBUTTONUP:
                        self._release_navigation(source)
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
