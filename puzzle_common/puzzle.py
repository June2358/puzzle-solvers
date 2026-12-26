"""Puzzle definitions supply semantics and data, never screen implementations."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from .engine import SolveResult
from .presentation import FrameKind, PlaybackFrame
from .view import BoardView, FrameData, Grid, PlaybackDetails


@dataclass(frozen=True, slots=True)
class PuzzleDefinition:
    key: str
    title: str
    symbols: tuple[int | str, ...]
    empty: int | None
    default_size: int
    size_range: tuple[int, int]
    prompt: str
    presets: Mapping[str, Grid]
    normalize: Callable[[object], Grid]
    parse: Callable[[str], Grid]
    solve: Callable[[Grid], SolveResult]
    frame_data: Callable[[Grid, PlaybackFrame], FrameData]
    validate_frame: Callable[[Grid, PlaybackFrame], None]
    editor_view: Callable[[Grid], BoardView]
    build_board: Callable[[Grid, PlaybackFrame, FrameData], BoardView]
    build_details: Callable[[PlaybackFrame, SolveResult, FrameData], PlaybackDetails]

    def frame_view(self, grid: Grid, frame: PlaybackFrame) -> BoardView:
        return self.build_board(grid, frame, self.frame_data(grid, frame))

    def describe(
        self, grid: Grid, frame: PlaybackFrame, result: SolveResult
    ) -> PlaybackDetails:
        return self.build_details(frame, result, self.frame_data(grid, frame))

    def validate_frames(self, grid: Grid, frames: tuple[PlaybackFrame, ...]) -> None:
        grid = self.normalize(grid)
        if not frames:
            raise ValueError("풀이 기록이 비어 있습니다.")
        for frame in frames:
            self.validate_frame(grid, frame)
        if frames[0].kind is not FrameKind.START:
            raise ValueError("풀이 기록은 초기 상태에서 시작해야 합니다.")
