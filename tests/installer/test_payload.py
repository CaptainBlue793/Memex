"""The payload: the app's files that the installer unpacks."""
from installer.make_payload import build_payload, payload_files


def test_payload_has_what_memex_needs_to_run(tmp_path):
    names = set(payload_files(build_payload(tmp_path / "p.zip")))
    for needed in ("main.py", "config.yaml", "pyproject.toml", "uv.lock",
                   "utils/system_check.py", "ui/app.py",
                   "ui/static/fonts/InterVariable.woff2", "images/brain.png"):
        assert needed in names, needed


def test_payload_leaves_out_development_files(tmp_path):
    names = payload_files(build_payload(tmp_path / "p.zip"))
    for prefix in ("tests/", "eval/", "docs/", "installer/", ".github/"):
        assert not any(n.startswith(prefix) for n in names), prefix
    assert "images/screenshot-chat.png" not in names
    assert "memex.bat" not in names
