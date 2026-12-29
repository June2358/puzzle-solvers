# Puzzle Solvers

MEOW Queens와 Sudoku 문제를 입력하고 풀이 과정을 단계별로 재생합니다.

## 빠른 시작

**[웹에서 열기](https://june2358.github.io/puzzle-solvers/)** · [MEOW Queens](https://june2358.github.io/puzzle-solvers/meow/) · [Sudoku](https://june2358.github.io/puzzle-solvers/sudoku/)

Windows에서는 uv를 설치한 뒤 `run.cmd`를 더블클릭하세요. `run.cmd meow` 또는 `run.cmd sudoku`로 원하는 퍼즐을 바로 열 수도 있습니다.

터미널에서는 저장소 루트에서 실행하세요.

```sh
uv run --locked python main.py
```

## 입력과 재생

| 작업 | 조작 |
| --- | --- |
| 한 칸 입력 | 칸을 누른 뒤 키패드에서 값을 선택합니다. |
| 여러 칸 입력 | 값을 먼저 고르고 칸을 누르거나 드래그합니다. 같은 값을 다시 누르면 선택이 풀립니다. |
| 되돌리기 | 편집 중 `Ctrl+Z`(Mac은 `⌘Z`)로 최대 50회까지 되돌립니다. |
| 풀이 단계 이동 | 재생 중 진행 막대를 누르거나 드래그합니다. |
| 이전 화면 | `Esc`를 누르면 재생 중에는 편집기로, 편집 중에는 퍼즐 선택 화면으로 돌아갑니다. |

앱을 열어 둔 동안에는 퍼즐을 바꿔도 각 모드의 초안이 유지됩니다.
