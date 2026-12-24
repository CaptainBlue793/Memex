"""installer/build.py: what goes into MemexSetup.exe."""
from pathlib import Path

import pytest

from installer import build

REPO = Path(__file__).resolve().parents[2]
APP_FONTS = REPO / "ui" / "static" / "fonts"


def test_convert_fonts_makes_loadable_ttf(tmp_path, qtbot):
    pytest.importorskip("fontTools")
    pytest.importorskip("brotli")
    made = build.convert_fonts(APP_FONTS, tmp_path)
    assert sorted(p.name for p in made) == ["FiraCode-Regular.ttf", "InterVariable.ttf"]
    assert (tmp_path / "Inter-LICENSE.txt").is_file()
    assert (tmp_path / "FiraCode-LICENSE.txt").is_file()
    assert not list(tmp_path.glob("*.woff2"))

    from installer.ui.theme import load_fonts
    sans, mono = load_fonts(tmp_path)
    assert "Inter" in sans
    assert "Fira Code" in mono


# ── the rest of the build (Task 5) ───────────────────────────────

import hashlib  # noqa: E402
import io  # noqa: E402
import tomllib  # noqa: E402
import zipfile  # noqa: E402

from installer import __version__, bundle  # noqa: E402


def _uv_zip(content=b"uv-binary"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("uv.exe", content)
        z.writestr("uvx.exe", b"uvx")
    return buf.getvalue()


def test_fetch_uv_rejects_wrong_hash(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "UV_SHA256", "0" * 64)
    with pytest.raises(build.BuildError, match="sha256"):
        build.fetch_uv(tmp_path, download=lambda url: _uv_zip())
    assert not list(tmp_path.glob("**/uv.exe"))


def test_fetch_uv_extracts_and_uses_cache(tmp_path, monkeypatch):
    data = _uv_zip()
    monkeypatch.setattr(build, "UV_SHA256", hashlib.sha256(data).hexdigest())
    urls = []
    uv = build.fetch_uv(tmp_path, download=lambda url: urls.append(url) or data)
    assert uv.name == "uv.exe" and uv.read_bytes() == b"uv-binary"
    assert urls == [f"https://github.com/astral-sh/uv/releases/download/{build.UV_VERSION}/"
                    "uv-x86_64-pc-windows-msvc.zip"]
    assert build.fetch_uv(tmp_path, download=lambda url: pytest.fail("cached")) == uv


class FakeGit:
    def __init__(self, status="", tags=("v" + __version__,), head="abc", at=None):
        self.status, self.tags, self.head, self.at = status, tags, head, at or {}

    def __call__(self, *args):
        if args[0] == "status":
            return self.status
        if args[:2] == ("tag", "--list"):
            return "\n".join(t for t in self.tags if t == args[2])
        if args[0] == "rev-parse":
            ref = args[1].removesuffix("^{commit}")
            return self.head if ref == "HEAD" else self.at.get(ref, self.head)
        raise AssertionError(args)


def test_check_release_ref_accepts_the_version_tag_at_head():
    build.check_release_ref("v" + __version__, git=FakeGit())


def test_check_release_ref_refuses_dirty_tree():
    with pytest.raises(build.BuildError, match="uncommitted"):
        build.check_release_ref("v" + __version__, git=FakeGit(status=" M installer/build.py"))


def test_check_release_ref_refuses_tag_not_matching_version():
    with pytest.raises(build.BuildError, match="__version__"):
        build.check_release_ref("v9.9.9", git=FakeGit(tags=("v9.9.9",)))


def test_check_release_ref_refuses_a_branch_or_missing_tag():
    with pytest.raises(build.BuildError, match="tag"):
        build.check_release_ref("v" + __version__, git=FakeGit(tags=()))


def test_check_release_ref_refuses_tag_not_at_head():
    tag = "v" + __version__
    with pytest.raises(build.BuildError, match="HEAD"):
        build.check_release_ref(tag, git=FakeGit(at={tag: "def"}))


def test_pyinstaller_args_bundles_everything_under_bundled_names(tmp_path):
    args = build.pyinstaller_args(tmp_path / "stage", tmp_path / "dist", tmp_path / "work")
    assert "--onefile" in args and "--windowed" in args
    assert args[args.index("--name") + 1] == "MemexSetup"
    targets = [args[i + 1].rsplit(";" if ";" in args[i + 1] else ":", 1)[1]
               for i, a in enumerate(args) if a == "--add-data"]
    for name in (bundle.BUNDLED_UV, bundle.BUNDLED_PAYLOAD, bundle.BUNDLED_FONTS,
                 bundle.BUNDLED_ASSETS):
        assert any(Path(t) == Path(name) or Path(t) == Path(name).parent for t in targets), name
    excluded = [args[i + 1] for i, a in enumerate(args) if a == "--exclude-module"]
    assert "torch" in excluded and "streamlit" in excluded
    assert args[-1].endswith("frozen_entry.py")
    assert "--uac-admin" not in args


def test_forbidden_modules():
    names = ["torch.nn", "PySide6.QtCore", "langchain_core.x", "installer.ui",
             "torch/lib/c10.dll", "transformers", "uv.exe"]
    assert build.forbidden_modules(names) == ["torch.nn", "langchain_core.x", "torch/lib/c10.dll",
                                              "transformers"]


def test_version_file_text_carries_the_version():
    text = build.version_file_text("0.1.0")
    assert "filevers=(0, 1, 0, 0)" in text and "'0.1.0'" in text and "MemexSetup.exe" in text


def test_checksum_file_works_with_sha256sum(tmp_path):
    exe = tmp_path / "MemexSetup.exe"
    exe.write_bytes(b"setup")
    sums = build.write_checksum(exe)
    digest = hashlib.sha256(b"setup").hexdigest()
    # Bytes, not text: a Windows line ending makes `sha256sum -c` look for "MemexSetup.exe\r".
    assert (sums.name, sums.read_bytes()) == ("SHA256SUMS.txt", f"{digest}  MemexSetup.exe\n".encode())


def test_the_two_version_numbers_match():
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["version"] == __version__
