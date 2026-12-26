"""One playback traversal over native engine records for every puzzle."""

from collections.abc import Iterator
from dataclasses import dataclass, replace
from enum import StrEnum

from .engine import LogicRun, LogicStatus, SolveResult
from .ui_style import Color
from .view import EffectGroups, FrameData, PlaybackDetails


class FrameKind(StrEnum):
    START = "start"
    DEDUCTION = "deduction"
    LOGIC_END = "logic_end"
    PROBING_SELECT = "probing_select"
    PROBE_START = "probe_start"
    PROBE_END = "probe_end"
    RESTORE = "restore"
    REFUTATION = "refutation"
    SEARCH = "search"
    FINAL = "final"


@dataclass(frozen=True, slots=True)
class PlaybackFrame[Snapshot, Deduction, Decision, Witness]:
    """Native state and event context; puzzle views supply words and drawings."""

    kind: FrameKind
    snapshot: Snapshot
    deduction: Deduction | None = None
    assumption: Decision | None = None
    status: LogicStatus | None = None
    contradiction: Witness | None = None
    candidates: tuple[Decision, ...] = ()
    probe_index: int = 0
    before: Snapshot | None = None

    @property
    def active_assumption(self) -> Decision | None:
        return (
            None
            if self.kind in (FrameKind.RESTORE, FrameKind.REFUTATION)
            else self.assumption
        )


def _deduction_frames[Snapshot, Deduction, Decision, Witness](
    logic: LogicRun[Snapshot, Deduction, Witness],
    assumption: Decision | None = None,
    *,
    refuted_assumption: Decision | None = None,
) -> Iterator[PlaybackFrame[Snapshot, Deduction, Decision, Witness]]:
    for index, step in enumerate(logic.steps):
        refutation = index == 0 and refuted_assumption is not None
        yield PlaybackFrame(
            kind=FrameKind.REFUTATION if refutation else FrameKind.DEDUCTION,
            snapshot=step.after,
            before=step.before,
            deduction=step.deduction,
            assumption=refuted_assumption if refutation else assumption,
        )


def _logic_end[Snapshot, Deduction, Decision, Witness](
    logic: LogicRun[Snapshot, Deduction, Witness],
) -> PlaybackFrame[Snapshot, Deduction, Decision, Witness]:
    return PlaybackFrame(
        FrameKind.LOGIC_END,
        logic.final_state,
        status=logic.status,
        contradiction=logic.contradiction,
    )


def build_frames[Snapshot, Deduction, Decision, Witness](
    result: SolveResult[Snapshot, Deduction, Decision, Witness],
) -> tuple[PlaybackFrame[Snapshot, Deduction, Decision, Witness], ...]:
    """Show deduction, probing, restoration and finalization in one fixed order."""
    run = result.run
    initial = run.initial_logic_result
    frames = [PlaybackFrame(FrameKind.START, initial.initial_state)]
    frames.extend(_deduction_frames(initial))
    frames.append(_logic_end(initial))

    for round_ in run.probing_rounds:
        frames.append(
            PlaybackFrame(
                FrameKind.PROBING_SELECT, round_.before, candidates=round_.candidates
            )
        )
        for index, probe in enumerate(round_.probes, 1):
            logic = probe.logic_result
            start = PlaybackFrame(
                FrameKind.PROBE_START,
                logic.initial_state,
                assumption=probe.assumption,
                candidates=round_.candidates,
                probe_index=index,
            )
            frames.append(start)
            frames.extend(_deduction_frames(logic, probe.assumption))
            frames.append(
                replace(
                    start,
                    kind=FrameKind.PROBE_END,
                    snapshot=logic.final_state,
                    status=logic.status,
                    contradiction=logic.contradiction,
                )
            )
            if logic.status is not LogicStatus.SOLVED:
                frames.append(
                    replace(
                        start,
                        kind=FrameKind.RESTORE,
                        snapshot=round_.before,
                        status=logic.status,
                    )
                )
        if round_.elimination is not None:
            frames.extend(
                _deduction_frames(
                    round_.elimination,
                    refuted_assumption=round_.probes[-1].assumption,
                )
            )
            frames.append(_logic_end(round_.elimination))

    if run.used_backtrack_search:
        frames.append(
            PlaybackFrame(
                FrameKind.SEARCH,
                result.root_state,
                candidates=run.probing_rounds[-1].candidates,
            )
        )
    frames.append(
        PlaybackFrame(
            FrameKind.FINAL,
            result.solution if result.solution is not None else result.root_state,
        )
    )
    return tuple(frames)


def describe_frame(
    frame: PlaybackFrame,
    result: SolveResult,
    data: FrameData,
    *,
    decision: str,
    probe_description: str,
    effects: EffectGroups,
    region_colors: tuple[Color, ...] = (),
) -> PlaybackDetails:
    """Add the shared playback narrative to a puzzle's explanation."""
    headline = ""
    if frame.deduction is not None:
        if frame.kind is FrameKind.REFUTATION:
            headline = "가정한 후보를 제외해요"
        title = "귀류 결론" if frame.kind is FrameKind.REFUTATION else "논리 기법"
        reason = data.reason or data.technique
    elif frame.kind is FrameKind.START:
        title, reason = "초기 상태", "입력한 문제에서 논리 풀이를 시작합니다."
    elif frame.kind is FrameKind.PROBING_SELECT:
        headline = "가정할 후보를 골라요" if frame.candidates else "탐색으로 넘어가요"
        title = "가정 후보 선택"
        reason = (
            f"{probe_description} 대상 {len(frame.candidates)}개를 순서대로 살펴봅니다."
            if frame.candidates
            else "실행할 가정 후보가 없어 탐색으로 넘어갑니다."
        )
    elif frame.kind is FrameKind.PROBE_START:
        headline = "한 가지를 가정해요"
        title, reason = (
            "한 단계 가정",
            "주황색으로 표시한 칸이 맞다고 가정해요. 다른 가정을 더하지 않고 규칙만 적용해 모순이 생기는지 살펴봐요.",
        )
    elif frame.kind is FrameKind.RESTORE:
        headline = "가정 전으로 돌아가요"
        title = "원래 상태 복원"
        reason = f"{decision} 가정을 마치고 원래 상태로 돌아갑니다. "
        reason += (
            "모순이 생겼으니 이 후보를 제외할 수 있어요."
            if frame.status is LogicStatus.CONTRADICTION
            else "아직 틀렸다는 근거가 없어 이 후보는 남겨 둬요."
        )
    elif frame.kind in (FrameKind.LOGIC_END, FrameKind.PROBE_END):
        if frame.status is LogicStatus.CONTRADICTION:
            title, reason = "모순", data.contradiction
        elif frame.status is LogicStatus.SOLVED:
            title, reason = "논리 완료", "추가 가정 없이 해 하나를 완성했습니다."
        else:
            title = "논리 정체"
            headline = "아직 결론을 낼 수 없어요"
            reason = (
                "모순은 없지만 풀이도 끝나지 않았어요. 이 가정만으로는 정답인지 알 수 없어요."
                if frame.kind is FrameKind.PROBE_END
                else "지금 적용할 수 있는 추론을 모두 마쳤어요. 남은 후보를 하나씩 가정할 수 있는지 살펴봐요."
            )
    elif frame.kind is FrameKind.SEARCH:
        headline = "남은 경우를 탐색해요"
        title, reason = (
            "백트래킹 전환",
            "한 단계 가정만으로는 해결되지 않았어요. 후보를 하나씩 넣어 보고, 모순이 생기면 되돌아가 다른 후보를 시도해요.\n\n다음 단계에서 탐색 결과를 보여 줘요.",
        )
    elif result.outcome.value == "unsolvable":
        title, reason = "해 없음", "현재 입력으로 가능한 해가 없습니다."
    else:
        title = "풀이 완료"
        reason = (
            "해가 둘 이상 존재합니다. 표시한 보드는 가능한 해 중 하나입니다."
            if result.outcome.value == "multiple"
            else "유일한 해를 확인했습니다."
        )
    counted_effects = []
    for label, items in effects:
        if items:
            unique_items = tuple(dict.fromkeys(items))
            counted_effects.append((f"{label} · {len(unique_items)}", unique_items))
    return PlaybackDetails(
        title=title,
        headline=headline,
        reason=reason or title,
        effects=tuple(counted_effects),
        technique=data.technique,
        assumption=decision if frame.active_assumption is not None else "",
        region_colors=region_colors,
    )
