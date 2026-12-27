from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable

import pygame

from .board import draw_board
from .clipboard import ClipboardError, copy_text, paste_text
from .drafts import save_draft
from .layout import TOUCH_GAP, TOUCH_SIZE, get_board_layout, window_width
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
    APP_BACKGROUND,
    BLACK,
    CONTROL,
    CORAL,
    EDGE,
    LILAC,
    LIME,
    MUTED,
    WHITE,
    configure_display,
    get_fonts,
    wrap_text,
)
from .view import BoardView, Cell, Grid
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
    ) -> None:
        self.definition = definition
        self.title = f"{definition.title} · 문제 입력"
        self.prompt = definition.prompt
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
        self._symbol_page = 0
        self._history: deque[Grid] = deque(maxlen=50)
        self._paint_origin: Grid | None = None
        self._paint_value = definition.empty
        self._finger: int | None = None
        self._web_text_dialog: WebTextDialog | None = None
        self.validation_error: str | None = None
        self.notice_message = None
        self.running = True
        self.quit_requested = False
        self._projected_draft: Grid | None = None
        self._layout_key = None
        self._refresh_layout()

    def _blank(self, size: int) -> Grid:
        return ((self.definition.empty,) * size,) * size

    def _refresh_layout(self) -> bool:
        viewport = browser_viewport()
        key = (self.board_size, window_width(viewport))
        if key == self._layout_key:
            return False
        layout = get_board_layout(self.board_size, viewport)
        self.layout = layout
        self._layout_key = key
        self.panel_inner_x = layout.panel_rect.x + 18
        self.panel_inner_width = layout.panel_rect.width - 36
        self.screen = configure_display(layout.window_size, self.title)
        self.fonts = get_fonts(number_size=layout.number_font_size)
        self._init_buttons()
        self._end_gesture()
        return True

    def _init_buttons(self) -> None:
        x, width = self.panel_inner_x, self.panel_inner_width
        top = self.layout.panel_rect.top
        h, gap = TOUCH_SIZE, TOUCH_GAP

        def button(left, y, w, label):
            return Button.secondary(
                pygame.Rect(left, y, w, h), label, self.fonts.button
            )

        self.select_button = header_action(self.screen, self.fonts, "퍼즐 선택")
        self.page_buttons = []
        symbols = self.definition.symbols
        if len(symbols) > 9:
            tab_width = 52
            tab_gap = 4
            tabs_left = x + width - (3 * tab_width + 2 * tab_gap)
            for i in range(0, len(symbols), 9):
                group = symbols[i : i + 9]
                left = tabs_left + (i // 9) * (tab_width + tab_gap)
                self.page_buttons.append(
                    button(left, top + 12, tab_width, f"{group[0]}–{group[-1]}")
                )
        self._init_keypad()
        self.undo_button = button(x, top + 178, 100, "되돌리기")
        self.start_button = Button(
            pygame.Rect(x + 108, top + 178, width - 108, h),
            "풀이 시작",
            LIME,
            self.fonts.button,
            text_color=BLACK,
            icon="play",
        )
        self.preset_buttons = []
        w = (width - 2 * gap) // 3
        for i, name in enumerate(self.preset_names):
            row, col = divmod(i, 3)
            self.preset_buttons.append(
                button(x + col * (w + gap), top + 326 + row * (h + gap), w, name)
            )

        y = top + 438
        self.size_buttons = []
        self.size_field_rect = pygame.Rect(0, 0, 0, 0)
        low, high = self.definition.size_range
        if low != high:
            self.size_field_rect = pygame.Rect(x + 52, y, 48, h)
            self.size_buttons = [
                (-1, button(x, y, h, "−")),
                (1, button(x + 108, y, h, "+")),
            ]
        self.new_grid_button = button(x + 160, y, width - 160, "빈 격자 만들기")
        w = (width - gap) // 2
        copy, paste = (
            ("프롬프트 보기", "JSON 입력")
            if is_web_runtime()
            else ("프롬프트 복사", "JSON 붙여넣기")
        )
        self.copy_prompt_button = Button.secondary(
            pygame.Rect(x, top + 498, w, h), copy, self.fonts.caption
        )
        self.paste_button = Button.secondary(
            pygame.Rect(x + w + gap, top + 498, w, h), paste, self.fonts.caption
        )

    def _init_keypad(self) -> None:
        start = self._symbol_page * 9
        symbols = self.definition.symbols[start : start + 9]
        self.symbol_buttons = []
        w = (self.panel_inner_width - 4 * TOUCH_GAP) // 5
        for i, value in enumerate((*symbols, self.definition.empty)):
            erase = value == self.definition.empty
            row, col = divmod(9 if erase else i, 5)
            rect = pygame.Rect(
                self.panel_inner_x + col * (w + TOUCH_GAP),
                self.layout.panel_rect.top + 66 + row * (TOUCH_SIZE + TOUCH_GAP),
                w,
                TOUCH_SIZE,
            )
            button = Button.secondary(
                rect,
                "삭제" if erase else str(value),
                self.fonts.button if erase else self.fonts.heading,
            )
            self.symbol_buttons.append((value, button))

    def _show_error(self, message: str) -> None:
        self.validation_error = message
        self.notice_message = None

    def _project(self) -> BoardView:
        if self.draft is not self._projected_draft:
            self._projection = self.definition.editor_view(self.draft)
            self._projected_draft = self.draft
        return self._projection

    def draw(self) -> None:
        self.screen.fill(APP_BACKGROUND)
        draw_header(
            self.screen,
            self.fonts,
            self.definition.title,
            "문제 입력",
            self.select_button,
        )
        view = self._project()
        draw_board(self.screen, self.layout, view, self.fonts, self.selected_cell)
        draw_coordinates(
            self.screen,
            self.layout,
            self.fonts,
            self.selected_cell or (None, None),
            LILAC,
        )
        self._draw_panel(view)
        pygame.display.flip()

    def _draw_panel(self, view: BoardView | None = None) -> None:
        if not self.layout.stacked:
            keys = "A–Z" if self.page_buttons else "1–9"
            hint = self.fonts.info.render(
                f"{keys} 입력     0 삭제     Tab 이동     Ctrl+Z 되돌리기     Enter 풀이",
                True,
                MUTED,
            )
            self.screen.blit(
                hint,
                hint.get_rect(
                    midtop=(
                        self.layout.board_rect.centerx,
                        self.layout.board_rect.bottom + 22,
                    )
                ),
            )
        screen, fonts = self.screen, self.fonts
        panel = self.layout.panel_rect
        x, width = self.panel_inner_x, self.panel_inner_width
        draw_panel(screen, pygame.Rect(panel.left, panel.top, panel.width, 275))
        draw_panel(
            screen,
            pygame.Rect(panel.left, panel.top + 287, panel.width, panel.height - 287),
        )
        top = panel.top
        heading = "영역 입력" if self.page_buttons else "숫자 입력"
        screen.blit(fonts.heading.render(heading, True, WHITE), (x, top + 12))
        screen.blit(fonts.info.render(self.progress_text, True, MUTED), (x, top + 37))
        for i, button in enumerate(self.page_buttons):
            button.draw(screen, selected=self._symbol_page == i, quiet=True)
        swatches = {}
        if self.page_buttons:
            if view is None:
                view = self._project()
            swatches = {
                cell.marks[0].text: cell.background
                for row in view.cells
                for cell in row
                if cell.marks
            }
        for symbol, button in self.symbol_buttons:
            selected = self._symbol_active and self.selected_symbol == symbol
            button.draw(screen, selected=selected, swatch=swatches.get(symbol))
        self.undo_button.enabled = bool(self._history)
        self.undo_button.draw(screen)
        self.start_button.draw(screen)

        message = self.validation_error or self.notice_message or self._input_hint()
        color = (
            CORAL if self.validation_error else LILAC if self.notice_message else MUTED
        )
        lines = wrap_text(message, fonts.info, width)
        line_height = 16 if len(lines) >= 3 else 18
        start = top + 249 - (min(len(lines), 3) * line_height) // 2
        for i, line in enumerate(lines[:3]):
            screen.blit(
                fonts.info.render(line, True, color), (x, start + i * line_height)
            )
        screen.blit(fonts.heading.render("예제 문제", True, WHITE), (x, top + 296))
        for name, button in zip(self.preset_names, self.preset_buttons, strict=True):
            button.draw(screen, selected=self.draft == self.definition.presets[name])
        if self.size_buttons:
            for _, button in self.size_buttons:
                button.draw(screen)
            field = self.size_field_rect
            pygame.draw.rect(screen, CONTROL, field, border_radius=8)
            pygame.draw.rect(
                screen,
                LIME if self.size_focused else EDGE,
                field,
                2 if self.size_focused else 1,
                border_radius=8,
            )
            value = fonts.heading.render(self.size_text, True, WHITE)
            screen.blit(value, value.get_rect(center=field.center))
        else:
            label = fonts.body.render("9 × 9 스도쿠", True, MUTED)
            screen.blit(
                label, label.get_rect(midleft=(x, self.new_grid_button.rect.centery))
            )
        self.new_grid_button.draw(screen)
        pygame.draw.line(screen, EDGE, (x, top + 490), (x + width, top + 490))
        self.copy_prompt_button.draw(screen, quiet=True)
        self.paste_button.draw(screen, quiet=True)

    def _input_hint(self) -> str:
        if self._symbol_active:
            name = (
                "삭제"
                if self.selected_symbol == self.definition.empty
                else str(self.selected_symbol)
            )
            return f"{name} 선택 중  ·  칸을 누르거나 드래그하세요."
        if self.selected_cell is not None:
            row, col = self.selected_cell
            return f"{row + 1}행 {col + 1}열  ·  넣을 값을 선택하세요."
        hint = (
            "같은 영역은 같은 글자로 채우세요."
            if self.page_buttons
            else "빈칸을 누른 뒤 숫자를 선택하세요."
        )
        if not self._history and not any(
            value != self.definition.empty for row in self.draft for value in row
        ):
            hint += "\n아래 예제로도 시작할 수 있어요."
        return hint

    @property
    def progress_text(self) -> str:
        count = sum(
            value != self.definition.empty for row in self.draft for value in row
        )
        if self.definition.key == "sudoku":
            return f"입력한 숫자 {count}개"
        return f"{self.board_size}×{self.board_size} · {count}/{self.board_size**2}칸"

    def _end_gesture(self) -> None:
        self._paint_origin = None
        self._finger = None

    def _press(self, pos: tuple[int, int]) -> Grid | None:
        self._paint_origin = None
        low, high = self.definition.size_range
        self.size_focused = low != high and self.size_field_rect.collidepoint(pos)
        if self.size_focused:
            self._replace_size_text = True
            return None
        cell = self.layout.cell_at(pos)
        if cell is not None:
            self.notice_message = None
            self.selected_cell = cell
            row, col = cell
            value = self.draft[row][col]
            if self._symbol_active:
                value = self.selected_symbol
            elif value == self.definition.empty:
                return None
            self._paint_origin = self.draft
            self._paint_value = value
            if self._symbol_active:
                self._set_cell(cell, value)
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
                self.notice_message = "빈 격자 만들기를 누르면 크기가 바뀝니다."
                return None
        for page, button in enumerate(self.page_buttons):
            if button.is_clicked(pos):
                if self._symbol_active:
                    self.selected_cell = None
                self._symbol_page = page
                self._symbol_active = False
                self._init_keypad()
                return None
        for symbol, button in self.symbol_buttons:
            if button.is_clicked(pos):
                if self.selected_cell is not None and not self._symbol_active:
                    self._set_cell(self.selected_cell, symbol)
                else:
                    self._symbol_active = not (
                        self._symbol_active and self.selected_symbol == symbol
                    )
                    self.selected_symbol = symbol
                self.selected_cell = None
                self.notice_message = None
                return None
        if self.undo_button.is_clicked(pos):
            self._undo()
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
        if self._paint_origin is None:
            return
        cell = self.layout.cell_at(pos)
        if cell is not None:
            self._set_cell(cell, self._paint_value, drag=True)
        self.selected_cell = cell

    def _handle_events(self, events: Iterable[pygame.event.Event]) -> Grid | None:
        events = tuple(events)
        if any(event.type == pygame.QUIT for event in events):
            self.running = False
            self.quit_requested = True
            self._end_gesture()
            return None
        for event in events:
            if not self.running or self._web_text_dialog is not None:
                break
            result = None
            if event.type == pygame.KEYDOWN:
                result = self._handle_keydown(event)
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
                elif self._finger == finger:
                    self._drag(pos)
                    if event.type == pygame.FINGERUP:
                        self._end_gesture()
            elif not getattr(event, "touch", False):
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    result = self._press(event.pos)
                elif event.type == pygame.MOUSEMOTION:
                    buttons = getattr(event, "buttons", ())
                    if buttons and buttons[0]:
                        self._drag(event.pos)
                    else:
                        self._end_gesture()
                elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                    self._drag(event.pos)
                    self._end_gesture()
            if result is not None:
                return result
        return None

    def _handle_keydown(self, event: pygame.event.Event) -> Grid | None:
        key = event.key
        mod = getattr(event, "mod", 0)
        if mod & pygame.KMOD_ALT:
            return None
        if mod & (pygame.KMOD_CTRL | pygame.KMOD_GUI):
            if key == pygame.K_v:
                self._handle_json_action()
            elif key == pygame.K_z and not self.size_focused:
                self._undo()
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
        self._symbol_active = False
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

    def _undo(self) -> None:
        if self._history:
            self._replace_grid(self._history.pop(), remember=False)
            self.notice_message = "마지막 변경을 되돌렸습니다."

    def _set_cell(
        self, cell: Cell, value: int | str | None, *, drag: bool = False
    ) -> None:
        row, col = cell
        if self.draft[row][col] == value and (not drag or cell == self.selected_cell):
            return
        cells = [cell]
        # A fast drag can skip motion events. Only fill straight gaps.
        if drag and self.selected_cell is not None:
            r, c = self.selected_cell
            if r == row:
                cells.extend((row, x) for x in range(min(c, col) + 1, max(c, col)))
            elif c == col:
                cells.extend((y, col) for y in range(min(r, row) + 1, max(r, row)))

        rows = list(self.draft)
        for r, c in cells:
            values = rows[r]
            if values[c] != value:
                rows[r] = values[:c] + (value,) + values[c + 1 :]
        remember = not drag or self.draft is self._paint_origin
        self._update_draft(tuple(rows), remember=remember)

    def _update_draft(self, grid: Grid, *, remember: bool) -> None:
        if grid == self.draft:
            return
        if remember:
            self._history.append(self.draft)
        self.draft = grid
        self.validation_error = self.notice_message = None
        save_draft(self.definition, grid)

    def _replace_grid(self, grid: Grid, *, remember: bool = True) -> None:
        self._update_draft(grid, remember=remember)
        self.board_size = len(grid)
        self.size_text = str(self.board_size)
        self.selected_cell = None
        self.size_focused = False
        self.selected_symbol = self.definition.empty
        self._symbol_active = False
        self.validation_error = self.notice_message = None
        self._end_gesture()
        self._refresh_layout()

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
                    description="프롬프트를 복사해 퍼즐 이미지와 함께 AI에 보내세요. 받은 답은 JSON 입력에서 불러올 수 있어요.",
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
                    description="복사한 퍼즐 JSON을 붙여넣고 불러오기를 누르세요.",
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
        self._end_gesture()
        self.validation_error = self.notice_message = None
        self.running = False
        return self.draft

    async def run(self) -> Grid | None:
        self.running = True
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
