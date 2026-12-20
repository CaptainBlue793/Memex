"""Build the zip of Memex's own files that the installer unpacks.

The zip is cut from a git commit, so it holds exactly what is committed:
no local data, no .env, no virtual environment. Development-only folders
are left out. `images/brain.png` is kept because config.yaml names it as
the app's logo.

    python -m installer.make_payload [--ref HEAD] [--out installer/build/memex-src.zip]
"""
from __future__ import annotations

import argparse
import subprocess
import tempfile
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO_ROOT / "installer" / "build" / "memex-src.zip"

PAYLOAD_EXCLUDES: tuple[str, ...] = (
    "tests", "eval", "docs", "installer", "images", ".github", "memex.bat",
)
PAYLOAD_KEEP: tuple[str, ...] = ("images/brain.png",)


def _wanted(name: str) -> bool:
    if name in PAYLOAD_KEEP:
        return True
    top = name.split("/", 1)[0]
    return top not in PAYLOAD_EXCLUDES


def build_payload(out: Path = DEFAULT_OUT, ref: str = "HEAD") -> Path:
    """Write the payload zip for commit `ref` to `out` and return `out`."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        full = Path(tmp) / "full.zip"
        subprocess.run(["git", "archive", "--format=zip", "-o", str(full), ref],
                       cwd=REPO_ROOT, check=True)
        with zipfile.ZipFile(full) as src, \
                zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
            for info in src.infolist():
                if info.is_dir() or not _wanted(info.filename):
                    continue
                dst.writestr(info, src.read(info))
    return out


def payload_files(zip_path: Path) -> list[str]:
    """The file names in a payload zip, '/'-separated."""
    with zipfile.ZipFile(zip_path) as z:
        return [n for n in z.namelist() if not n.endswith("/")]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    out = build_payload(args.out, args.ref)
    print(f"{out}  ({len(payload_files(out))} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
