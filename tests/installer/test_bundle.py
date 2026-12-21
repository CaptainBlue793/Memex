"""Files bundled inside the frozen MemexSetup.exe."""
import sys

from installer import bundle


def test_bundled_is_none_from_source(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert not bundle.is_frozen()
    assert bundle.bundled(bundle.BUNDLED_UV) is None


def test_bundled_finds_file_when_frozen(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    (tmp_path / "uv.exe").write_bytes(b"uv")
    assert bundle.is_frozen()
    assert bundle.bundled("uv.exe") == tmp_path / "uv.exe"
    assert bundle.bundled("missing") is None


def test_bundled_names_match_the_source_layout():
    # Assets and fonts sit at their source-relative paths, so module-relative lookups
    # (installer/steps.py ASSETS, installer/ui/window.py REPO_FONTS) work unchanged when frozen.
    assert bundle.BUNDLED_ASSETS == "installer/assets"
    assert bundle.BUNDLED_FONTS == "ui/static/fonts"
