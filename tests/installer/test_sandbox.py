"""installer/sandbox: the Windows Sandbox clean-machine test setup."""
import xml.etree.ElementTree as ET
from pathlib import Path

from installer.sandbox import make_wsb
from utils.system_check import choose_tier, parse_nvidia_smi

REPO = Path(__file__).resolve().parents[2]


def test_wsb_maps_the_build_and_sandbox_folders_read_only(tmp_path):
    dist = tmp_path / "Ana & María" / "dist"
    out = make_wsb.write_wsb(tmp_path / "memex-test.wsb", dist=dist, sandbox=tmp_path / "sandbox")
    root = ET.parse(out).getroot()
    folders = {f.findtext("SandboxFolder"): (f.findtext("HostFolder"), f.findtext("ReadOnly"))
               for f in root.iter("MappedFolder")}
    assert folders == {make_wsb.SANDBOX_DIST: (str(dist), "true"),
                       make_wsb.SANDBOX_TOOLS: (str(tmp_path / "sandbox"), "true")}
    assert root.findtext("MemoryInMB") == "8192"
    assert root.find("LogonCommand").findtext("Command") == rf"{make_wsb.SANDBOX_TOOLS}\start.cmd"


def test_stub_line_picks_the_8_gb_tier():
    source = (REPO / "installer" / "sandbox" / "nvidia-smi-stub.cs").read_text(encoding="utf-8")
    line = next(l for l in source.splitlines() if "RTX" in l).split('"')[1]
    (gpu,) = parse_nvidia_smi(line)
    assert choose_tier(gpu.memory_mb).llm == "qwen3:4b"
