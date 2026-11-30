from __future__ import annotations

from collections.abc import Callable, Iterable

import pygame

from .board import draw_board
from .clipboard import ClipboardError, copy_text, paste_text
from .drafts import save_draft
from .layout import GRID_START_Y, TOUCH_GAP, TOUCH_SIZE, get_board_layout
from .puzzle import PuzzleDefinition
from .runtime import browser_viewport, next_frame
from .ui_components import Button, draw_panel
from .ui_style import (
    ACCENT,
    APP_BACKGROUND,
    BLACK,
    BORDER,
    GRAY,
    LIGHT_GRAY,
    PRIMARY_DARK,
    RED,
    SURFACE_HOVER,
    SURFACE_SUBTLE,
    WHITE,
    configure_display,
    get_fonts,
    wrap_text,
)
from .view import Cell, Grid
from .web_text_dialog import WebTextDialog, WebTextDialogError, is_web_runtime

_KEYPAD = {getattr(pygame, f"K_KP{i}"): str(i) for i in range(10)}
_CLEAR = (pygame.K_DELETE, pygame.K_BACKSPACE, pygame.K_0, pygame.K_KP0)
_ARROWS = {
    pygame.K_LEFT: (0, -1),
    pygame.K_RIGHT: (0, 1),
    pygame.K_UP: (-1, 0),
    pygame.K_DOWN: (1, 0),
}


class InputDialog:
    start_keys = (pygame.K_RETURN, pygame.K_KP_ENTER)

    def __init__(
        self,
        definition: PuzzleDefinition,
        initial_grid: object | None = None,
        initial_error: str | None = None,
    ) -> None:
        self.definition = definition
        self.title = f"{definition.title} · 문제 입력"
        self.prompt = definition.prompt
        self.json_description = "복사한 퍼즐 JSON을 붙여넣고 불러오기를 누르세요."
        self.preset_names = tuple(definition.presets)
        self.draft = definition.normalize(
            self._blank(definition.default_size)
            if initial_grid is None
            else initial_grid
        )
        self.board_size = len(self.draft)
        self.size_text = str(self.board_size)
        self.size_focused = False
        self._replace_size_text = False
        self.selected_cell: Cell | None = None
        self.selected_symbol = definition.empty
        self._symbol_active = False
        self._painting = False
        self._paint_value = definition.empty
        self._finger: int | None = None
        self._web_text_dialog: WebTextDialog | None = None
        self.validation_error = initial_error
        self.notice_message = None
        self.running = True
        self.quit_requested = False
        self._layout_key = None
        self._refresh_layout()

    def _blank(self, size: int) -> Grid:
        return ((self.definition.empty,) * size,) * size

    def _refresh_layout(self) -> bool:
        viewport = browser_viewport()
        key = (self.board_size, viewport)
        if key == self._layout_key:
            return False
        layout = get_board_layout(self.board_size, viewport)
        if layout.stacked:
            inner_width = layout.panel_rect.width - 36
            columns = max(1, (inner_width + TOUCH_GAP) // (TOUCH_SIZE + TOUCH_GAP))
            symbol_rows = (len(self.definition.symbols) + columns) // columns
            height = layout.panel_rect.height + 32 + TOUCH_SIZE + 9
            height += symbol_rows * (TOUCH_SIZE + TOUCH_GAP)
            layout = get_board_layout(self.board_size, viewport, panel_height=height)
        self.layout = layout
        self._layout_key = key
        self.cell_size = layout.cell_size
        self.grid_width = layout.board_rect.width
        self.grid_start_x, self.grid_start_y = layout.board_rect.topleft
        self.dialog_width = layout.window_size[0]
        self.panel_x = layout.panel_rect.x
        self.panel_width = layout.panel_rect.width
        self.panel_inner_x = self.panel_x + 18
        self.panel_inner_width = self.panel_width - 36
        self.screen = configure_display(layout.window_size, self.title)
        self.fonts = get_fonts(number_size=layout.number_font_size)
        self._init_buttons()
        self._end_gesture()
        return True

    def _button(
        self, rect: pygame.Rect, label: str, *, primary: bool = False
    ) -> Button:
        if primary:
            return Button(
                rect, label, PRIMARY_DARK, self.fonts.button, text_color=WHITE
            )
        return Button(
            rect,
            label,
            SURFACE_SUBTLE,
            self.fonts.button,
            text_color=PRIMARY_DARK,
            hover_color=SURFACE_HOVER,
            border_color=BORDER,
        )

    def _init_buttons(self) -> None:
        x = self.panel_inner_x
        width = self.panel_inner_width
        stacked = self.layout.stacked
        h = self.button_height = TOUCH_SIZE if stacked else 40
        gap = 9
        y = self.layout.panel_rect.y + 42
        w = (width - 2 * gap) // 3
        self.preset_buttons = []
        for i, name in enumerate(self.preset_names):
            row, col = divmod(i, 3)
            rect = pygame.Rect(x + col * (w + gap), y + row * (h + gap), w, h)
            self.preset_buttons.append(self._button(rect, name))
        y += ((len(self.preset_names) + 2) // 3) * (h + gap) + gap

        self.size_field_rect = pygame.Rect(x + 52, y, 58, h)
        right = self.size_field_rect.right + gap
        self.size_buttons = []
        self.symbol_buttons = []
        self.editor_buttons = []
        if stacked:
            if self.definition.size_range[0] != self.definition.size_range[1]:
                for delta, label in ((-1, "−"), (1, "+")):
                    button = self._button(pygame.Rect(right, y, h, h), label)
                    self.size_buttons.append((delta, button))
                    self.editor_buttons.append(button)
                    right += h + gap
            y += h + gap
            right = x
        rect = pygame.Rect(right, y, x + width - right, h)
        self.new_grid_button = self._button(rect, "빈 격자 만들기")
        self.editor_buttons.append(self.new_grid_button)
        y = rect.bottom + 18
        if stacked:
            self.symbol_heading_y = y
            y += 28
            columns = max(1, (width + TOUCH_GAP) // (TOUCH_SIZE + TOUCH_GAP))
            w = (width - TOUCH_GAP * (columns - 1)) // columns
            for i, value in enumerate(
                (*self.definition.symbols, self.definition.empty)
            ):
                row, col = divmod(i, columns)
                rect = pygame.Rect(
                    x + col * (w + TOUCH_GAP), y + row * (h + TOUCH_GAP), w, h
                )
                label = "삭제" if value == self.definition.empty else str(value)
                self.symbol_buttons.append((value, self._button(rect, label)))
            y = self.symbol_buttons[-1][1].rect.bottom + 18

        w = (width - gap) // 2
        copy_label, paste_label = (
            ("프롬프트 보기", "JSON 입력")
            if is_web_runtime()
            else ("프롬프트 복사", "JSON 붙여넣기")
        )
        self.copy_prompt_button = self._button(pygame.Rect(x, y, w, h), copy_label)
        self.paste_button = self._button(pygame.Rect(x + w + gap, y, w, h), paste_label)
        y += h + 18
        self.start_button = self._button(
            pygame.Rect(x, y, w, h + 6), "풀이 시작", primary=True
        )
        self.select_button = self._button(
            pygame.Rect(x + w + gap, y, w, h + 6), "퍼즐 선택"
        )
        self.instructions_bottom = self.start_button.rect.bottom + 104

    def _show_error(self, message: str) -> None:
        self.validation_error = message
        self.notice_message = None

    def draw(self) -> None:
        self.screen.fill(APP_BACKGROUND)
        title = self.fonts.title.render(self.title, True, PRIMARY_DARK)
        self.screen.blit(
            title, title.get_rect(center=(self.dialog_width // 2, GRID_START_Y // 2))
        )
        pygame.draw.rect(
            self.screen, LIGHT_GRAY, self.layout.board_rect.move(0, 4), border_radius=14
        )
        draw_board(
            self.screen,
            self.layout,
            self.definition.editor_view(self.draft),
            self.fonts,
            self.selected_cell,
        )
        self._draw_panel()
        pygame.display.flip()

    def _draw_panel(self) -> None:
        screen, fonts = self.screen, self.fonts
        panel = self.layout.panel_rect
        x, width = self.panel_inner_x, self.panel_inner_width
        draw_panel(screen, panel)
        screen.blit(fonts.heading.render("예제 문제", True, BLACK), (x, panel.top + 14))
        progress = fonts.info.render(self.progress_text, True, GRAY)
        screen.blit(progress, progress.get_rect(topright=(x + width, panel.top + 19)))
        field = self.size_field_rect
        label = fonts.info.render("크기 N", True, BLACK)
        screen.blit(label, label.get_rect(midleft=(x, field.centery)))
        pygame.draw.rect(
            screen,
            WHITE if self.size_focused else SURFACE_SUBTLE,
            field,
            border_radius=8,
        )
        pygame.draw.rect(
            screen,
            ACCENT if self.size_focused else BORDER,
            field,
            2 if self.size_focused else 1,
            border_radius=8,
        )
        low, high = self.definition.size_range
        value = (
            fonts.info.render(f"{low} 고정", True, GRAY)
            if low == high
            else fonts.heading.render(self.size_text, True, BLACK)
        )
        screen.blit(value, value.get_rect(center=field.center))
        for button in (
            *self.preset_buttons,
            *self.editor_buttons,
            self.copy_prompt_button,
            self.paste_button,
            self.start_button,
            self.select_button,
        ):
            button.draw(screen)
        if self.symbol_buttons:
            label = fonts.info.render("입력할 값 · 선택 후 칸을 터치하세요", True, GRAY)
            screen.blit(label, (x, self.symbol_heading_y))
            for symbol, button in self.symbol_buttons:
                button.draw(screen)
                if self._symbol_active and symbol == self.selected_symbol:
                    pygame.draw.rect(screen, ACCENT, button.rect, 3, border_radius=10)

        y = self.start_button.rect.bottom + 14
        pygame.draw.line(screen, LIGHT_GRAY, (x, y), (x + width, y))
        y += 10
        symbols = self.definition.symbols
        instructions = (
            f"{symbols[0]}~{symbols[-1]} 입력 · 0/Delete/Backspace 삭제",
            "화살표/Tab 이동 · 채운 칸에서 드래그",
            "JSON 입력 창에 직접 붙여넣기"
            if is_web_runtime()
            else "JSON 버튼 또는 Ctrl+V로 붙여넣기",
            "Enter 시작 · Esc 퍼즐 선택",
        )
        for line in instructions:
            for part in wrap_text("• " + line, fonts.info, width):
                screen.blit(fonts.info.render(part, True, GRAY), (x, y))
                y += 20
        self.instructions_bottom = y
        message = self.validation_error or self.notice_message
        if message:
            y += 5
            color = RED if self.validation_error else ACCENT
            for line in wrap_text(message, fonts.info, width):
                if y + fonts.info.get_linesize() > panel.bottom - 10:
                    break
                screen.blit(fonts.info.render(line, True, color), (x, y))
                y += 20

    @property
    def progress_text(self) -> str:
        count = sum(
            value != self.definition.empty for row in self.draft for value in row
        )
        return f"입력 {count}/{self.board_size**2}"

    def _end_gesture(self) -> None:
        self._painting = False
        self._finger = None

    def _press(self, pos: tuple[int, int]) -> Grid | None:
        self._painting = False
        low, high = self.definition.size_range
        self.size_focused = low != high and self.size_field_rect.collidepoint(pos)
        if self.size_focused:
            self._replace_size_text = True
            return None
        cell = self.layout.cell_at(pos)
        if cell is not None:
            self.selected_cell = cell
            row, col = cell
            value = self.draft[row][col]
            if self._symbol_active and self.layout.stacked:
                value = self.selected_symbol
                self._set_cell(cell, value)
            self._paint_value = value
            self._painting = value != self.definition.empty
            return None
        for i, button in enumerate(self.preset_buttons):
            if button.is_clicked(pos):
                self._load_preset(i)
                return None
        for delta, button in self.size_buttons:
            if button.is_clicked(pos):
                try:
                    size = int(self.size_text)
                except ValueError:
                    size = self.board_size
                self.size_text = str(max(low, min(high, size + delta)))
                self._replace_size_text = False
                return None
        for symbol, button in self.symbol_buttons:
            if button.is_clicked(pos):
                self.selected_symbol = symbol
                self._symbol_active = True
                return None
        if self.new_grid_button.is_clicked(pos):
            self._apply_size()
        elif self.copy_prompt_button.is_clicked(pos):
            self._handle_prompt_action()
        elif self.paste_button.is_clicked(pos):
            self._handle_json_action()
        elif self.start_button.is_clicked(pos):
            return self._handle_start()
        elif self.select_button.is_clicked(pos):
            self.running = False
        return None

    def _drag(self, pos: tuple[int, int]) -> None:
        if self._painting:
            cell = self.layout.cell_at(pos)
            if cell is not None:
                self.selected_cell = cell
                self._set_cell(cell, self._paint_value)

    def _handle_events(self, events: Iterable[pygame.event.Event]) -> Grid | None:
        events = tuple(events)
        if any(event.type == pygame.QUIT for event in events):
            self.running = False
            self.quit_requested = True
            self._end_gesture()
            return None
        for event in events:
            if not self.running:
                break
            if self._web_text_dialog is not None:
                continue
            if event.type == pygame.KEYDOWN:
                result = self._handle_keydown(event)
                if result is not None:
                    return result
            elif event.type == pygame.WINDOWFOCUSLOST:
                self._end_gesture()
                self.size_focused = False
            elif event.type in (
                pygame.FINGERDOWN,
                pygame.FINGERMOTION,
                pygame.FINGERUP,
            ):
                finger = getattr(event, "finger_id", 0)
                w, h = self.layout.window_size
                pos = int(event.x * w), int(event.y * h)
                if event.type == pygame.FINGERDOWN and self._finger is None:
                    self._finger = finger
                    result = self._press(pos)
                    if result is not None:
                        return result
                elif self._finger == finger:
                    if event.type == pygame.FINGERMOTION:
                        self._drag(pos)
                    elif event.type == pygame.FINGERUP:
                        self._end_gesture()
            elif not getattr(event, "touch", False):
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    result = self._press(event.pos)
                    if result is not None:
                        return result
                elif event.type == pygame.MOUSEMOTION:
                    buttons = getattr(event, "buttons", ())
                    if buttons and buttons[0]:
                        self._drag(event.pos)
                    else:
                        self._end_gesture()
                elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                    self._end_gesture()
        return None

    def _handle_keydown(self, event: pygame.event.Event) -> Grid | None:
        key = event.key
        mod = getattr(event, "mod", 0)
        if mod & (pygame.KMOD_CTRL | pygame.KMOD_GUI | pygame.KMOD_ALT):
            if key == pygame.K_v and not mod & pygame.KMOD_ALT:
                self._handle_json_action()
            return None
        if key == pygame.K_ESCAPE:
            self.running = False
            return None
        text = _KEYPAD.get(key, getattr(event, "unicode", "")) or pygame.key.name(key)
        if self.size_focused:
            if key in self.start_keys:
                self._apply_size()
            elif key == pygame.K_BACKSPACE:
                self.size_text = "" if self._replace_size_text else self.size_text[:-1]
                self._replace_size_text = False
            elif key == pygame.K_DELETE:
                self.size_text = ""
                self._replace_size_text = False
            elif key == pygame.K_TAB:
                self.size_focused = False
                if self.selected_cell is None:
                    self.selected_cell = (0, 0)
            elif len(text) == 1 and text in "0123456789":
                if self._replace_size_text:
                    self.size_text = text
                elif len(self.size_text) < 2:
                    self.size_text += text
                self._replace_size_text = False
            return None
        if key in self.start_keys:
            return self._handle_start()
        n = self.board_size
        if key in _ARROWS or key == pygame.K_TAB:
            if self.selected_cell is None:
                self.selected_cell = (0, 0)
            else:
                row, col = self.selected_cell
                if key == pygame.K_TAB:
                    step = -1 if mod & pygame.KMOD_SHIFT else 1
                    index = max(0, min(n * n - 1, row * n + col + step))
                    self.selected_cell = divmod(index, n)
                else:
                    dr, dc = _ARROWS[key]
                    self.selected_cell = (
                        max(0, min(n - 1, row + dr)),
                        max(0, min(n - 1, col + dc)),
                    )
        elif self.selected_cell is not None:
            if key in _CLEAR:
                self._set_cell(self.selected_cell, self.definition.empty)
            else:
                for symbol in self.definition.symbols:
                    if str(symbol).casefold() == text.casefold():
                        self._set_cell(self.selected_cell, symbol)
                        break
        return None

    def _set_cell(self, cell: Cell, value: int | str | None) -> None:
        r, c = cell
        row = self.draft[r]
        if row[c] == value:
            return
        changed = row[:c] + (value,) + row[c + 1 :]
        self.draft = self.draft[:r] + (changed,) + self.draft[r + 1 :]
        self.validation_error = self.notice_message = None
        save_draft(self.definition, self.draft)

    def _replace_grid(self, grid: Grid) -> None:
        changed = grid != self.draft
        self.draft = grid
        self.board_size = len(grid)
        self.size_text = str(self.board_size)
        self.selected_cell = None
        self.size_focused = False
        self.selected_symbol = self.definition.empty
        self._symbol_active = False
        self.validation_error = self.notice_message = None
        self._end_gesture()
        self._refresh_layout()
        if changed:
            save_draft(self.definition, grid)

    def _apply_size(self) -> None:
        low, high = self.definition.size_range
        text = self.size_text
        if not (
            text.isascii()
            and text.isdecimal()
            and len(text) <= 2
            and low <= int(text) <= high
        ):
            self._show_error(f"직접 입력 크기는 {low}~{high} 정수여야 합니다.")
            return
        size = int(text)
        self._replace_grid(self._blank(size))
        self.notice_message = f"빈 {size}×{size} 격자를 만들었습니다."

    def _load_preset(self, index: int) -> None:
        name = self.preset_names[index]
        self._replace_grid(self.definition.normalize(self.definition.presets[name]))
        self.notice_message = f"{name} 문제를 불러왔습니다."

    def _load_json_text(self, text: str) -> None:
        self._replace_grid(self.definition.parse(text))
        self.notice_message = "JSON을 불러왔습니다. 원본 이미지와 확인하세요."

    def _handle_prompt_action(self) -> None:
        if is_web_runtime():
            self._open_web_dialog(
                lambda: WebTextDialog(
                    title="이미지 전사 프롬프트",
                    description="아래 텍스트를 선택한 뒤 브라우저의 시스템 복사를 사용하세요.",
                    text=self.prompt,
                    editable=False,
                )
            )
        else:
            try:
                copy_text(self.prompt)
            except ClipboardError as exc:
                self._show_error(str(exc))
            else:
                self.validation_error = None
                self.notice_message = "이미지 전사용 프롬프트를 복사했습니다."

    def _handle_json_action(self) -> None:
        if is_web_runtime():
            self._open_web_dialog(
                lambda: WebTextDialog(
                    title="JSON 입력",
                    description=self.json_description,
                    text="",
                    editable=True,
                )
            )
        else:
            try:
                self._load_json_text(paste_text())
            except (ClipboardError, ValueError) as exc:
                self._show_error(str(exc))

    def _open_web_dialog(self, factory: Callable[[], WebTextDialog]) -> None:
        self._end_gesture()
        self.size_focused = False
        if self._web_text_dialog is None:
            try:
                self._web_text_dialog = factory()
            except WebTextDialogError as exc:
                self._show_error(str(exc))

    def _poll_web_text_dialog(self) -> bool:
        dialog = self._web_text_dialog
        if dialog is None:
            return False
        try:
            result = dialog.poll()
            if result is None:
                return False
            if not result.submitted:
                self._web_text_dialog = None
                return True
            try:
                self._load_json_text(result.text)
            except ValueError as error:
                dialog.show_error(str(error))
                return False
            dialog.close()
            self._web_text_dialog = None
            return True
        except WebTextDialogError as error:
            try:
                dialog.close()
            except WebTextDialogError as close_error:
                error = WebTextDialogError(f"{error} {close_error}")
            self._web_text_dialog = None
            self._show_error(str(error))
            return True

    def _close_web_text_dialog(self) -> None:
        dialog = self._web_text_dialog
        self._web_text_dialog = None
        if dialog is not None:
            try:
                dialog.close()
            except WebTextDialogError as error:
                self._show_error(str(error))

    def _handle_start(self) -> Grid:
        self.validation_error = self.notice_message = None
        self.running = False
        return self.draft

    async def run(self) -> Grid | None:
        clock = pygame.time.Clock()
        try:
            self.draw()
            while self.running:
                await next_frame(clock)
                layout_changed = self._refresh_layout()
                events = pygame.event.get()
                result = self._handle_events(events)
                if result is not None:
                    return result
                dialog_changed = self.running and self._poll_web_text_dialog()
                if self.running and (events or dialog_changed or layout_changed):
                    self.draw()
            return None
        finally:
            self._close_web_text_dialog()
