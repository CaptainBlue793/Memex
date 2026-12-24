# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  utils/system_check.py
#  Can this computer run Memex, and which answer model fits its GPU?
#
#  Shared by `python main.py --doctor` and the installer, which bundles this
#  one file on its own. So: Python standard library only, and no imports
#  from the rest of Memex.
# ─────────────────────────────────────────

from __future__ import annotations

import http.client
import json
import platform
import shutil
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Gpu:
    name: str
    memory_mb: int
    driver: str              # e.g. "621.47"


@dataclass(frozen=True)
class Tier:
    key: str                 # "high" | "mid" | "low"
    llm: str
    num_ctx: int
    min_memory_mb: int
    label: str


@dataclass(frozen=True)
class Check:
    key: str                 # gpu | gpu_memory | driver | ram | disk | os | ollama
    label: str
    value: str
    status: str              # "ok" | "warn" | "block"
    fix: str = ""


# Thresholds sit below the nominal 16 / 12 / 8 GB because cards report less
# than their label: a "16 GB" RTX 5070 Ti reports 16303 MiB, a 12 GB card
# 12282. The mid threshold stays above the 11 GB cards (1080 Ti, 2080 Ti
# report 11178-11264), which belong in the 8-11 GB tier.
TIERS: tuple[Tier, ...] = (
    Tier("high", "qwen3:14b", 12288, 15_000, "Best answers"),
    Tier("mid",  "qwen3:8b",   8192, 12_000, "Balanced"),
    Tier("low",  "qwen3:4b",   4096,  7_500, "Fastest"),
)
EMBED_MODEL = "BAAI/bge-m3"
RERANKER_MODEL = "BAAI/bge-reranker-v2-m3"

# PyTorch's cu128 wheels carry the CUDA 12.8 runtime, which ships with the
# R570 driver branch (also the first branch to support RTX 50-series).
# NVIDIA's release notes list 12.8's minimum as an R570 driver — 570.26
# (Linux) / 570.65 (Windows) on the 12.9.1 page, later 570.x/572.x builds
# on the 12.8.2 page — so the branch itself is the floor:
# https://docs.nvidia.com/cuda/archive/12.8.2/cuda-toolkit-release-notes/index.html
# https://docs.nvidia.com/cuda/archive/12.9.1/cuda-toolkit-release-notes/index.html
MIN_DRIVER: tuple[int, int] = (570, 0)
MIN_RAM_GB = 16
MIN_DISK_GB = 20

_SMI_QUERY = ["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
              "--format=csv,noheader,nounits"]
_TESTED_UBUNTU = {"22.04", "24.04"}
_DRIVER_URL = "https://www.nvidia.com/drivers"


# ── GPU ────────────────────────────────────

def parse_nvidia_smi(csv_text: str) -> list[Gpu]:
    """GPUs from `nvidia-smi --query-gpu=name,memory.total,driver_version` CSV output."""
    gpus = []
    for line in csv_text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != 3:
            continue
        name, memory, driver = parts
        try:
            gpus.append(Gpu(name, int(float(memory)), driver))
        except ValueError:
            continue
    return gpus


def detect_gpus(timeout: float = 10.0) -> list[Gpu]:
    """NVIDIA GPUs on this machine; [] if nvidia-smi is missing, fails or hangs."""
    try:
        result = subprocess.run(_SMI_QUERY, capture_output=True, text=True,
                                timeout=timeout, check=True)
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_nvidia_smi(result.stdout)


def best_gpu(gpus: list[Gpu]) -> Gpu | None:
    """The GPU with the most memory — the one the models will use."""
    return max(gpus, key=lambda g: g.memory_mb, default=None)


def choose_tier(memory_mb: int) -> Tier | None:
    """The largest tier this much GPU memory can run, or None below 8 GB."""
    return next((t for t in TIERS if memory_mb >= t.min_memory_mb), None)


def allowed_tiers(memory_mb: int) -> list[Tier]:
    """Every tier this much GPU memory can run, largest first."""
    return [t for t in TIERS if memory_mb >= t.min_memory_mb]


def _driver_version(driver: str) -> tuple[int, int] | None:
    """(major, minor) from "621.47" (Windows) or "570.133.07" (Linux)."""
    parts = driver.strip().split(".")
    try:
        return int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
    except ValueError:
        return None


# ── Memory, disk, OS, Ollama ───────────────

def total_ram_gb() -> float:
    """Installed RAM in GB (0.0 if it can't be read)."""
    if sys.platform == "win32":
        import ctypes

        class _MemoryStatus(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        status = _MemoryStatus()
        status.dwLength = ctypes.sizeof(_MemoryStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return status.ullTotalPhys / 2**30
        return 0.0
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) / 2**20          # kB → GB
    except (OSError, ValueError, IndexError):
        pass
    return 0.0


def _free_disk_gb(folder: Path) -> float:
    """Free space on the drive `folder` will live on, even if it doesn't exist yet."""
    probe = Path(folder).resolve()
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    return shutil.disk_usage(probe)[2] / 2**30


def _os_release() -> dict[str, str]:
    try:
        text = Path("/etc/os-release").read_text()
    except OSError:
        return {}
    pairs = (line.split("=", 1) for line in text.splitlines() if "=" in line)
    return {k: v.strip().strip('"') for k, v in pairs}


def _os_check() -> Check:
    system = platform.system()
    if system == "Windows":
        release = platform.release()
        if sys.getwindowsversion().major == 10:               # 10 and 11 both report 10
            return Check("os", "Operating system", f"Windows {release}", "ok")
        return Check("os", "Operating system", f"Windows {release}", "block",
                     "Memex needs Windows 10 or 11.")
    if system == "Linux" and platform.machine() in ("x86_64", "AMD64"):
        info = _os_release()
        name = info.get("PRETTY_NAME", "Linux")
        if info.get("ID") == "ubuntu" and info.get("VERSION_ID") in _TESTED_UBUNTU:
            return Check("os", "Operating system", name, "ok")
        return Check("os", "Operating system", name, "warn",
                     "Tested on Ubuntu 22.04 and 24.04; other distributions may work.")
    return Check("os", "Operating system", f"{system} {platform.machine()}", "block",
                 "Memex needs Windows 10/11 or 64-bit Linux.")


def ollama_reachable(host: str = "http://localhost:11434", timeout: float = 2.0) -> bool:
    """Whether Ollama answers on `host`."""
    try:
        with urllib.request.urlopen(f"{host.rstrip('/')}/api/tags", timeout=timeout) as r:
            json.loads(r.read() or b"{}")
            return r.status == 200
    except (OSError, ValueError, http.client.HTTPException):   # the last: not a web server
        return False


# ── All checks ─────────────────────────────

def run_checks(install_dir: Path, *, gpus: list[Gpu] | None = None,
               ram_gb: float | None = None, ollama: bool | None = None) -> list[Check]:
    """
    Every requirement, in the order the installer shows them. Leave a keyword
    argument as None to detect it; pass a value to use that instead.
    """
    gpus = detect_gpus() if gpus is None else gpus
    ram_gb = total_ram_gb() if ram_gb is None else ram_gb
    ollama = ollama_reachable() if ollama is None else ollama
    gpu = best_gpu(gpus)
    checks: list[Check] = []

    if gpu is None:
        checks += [
            Check("gpu", "GPU", "No NVIDIA GPU found", "block",
                  f"Memex needs an NVIDIA GPU. If you have one, install its driver from {_DRIVER_URL}."),
            Check("gpu_memory", "GPU memory", "-", "block"),
            Check("driver", "Driver", "-", "block"),
        ]
    else:
        checks.append(Check("gpu", "GPU", gpu.name, "ok"))
        gb = f"{gpu.memory_mb / 1024:.0f} GB"
        if choose_tier(gpu.memory_mb) is None:
            checks.append(Check("gpu_memory", "GPU memory", gb, "block",
                                "Memex needs a GPU with at least 8 GB of memory."))
        else:
            checks.append(Check("gpu_memory", "GPU memory", gb, "ok"))
        version = _driver_version(gpu.driver)
        if version is None or version < MIN_DRIVER:
            checks.append(Check("driver", "Driver", gpu.driver, "block",
                                f"Update your NVIDIA driver to {MIN_DRIVER[0]} or newer from {_DRIVER_URL}."))
        else:
            checks.append(Check("driver", "Driver", gpu.driver, "ok"))

    ram = f"{ram_gb:.0f} GB"
    # A 16 GB machine reports a little under 16; allow for it.
    if ram_gb >= MIN_RAM_GB - 1:
        checks.append(Check("ram", "RAM", ram, "ok"))
    else:
        checks.append(Check("ram", "RAM", ram, "warn",
                            f"{MIN_RAM_GB} GB is recommended; indexing may be slow."))

    try:
        free = _free_disk_gb(install_dir)
    except OSError:                                          # no such drive, or an empty one
        checks.append(Check("disk", "Disk space", "Drive not available", "block",
                            "Memex can't read this drive. Connect it or choose another drive."))
    else:
        disk = f"{free:.0f} GB free"
        if free >= MIN_DISK_GB:
            checks.append(Check("disk", "Disk space", disk, "ok"))
        else:
            checks.append(Check("disk", "Disk space", disk, "block",
                                f"Memex needs about {MIN_DISK_GB} GB free. Free up space or choose another drive."))

    checks.append(_os_check())

    if ollama:
        checks.append(Check("ollama", "Ollama", "Running", "ok"))
    elif sys.platform == "win32":
        checks.append(Check("ollama", "Ollama", "Not running", "warn",
                            "Setup will install or start it."))
    else:
        checks.append(Check("ollama", "Ollama", "Not running", "warn",
                            "Install it with: curl -fsSL https://ollama.com/install.sh | sh"))
    return checks


def blocked(checks: list[Check]) -> bool:
    """Whether any check stops the install."""
    return any(c.status == "block" for c in checks)


_MARK = {"ok": "OK  ", "warn": "WARN", "block": "FAIL"}


def format_report(checks: list[Check], tier: Tier | None) -> str:
    """
    The plain-text report `memex doctor` prints. ASCII only: Windows consoles
    and redirected output use cp1252, where anything else can crash print().
    """
    width = max(len(c.label) for c in checks)
    lines = ["Memex system check", ""]
    for c in checks:
        lines.append(f"  [{_MARK[c.status]}] {c.label:<{width}}  {c.value}")
        if c.fix:
            lines.append(f"         {'':<{width}}  -> {c.fix}")
    lines.append("")
    if blocked(checks):
        lines.append("Memex can't run on this computer until the FAIL items are fixed.")
    elif tier is not None:
        lines.append(f"Recommended answer model: {tier.llm} ({tier.label.lower()}, context {tier.num_ctx})")
        lines.append(f"Search models: {EMBED_MODEL} + {RERANKER_MODEL}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """
    Print the report for a folder Memex would be installed in (default: the
    current one) and return 1 if anything blocks, else 0. Needs nothing but
    Python, so it can run before Memex is installed:
        python utils/system_check.py [folder]
    """
    args = sys.argv[1:] if argv is None else argv
    install_dir = Path(args[0]) if args else Path.cwd()
    gpus = detect_gpus()
    checks = run_checks(install_dir, gpus=gpus)
    gpu = best_gpu(gpus)
    print(format_report(checks, choose_tier(gpu.memory_mb) if gpu else None))
    return 1 if blocked(checks) else 0


if __name__ == "__main__":
    sys.exit(main())
