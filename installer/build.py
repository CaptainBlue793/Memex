"""Build MemexSetup.exe: one windowed PyInstaller onefile with uv, the app and the fonts inside.

Run it in its own environment, so none of Memex's own libraries (torch, ...) can be bundled:

    set UV_PROJECT_ENVIRONMENT=installer/build/venv
    uv run --only-group release python -m installer.build --dev                 (try it out)
    uv run --only-group release python -m installer.build --release --ref v0.1.0

Writes installer/build/dist/MemexSetup.exe and SHA256SUMS.txt. See docs/releasing.md.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from collections.abc import Callable, Iterable
from pathlib import Path

from installer import __version__
from installer.bundle import BUNDLED_ASSETS, BUNDLED_FONTS, BUNDLED_PAYLOAD, BUNDLED_UV

REPO = Path(__file__).resolve().parent.parent
BUILD = REPO / "installer" / "build"
APP_FONTS = REPO / "ui" / "static" / "fonts"
ASSETS = REPO / "installer" / "assets"
ENTRY = REPO / "installer" / "frozen_entry.py"
NAME = "MemexSetup"

UV_VERSION = "0.9.30"
UV_ASSET = "uv-x86_64-pc-windows-msvc.zip"
# From the release's own uv-x86_64-pc-windows-msvc.zip.sha256.
UV_SHA256 = "875981be7908295937dee09532bb66d576986d4f223259e171b0c767c885897a"

MAX_BYTES = 150 * 1024 * 1024
# Memex's own libraries: they belong in the installed app's .venv, never in the installer.
FORBIDDEN = ("torch", "transformers", "sentence_transformers", "chromadb", "streamlit")
FORBIDDEN_PREFIXES = ("langchain", "langgraph")


class BuildError(RuntimeError):
    pass


def convert_fonts(src: Path, out: Path) -> list[Path]:
    """TTF copies of the app's .woff2 fonts (Qt can't read woff2 here), with their licences."""
    from fontTools.ttLib import TTFont

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    made = []
    for path in sorted(Path(src).glob("*.woff2")):
        font = TTFont(str(path))
        font.flavor = None
        target = out / (path.stem + ".ttf")
        font.save(str(target))
        made.append(target)
    for licence in Path(src).glob("*-LICENSE.txt"):
        shutil.copy2(licence, out / licence.name)
    return made


def _download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def fetch_uv(cache: Path, *, download: Callable[[str], bytes] = _download) -> Path:
    """uv.exe for UV_VERSION, downloaded once and checked against UV_SHA256."""
    target = Path(cache) / f"uv-{UV_VERSION}" / "uv.exe"
    if target.is_file():
        return target
    url = f"https://github.com/astral-sh/uv/releases/download/{UV_VERSION}/{UV_ASSET}"
    data = download(url)
    digest = hashlib.sha256(data).hexdigest()
    if digest != UV_SHA256:
        raise BuildError(f"{UV_ASSET} sha256 is {digest}, expected {UV_SHA256}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        target.write_bytes(z.read("uv.exe"))
    return target


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True,
                          check=True).stdout.strip()


def check_release_ref(ref: str, *, git: Callable[..., str] = _git) -> None:
    """A release is built from a clean tree whose HEAD is the tag v<__version__>."""
    if git("status", "--porcelain").strip():
        raise BuildError("The working tree has uncommitted changes; commit or stash them first.")
    if ref != f"v{__version__}":
        raise BuildError(f"{ref!r} doesn't match installer __version__ {__version__!r} "
                         f"(expected v{__version__}).")
    if git("tag", "--list", ref).strip() != ref:
        raise BuildError(f"{ref!r} isn't a tag. Create it with: git tag {ref}")
    if git("rev-parse", f"{ref}^{{commit}}") != git("rev-parse", "HEAD^{commit}"):
        raise BuildError(f"Tag {ref} isn't HEAD; check it out first, so the wizard and the "
                         "app files come from the same commit.")


def version_file_text(version: str) -> str:
    """A PyInstaller version resource, shown in the exe's Properties → Details."""
    nums = tuple(int(n) for n in re.findall(r"\d+", version)[:3])
    nums = nums + (0,) * (4 - len(nums))
    fields = {"CompanyName": "Memex", "FileDescription": "Memex Setup",
              "FileVersion": version, "InternalName": NAME,
              "LegalCopyright": "Memex contributors", "OriginalFilename": f"{NAME}.exe",
              "ProductName": "Memex", "ProductVersion": version}
    strings = ",\n            ".join(f"StringStruct({k!r}, {v!r})" for k, v in fields.items())
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
            {strings}])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def pyinstaller_args(stage: Path, dist: Path, work: Path) -> list[str]:
    stage, sep = Path(stage), os.pathsep
    args = [
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", NAME,
        "--icon", str(ASSETS / "memex.ico"),
        "--version-file", str(stage / "version.txt"),
        "--distpath", str(dist), "--workpath", str(work), "--specpath", str(work),
        "--paths", str(REPO),
        "--add-data", f"{stage / BUNDLED_UV}{sep}.",
        "--add-data", f"{stage / BUNDLED_PAYLOAD}{sep}.",
        "--add-data", f"{stage / 'fonts'}{sep}{BUNDLED_FONTS}",
        "--add-data", f"{ASSETS}{sep}{BUNDLED_ASSETS}",
    ]
    for module in FORBIDDEN + FORBIDDEN_PREFIXES + ("utils.model_manager",):
        args += ["--exclude-module", module]
    return args + [str(ENTRY)]


def forbidden_modules(names: Iterable[str]) -> list[str]:
    bad = []
    for name in names:
        top = re.split(r"[./\\]", name, maxsplit=1)[0].lower()
        if top in FORBIDDEN or top.startswith(FORBIDDEN_PREFIXES):
            bad.append(name)
    return bad


def check_exe(exe: Path) -> None:
    from PyInstaller.archive.readers import pkg_archive_contents

    size = Path(exe).stat().st_size
    if size >= MAX_BYTES:
        raise BuildError(f"{exe} is {size / 2**20:.0f} MB (limit {MAX_BYTES / 2**20:.0f} MB).")
    bad = forbidden_modules(pkg_archive_contents(str(exe)))
    if bad:
        raise BuildError(f"{exe} contains Memex's own libraries: {bad[:10]}")


def write_checksum(exe: Path) -> Path:
    """SHA256SUMS.txt beside `exe`, with the line ending `sha256sum -c` needs on every system."""
    sums = exe.with_name("SHA256SUMS.txt")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    sums.write_text(f"{digest}  {exe.name}\n", encoding="utf-8", newline="\n")
    return sums


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m installer.build", description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dev", action="store_true", help="any tree, payload from --ref (default HEAD)")
    mode.add_argument("--release", action="store_true", help="clean tree at the tag v<version>")
    parser.add_argument("--ref", default=None, help="the commit the app files come from")
    args = parser.parse_args(argv)
    ref = args.ref or ("HEAD" if args.dev else f"v{__version__}")
    if sys.platform != "win32":
        raise BuildError("MemexSetup.exe is built on Windows.")
    if args.release:
        check_release_ref(ref)

    from installer.make_payload import build_payload
    import PyInstaller.__main__

    started = time.monotonic()
    stage, dist, work = BUILD / "stage", BUILD / "dist", BUILD / "work"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    shutil.copy2(fetch_uv(BUILD / "cache"), stage / BUNDLED_UV)
    build_payload(stage / BUNDLED_PAYLOAD, ref)
    convert_fonts(APP_FONTS, stage / "fonts")
    (stage / "version.txt").write_text(version_file_text(__version__), encoding="utf-8")
    PyInstaller.__main__.run(pyinstaller_args(stage, dist, work))

    exe = dist / f"{NAME}.exe"
    check_exe(exe)
    digest = write_checksum(exe).read_text(encoding="utf-8").split()[0]
    print(f"{exe}  {exe.stat().st_size / 2**20:.1f} MB  sha256 {digest}  "
          f"(ref {ref}, {time.monotonic() - started:.0f} s)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BuildError as error:
        sys.exit(f"Build failed: {error}")
