"""Build the production PyScript site with one shared application bundle."""

import shutil
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BUILD_ROOT = PROJECT_ROOT / "build"
WEB_OUTPUT = BUILD_ROOT / "web"
RUNTIME_PACKAGES = ("puzzle_common", "meow", "sudoku")


def _clear_build_directory(path: Path) -> None:
    """Remove one known build subtree without allowing broader deletion."""
    resolved = path.resolve()
    build_root = BUILD_ROOT.resolve()
    if (
        build_root != PROJECT_ROOT.resolve() / "build"
        or path != WEB_OUTPUT
        or resolved != path.absolute()
        or resolved != build_root / "web"
    ):
        raise RuntimeError(
            f"지정된 빌드 하위 디렉터리만 삭제할 수 있습니다: {resolved}"
        )
    if resolved.is_dir():
        shutil.rmtree(resolved)


def _runtime_files() -> list[Path]:
    """Validate runtime sources before replacing the previous site."""
    entry_point = PROJECT_ROOT / "main.py"
    if not entry_point.is_file():
        raise FileNotFoundError(
            f"애플리케이션 진입점을 찾을 수 없습니다: {entry_point}"
        )
    sources = [entry_point]
    for name in RUNTIME_PACKAGES:
        package = PROJECT_ROOT / name
        if not package.is_dir():
            raise FileNotFoundError(
                f"애플리케이션 패키지를 찾을 수 없습니다: {package}"
            )
        sources.append(package)
        sources.extend(
            path
            for path in package.rglob("*")
            if not any(
                part == "__pycache__" or part.endswith((".pyc", ".pyo"))
                for part in path.relative_to(package).parts
            )
        )
    project_root = PROJECT_ROOT.resolve()
    for path in sources:
        if not path.resolve(strict=True).is_relative_to(project_root):
            raise RuntimeError(
                f"프로젝트 밖의 런타임 파일을 포함할 수 없습니다: {path}"
            )
    return sorted(path for path in sources if path.is_file())


def build_web() -> None:
    """Package the validated runtime once for the root PyScript site."""
    runtime_files = _runtime_files()
    _clear_build_directory(WEB_OUTPUT)
    WEB_OUTPUT.mkdir(parents=True)
    with ZipFile(WEB_OUTPUT / "runtime.zip", "w", ZIP_DEFLATED) as archive:
        for path in runtime_files:
            archive.write(path, path.relative_to(PROJECT_ROOT).as_posix())
    (WEB_OUTPUT / "index.html").write_text(
        """<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>퍼즐 솔버</title>
  <meta name="theme-color" content="#111420">
  <link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='6' fill='%23111420'/%3E%3Cpath stroke='%23bfb3ff' stroke-width='7' stroke-dasharray='7 2' d='M3 7h26M3 16h26M3 25h26'/%3E%3Cpath fill='%23c5f870' d='M12 12h7v7h-7z'/%3E%3C/svg%3E">
  <link rel="preload" href="./runtime.zip" as="fetch" crossorigin>
  <link rel="stylesheet" href="https://pyscript.net/releases/2026.7.3/core.css">
  <script type="module" src="https://pyscript.net/releases/2026.7.3/core.js"></script>
  <style>
    :root { color-scheme: dark; scrollbar-color: #454f68 #111420; }
    ::selection { background: #bfb3ff; color: #111420; }
    :focus-visible { outline: 2px solid #bfb3ff; outline-offset: 2px; }
    body { margin: 0; min-height: 100dvh; background: #111420;
           display: grid; place-items: center; }
    canvas { display: block; max-width: 100%; height: auto; touch-action: pan-y; }
    #loading { position: fixed; inset: 0; display: grid; place-content: center;
               justify-items: center; text-align: center; color: #b6c1d7;
               font: 500 16px/1.6 system-ui, sans-serif; }
    #loading strong { font-size: 30px; color: white; margin: 16px 0 4px; }
    .tiles { display: grid; grid-template-columns: repeat(3, 16px); gap: 4px; }
    .tiles i { height: 16px; border-radius: 4px; background: white; }
    .tiles i:nth-child(even) { background: #bfb3ff; }
    .tiles i:nth-child(5) { background: #c5f870; }
    @media (prefers-reduced-motion: no-preference) {
      .tiles i { animation: breathe 1.5s ease-in-out infinite; }
      .tiles i:nth-child(even) { animation-delay: .15s; }
      .tiles i:nth-child(5) { animation-delay: .3s; }
      @keyframes breathe { 50% { opacity: .5; transform: scale(.8); } }
    }
    #retry { margin-top: 18px; }
    #retry a { display: inline-block; padding: 10px 18px; color: #111420;
               text-decoration: none; background: #c5f870; border-radius: 10px; }
    #puzzle-text-dialog-overlay button { cursor: pointer; }
    #puzzle-text-dialog-overlay button:hover { filter: brightness(1.12); }
    #puzzle-text-dialog-overlay button:active { filter: brightness(.85); }
    #puzzle-text-dialog-textarea[aria-invalid=true] { outline-color: #ff9f97; }
  </style>
</head>
<body>
  <div id="loading" role="status">
    <span class="tiles" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i></span>
    <strong>퍼즐 솔버</strong>
    풀이 도구를 준비하고 있어요
    <div id="retry" hidden><a href="">다시 시도</a></div>
  </div>
  <canvas id="canvas" tabindex="-1" aria-label="퍼즐 솔버"></canvas>
  <script>
    {
      setTimeout(() => document.getElementById("retry")?.removeAttribute("hidden"), 15000);
      const canvas = document.getElementById("canvas");
      // Keep modal keys out of SDL. The browser handles typing and button activation.
      function dialogKey(event) {
        const dialog = document.getElementById("puzzle-text-dialog-overlay");
        if (!dialog) return;
        event.stopImmediatePropagation();
        if (event.type !== "keydown" || event.isComposing) return;
        if (event.key === "Escape") {
          event.preventDefault();
          dialog.dataset.action = "cancel";
        } else if (event.key === "Tab") {
          const fields = dialog.querySelectorAll("textarea, button");
          const first = fields[0], last = fields[fields.length - 1];
          if (!dialog.contains(event.target) || event.target === (event.shiftKey ? first : last)) {
            event.preventDefault();
            (event.shiftKey ? last : first).focus();
          }
        }
      }
      for (const name of ["keydown", "keypress", "keyup"]) {
        window.addEventListener(name, dialogKey, true);
      }
      document.addEventListener("click", async event => {
        const button = event.target.closest("#puzzle-text-dialog-overlay button[data-action]");
        if (!button) return;
        if (button.dataset.action !== "copy") {
          document.getElementById("puzzle-text-dialog-overlay").dataset.action = button.dataset.action;
          return;
        }
        const text = document.getElementById("puzzle-text-dialog-textarea");
        try {
          await navigator.clipboard.writeText(text.value);
          button.textContent = "복사 완료";
        } catch {
          if (!text.isConnected) return;
          text.focus();
          text.select();
          button.textContent = "직접 복사해 주세요";
        }
      });
      new MutationObserver(() => {
        if (canvas.getAttribute("aria-label") === document.title) return;
        canvas.setAttribute("aria-label", document.title);
        window.scrollTo(0, 0);
      }).observe(document.querySelector("title"), {childList: true});
      const scrollable = () => canvas.getBoundingClientRect().height > innerHeight;
      window.addEventListener("wheel", event => {
        if (event.target === canvas && scrollable()) event.stopImmediatePropagation();
      }, {capture: true, passive: true});

      function isHorizontalDrag(start, move) {
        if (!move.cancelable || move.touches.length !== 1) return false;
        const from = start.touches[0], to = move.touches[0];
        const dx = Math.abs(to.clientX - from.clientX);
        const dy = Math.abs(to.clientY - from.clientY);
        return dx >= 8 && dx > dy;
      }

      // Delay SDL input until we can distinguish a drag from a page scroll.
      let pendingStart = null;
      function routeTouch(event) {
        if (event.target !== canvas || event === pendingStart) return;
        if (event.type === "touchstart") pendingStart = scrollable() ? event : null;
        if (!pendingStart) return;
        if (event.type === "touchmove" && isHorizontalDrag(pendingStart, event)) {
          event.preventDefault();
          canvas.dispatchEvent(pendingStart);
          pendingStart = null;
          return;
        }
        event.stopImmediatePropagation();
        if (!event.touches.length) pendingStart = null;
      }
      for (const name of ["touchstart", "touchmove", "touchend", "touchcancel"]) {
        window.addEventListener(name, routeTouch, {capture: true, passive: name !== "touchmove"});
      }
    }
  </script>
  <script type="py-game" config='{"files":{"./runtime.zip":"./*"}}'>
from js import document
from puzzle_common.app import run_app

document.getElementById("loading").remove()
await run_app()
  </script>
</body>
</html>
""",
        encoding="utf-8",
    )
    for key in ("meow", "sudoku"):
        redirect = WEB_OUTPUT / key
        redirect.mkdir()
        target = f"../?puzzle={key}"
        (redirect / "index.html").write_text(
            '<!doctype html>\n<html lang="ko">\n<meta charset="utf-8">\n'
            f'<meta http-equiv="refresh" content="0;url={target}">\n'
            f'<title>퍼즐 솔버</title>\n<a href="{target}">퍼즐 열기</a>\n</html>\n',
            encoding="utf-8",
        )
    legacy = WEB_OUTPUT / "pyscript"
    legacy.mkdir()
    (legacy / "index.html").write_text(
        '<!doctype html>\n<html lang="ko">\n<meta charset="utf-8">\n'
        "<title>퍼즐 솔버</title>\n"
        '<script>location.replace("../" + location.search)</script>\n'
        '<a href="../">퍼즐 열기</a>\n</html>\n',
        encoding="utf-8",
    )
    print(f"PyScript site ready: {WEB_OUTPUT}")


if __name__ == "__main__":
    build_web()
