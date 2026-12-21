"""Write a Windows Sandbox file for the clean-machine test of MemexSetup.exe.

    python -m installer.sandbox.make_wsb        then open installer/build/memex-test.wsb

The .wsb needs absolute host paths, so it is generated rather than committed.
See installer/sandbox/README.md.
"""
from __future__ import annotations

import sys
from pathlib import Path
from xml.sax.saxutils import escape

REPO = Path(__file__).resolve().parents[2]
SANDBOX_DIST = r"C:\memex-dist"
SANDBOX_TOOLS = r"C:\memex-sandbox"


def write_wsb(out: Path, *, dist: Path, sandbox: Path) -> Path:
    def mapped(host: Path, inside: str) -> str:
        return (f"    <MappedFolder>\n      <HostFolder>{escape(str(host))}</HostFolder>\n"
                f"      <SandboxFolder>{inside}</SandboxFolder>\n      <ReadOnly>true</ReadOnly>\n"
                f"    </MappedFolder>\n")
    text = ("<Configuration>\n  <MemoryInMB>8192</MemoryInMB>\n  <MappedFolders>\n"
            + mapped(dist, SANDBOX_DIST) + mapped(sandbox, SANDBOX_TOOLS)
            + "  </MappedFolders>\n  <LogonCommand>\n"
            + f"    <Command>{SANDBOX_TOOLS}\\start.cmd</Command>\n  </LogonCommand>\n"
            + "</Configuration>\n")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return out


def main() -> int:
    dist = REPO / "installer" / "build" / "dist"
    if not (dist / "MemexSetup.exe").is_file():
        sys.exit("Build MemexSetup.exe first (python -m installer.build --dev).")
    out = write_wsb(REPO / "installer" / "build" / "memex-test.wsb", dist=dist,
                    sandbox=REPO / "installer" / "sandbox")
    print(f"Open {out} to start the test.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
