import shutil
from zipfile import ZipFile

import pytest

from scripts import build_web


def _configure_fake_project(monkeypatch, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "main.py").write_text("import pygame\n", encoding="utf-8")
    for name in ("meow", "sudoku", "puzzle_common"):
        package = project / name
        package.mkdir()
        (package / "__init__.py").write_text("", encoding="utf-8")
        (package / "data.json").write_text("{}", encoding="utf-8")
    fonts = project / "puzzle_common/assets/fonts"
    fonts.mkdir(parents=True)
    for name in (
        "Pretendard-Regular.otf",
        "Pretendard-SemiBold.otf",
        "OFL-Pretendard.txt",
    ):
        (fonts / name).write_bytes(name.encode())
    monkeypatch.setattr(build_web, "PROJECT_ROOT", project)
    monkeypatch.setattr(build_web, "BUILD_ROOT", project / "build")
    monkeypatch.setattr(build_web, "WEB_OUTPUT", project / "build/web")
    return project


def test_web_bundle_includes_both_puzzles_and_preserves_compatibility_redirects(
    monkeypatch, tmp_path
):
    project = _configure_fake_project(monkeypatch, tmp_path)
    for name in ("meow", "sudoku", "puzzle_common"):
        cache = project / name / "__pycache__"
        cache.mkdir()
        (cache / "module.pyc").write_bytes(b"cache")
        (project / name / "module.pyo").write_bytes(b"cache")
    sibling = project / "build/unrelated"
    sibling.mkdir(parents=True)
    (sibling / "keep.txt").write_text("keep")

    web = project / "build/web"
    web.mkdir(parents=True)
    (web / "pyscript.toml").write_text("stale")
    (project / "secret.txt").write_text("not runtime")

    build_web.build_web()

    assert (sibling / "keep.txt").is_file()
    assert {
        path.relative_to(web).as_posix() for path in web.rglob("*") if path.is_file()
    } == {
        "index.html",
        "runtime.zip",
        "meow/index.html",
        "sudoku/index.html",
        "pyscript/index.html",
    }
    with ZipFile(web / "runtime.zip") as archive:
        assert set(archive.namelist()) == {
            "main.py",
            "meow/__init__.py",
            "meow/data.json",
            "sudoku/__init__.py",
            "sudoku/data.json",
            "puzzle_common/__init__.py",
            "puzzle_common/data.json",
            "puzzle_common/assets/fonts/Pretendard-Regular.otf",
            "puzzle_common/assets/fonts/Pretendard-SemiBold.otf",
            "puzzle_common/assets/fonts/OFL-Pretendard.txt",
        }
        assert archive.read("main.py") == (project / "main.py").read_bytes()
        font = "puzzle_common/assets/fonts/Pretendard-Regular.otf"
        assert archive.read(font) == (project / font).read_bytes()
    html = (web / "index.html").read_text(encoding="utf-8")
    assert html.index('document.getElementById("loading").remove()') < html.index(
        "await run_app()"
    )
    assert "https://pyscript.net/releases/2026.7.3/core.js" in html
    assert 'id="canvas"' in html
    assert (
        """<script type="py-game" config='{"files":{"./runtime.zip":"./*"}}'>""" in html
    )
    assert "pyscript.toml" not in html
    for key in ("meow", "sudoku"):
        redirect = (web / key / "index.html").read_text(encoding="utf-8")
        assert f"url=../?puzzle={key}" in redirect
        assert f'href="../?puzzle={key}"' in redirect
    legacy = (web / "pyscript/index.html").read_text(encoding="utf-8")
    assert 'location.replace("../" + location.search)' in legacy
    assert 'href="../"' in legacy


@pytest.mark.parametrize("missing", ("main.py", "meow", "sudoku", "puzzle_common"))
def test_invalid_runtime_preserves_previous_site(monkeypatch, tmp_path, missing):
    project = _configure_fake_project(monkeypatch, tmp_path)
    target = project / missing
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()
    web = project / "build/web"
    web.mkdir(parents=True)
    (web / "keep.txt").write_text("keep")

    with pytest.raises(FileNotFoundError):
        build_web.build_web()

    assert (web / "keep.txt").is_file()


@pytest.mark.parametrize(
    "relative_path", (".", "build", "build/..", "build/unknown", "../outside")
)
def test_cleanup_rejects_unrecognized_paths(monkeypatch, tmp_path, relative_path):
    project = _configure_fake_project(monkeypatch, tmp_path)
    build = project / "build"
    build.mkdir()
    (build / "keep.txt").write_text("keep")
    with pytest.raises(RuntimeError):
        build_web._clear_build_directory(project / relative_path)
    assert (build / "keep.txt").is_file()


def test_cleanup_rejects_symlink_to_external_files(monkeypatch, tmp_path):
    project = _configure_fake_project(monkeypatch, tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    web = project / "build/web"
    web.parent.mkdir()
    try:
        web.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Creating symlinks is unavailable on this system")
    with pytest.raises(RuntimeError):
        build_web._clear_build_directory(web)
    assert (outside / "keep.txt").is_file()
