"""Compose registered definitions into one selector/editor/player lifecycle."""

import sys
from urllib.parse import parse_qs

import pygame

from meow.definition import DEFINITION as MEOW
from sudoku.definition import DEFINITION as SUDOKU

from .board import draw_boundaries, draw_cat
from .drafts import load_drafts, save_draft
from .engine import Outcome
from .input_dialog import InputDialog
from .layout import WINDOW_HEIGHT, window_width
from .playback import PlaybackScreen
from .runtime import browser_viewport, browser_window, next_frame
from .ui_components import Button, draw_logo
from .ui_style import (
    APP_BACKGROUND,
    BLACK,
    LILAC,
    LIME,
    MUTED,
    WHITE,
    configure_display,
    get_fonts,
)

DEFINITIONS = (MEOW, SUDOKU)
# Decorative, precomputed position, verified against the solver in the tests.
_PREVIEW_REGIONS = tuple(map(tuple, ("EBBBB", "EBEDD", "EEEDA", "CCEDA", "CCEDD")))
_PREVIEW_CATS = (2, 0, 4, 1, 3)
UNSOLVABLE_MESSAGE = (
    "현재 입력으로 가능한 해가 없습니다. 원본 문제와 입력을 확인하세요."
)


def _menu_size() -> tuple[int, int]:
    viewport = browser_viewport()
    height = max(400, min(WINDOW_HEIGHT, viewport[1])) if viewport else WINDOW_HEIGHT
    return window_width(viewport), height


class PuzzleSelector:
    """Choose a registered puzzle with the mouse, arrows, Tab, or Enter."""

    def __init__(self) -> None:
        self.previews = (
            MEOW.editor_view(_PREVIEW_REGIONS),
            SUDOKU.editor_view(SUDOKU.presets["쉬움"]),
        )
        self.selected = 0
        self.keyboard_focus = False
        self._resize(_menu_size())

    def _resize(self, size: tuple[int, int]) -> None:
        self.screen = configure_display(size, "퍼즐 솔버")
        width, height = self.screen.get_size()
        self.compact = width < 640 or height < 520
        self.fonts = get_fonts(number_size=10 if self.compact else 19)
        gap = 18 if self.compact else 24
        w = min(492 if self.compact else 792, width - 40)
        h = min(170, (height - 110) // 2) if self.compact else min(382, height - 158)
        self.panel = pygame.Rect(0, 0, w, 2 * h + gap if self.compact else h)
        self.panel.center = width // 2, height // 2 + (30 if self.compact else 11)
        self.buttons = []
        for index, definition in enumerate(DEFINITIONS):
            rect = self.panel.copy()
            if self.compact:
                rect.height = h
                rect.y += index * (h + gap)
            else:
                rect.width = (w - gap) // 2
                rect.x += index * (rect.width + gap)
            self.buttons.append(
                Button.secondary(rect, definition.title, self.fonts.title)
            )

    def _handle_events(self, events) -> str | None:
        if any(event.type == pygame.QUIT for event in events):
            return "quit"
        for event in events:
            if event.type == pygame.KEYDOWN:
                self.keyboard_focus = True
                if event.key == pygame.K_ESCAPE and sys.platform != "emscripten":
                    return "quit"
                if event.key in (pygame.K_DOWN, pygame.K_RIGHT, pygame.K_TAB):
                    direction = -1 if event.mod & pygame.KMOD_SHIFT else 1
                    self.selected = (self.selected + direction) % len(self.buttons)
                elif event.key in (pygame.K_UP, pygame.K_LEFT):
                    self.selected = (self.selected - 1) % len(self.buttons)
                elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    return DEFINITIONS[self.selected].key
            elif event.type == pygame.MOUSEMOTION:
                self.keyboard_focus = False
                for i, button in enumerate(self.buttons):
                    if button.is_clicked(event.pos):
                        self.selected = i
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for definition, button in zip(DEFINITIONS, self.buttons, strict=True):
                    if button.is_clicked(event.pos):
                        return definition.key
        return None

    def _preview(self, rect: pygame.Rect, index: int) -> None:
        view = self.previews[index]
        cell = rect.width // view.size
        board = pygame.Rect(0, 0, cell * view.size, cell * view.size)
        board.center = rect.center
        for r, row in enumerate(view.cells):
            for c, item in enumerate(row):
                box = pygame.Rect(board.x + c * cell, board.y + r * cell, cell, cell)
                pygame.draw.rect(
                    self.screen, item.background if item.marks else (235, 248, 218), box
                )
                if index == 0:
                    if c == _PREVIEW_CATS[r]:
                        draw_cat(self.screen, box, BLACK)
                elif item.marks:
                    glyph = self.fonts.number.render(item.marks[0].text, True, BLACK)
                    self.screen.blit(glyph, glyph.get_rect(center=box.center))
        draw_boundaries(self.screen, board, view, width=2 if self.compact else 3)

    def draw(self) -> None:
        self.screen.fill(APP_BACKGROUND)
        panel = self.panel
        compact = self.compact
        draw_logo(self.screen, panel.x, panel.y - 60, 11)
        title = self.fonts.display.render("퍼즐 솔버", True, WHITE)
        self.screen.blit(title, title.get_rect(midleft=(panel.x + 44, panel.y - 45)))
        subtitle = self.fonts.body.render("퍼즐을 선택하세요", True, MUTED)
        self.screen.blit(
            subtitle, subtitle.get_rect(midright=(panel.right, panel.y - 44))
        )
        descriptions = (
            ("행·열·영역마다 한 마리", "행·열·구역마다 1부터 9까지")
            if compact or panel.width < 740
            else (
                "행·열·영역마다 한 마리, 서로 닿지 않게",
                "행·열·구역에 1부터 9까지 한 번씩",
            )
        )
        description_font = self.fonts.info if compact else self.fonts.body
        for index, button in enumerate(self.buttons):
            rect = button.rect
            highlighted = index == self.selected and (
                self.keyboard_focus or button.is_clicked(pygame.mouse.get_pos())
            )
            if highlighted:
                pygame.draw.rect(
                    self.screen, WHITE, rect.inflate(12, 12), 2, border_radius=24
                )
            pygame.draw.rect(
                self.screen, LILAC if index == 0 else LIME, rect, border_radius=18
            )
            size = min(117, rect.width - 216) if compact else 225
            preview = pygame.Rect(0, 0, size, size)
            if compact:
                preview.midright = rect.right - 17, rect.centery
                x, y = rect.left + 16, rect.centery - 44
            else:
                preview.midtop = rect.centerx, rect.top + 32
                x, y = rect.left + 24, rect.bottom - 79
            self._preview(preview, index)
            name = (self.fonts.heading if compact else self.fonts.title).render(
                button.text, True, BLACK
            )
            self.screen.blit(name, (x, y))
            self.screen.blit(
                description_font.render(descriptions[index], True, BLACK), (x, y + 34)
            )
            cx, cy = (
                (x + 16, y + 81) if compact else (rect.right - 46, rect.bottom - 51)
            )
            pygame.draw.circle(self.screen, BLACK, (cx, cy), 16 if compact else 22)
            if highlighted:
                cx += 3
            pygame.draw.line(self.screen, WHITE, (cx - 7, cy), (cx + 7, cy), 2)
            pygame.draw.lines(
                self.screen,
                WHITE,
                False,
                [(cx + 1, cy - 6), (cx + 7, cy), (cx + 1, cy + 6)],
                2,
            )
        if not compact:
            hint = "방향키로 이동     Enter로 선택" + (
                "     Esc로 종료" if sys.platform != "emscripten" else ""
            )
            image = self.fonts.info.render(hint, True, MUTED)
            self.screen.blit(
                image, image.get_rect(midtop=(panel.centerx, panel.bottom + 25))
            )
        pygame.display.flip()

    async def run(self) -> str | None:
        clock = pygame.time.Clock()
        self.draw()
        while True:
            await next_frame(clock)
            size = _menu_size()
            resized = self.screen.get_size() != size
            if resized:
                self._resize(size)
            events = pygame.event.get()
            action = self._handle_events(events)
            if action is not None:
                return None if action == "quit" else action
            if resized or events:
                self.draw()


def _browser_initial_key() -> str | None:
    if sys.platform != "emscripten":
        return None
    key = parse_qs(str(browser_window().location.search).lstrip("?")).get(
        "puzzle", [None]
    )[0]
    return key if any(definition.key == key for definition in DEFINITIONS) else None


def _set_browser_puzzle(key: str | None) -> None:
    if sys.platform != "emscripten":
        return
    window = browser_window()
    url = window.URL.new(window.location.href)
    if key is None:
        url.searchParams.delete("puzzle")
    else:
        url.searchParams.set("puzzle", key)
    if url.href != window.location.href:
        window.history.replaceState(window.history.state, "", url.href)


async def run_app(initial_key: str | None = None) -> None:
    definitions = {definition.key: definition for definition in DEFINITIONS}
    if initial_key is not None and initial_key not in definitions:
        raise ValueError(f"지원하지 않는 퍼즐입니다: {initial_key}")
    key = initial_key if initial_key is not None else _browser_initial_key()
    drafts = load_drafts(DEFINITIONS)
    pygame.init()
    try:
        pygame.key.stop_text_input()
        while True:
            _set_browser_puzzle(key)
            if key is None:
                key = await PuzzleSelector().run()
                if key is None:
                    return
                continue
            definition = definitions[key]
            editor = InputDialog(definition, drafts.get(key))
            while (grid := await editor.run()) is not None:
                try:
                    result = definition.solve(grid)
                except ValueError as invalid:
                    editor.validation_error = str(invalid)
                    continue
                if result.outcome is not Outcome.UNSOLVABLE:
                    break
                editor.validation_error = UNSOLVABLE_MESSAGE
            drafts[key] = editor.draft
            save_draft(definition, editor.draft)
            if editor.quit_requested:
                return
            if grid is None:
                key = None
                continue
            if not await PlaybackScreen(definition, grid, result).run():
                return
    finally:
        pygame.quit()
