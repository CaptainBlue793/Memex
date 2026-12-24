# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_system_check.py
#  The hardware check the installer and
#  `memex doctor` share. Fixture strings and
#  injected values only: no real nvidia-smi,
#  network or hardware is needed.
# ─────────────────────────────────────────

import ast
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from utils import system_check as sc

SMI = "NVIDIA GeForce RTX 5070 Ti, 16303, 621.47\n"
GOOD_GPU = sc.Gpu("NVIDIA GeForce RTX 5070 Ti", 16303, "621.47")


def _by_key(checks):
    return {c.key: c for c in checks}


def test_parse_nvidia_smi():
    assert sc.parse_nvidia_smi(SMI) == [GOOD_GPU]


def test_parse_skips_blank_and_malformed_lines():
    assert sc.parse_nvidia_smi("\nnot a gpu line\n" + SMI) == [GOOD_GPU]


@pytest.mark.parametrize("mb,tier", [(16303, "high"), (24564, "high"), (12282, "mid"),
                                     (12288, "mid"), (11264, "low"), (11178, "low"),
                                     (8188, "low"), (6144, None)])
def test_tier_tolerates_reported_memory(mb, tier):
    t = sc.choose_tier(mb)
    assert (t.key if t else None) == tier


def test_tiers_match_the_spec():
    assert [(t.llm, t.num_ctx) for t in sc.TIERS] == [
        ("qwen3:14b", 12288), ("qwen3:8b", 8192), ("qwen3:4b", 4096)]
    assert sc.EMBED_MODEL == "BAAI/bge-m3"
    assert sc.RERANKER_MODEL == "BAAI/bge-reranker-v2-m3"


def test_allowed_tiers_are_the_ones_the_card_can_run():
    assert [t.key for t in sc.allowed_tiers(12282)] == ["mid", "low"]
    assert sc.allowed_tiers(6144) == []


def test_two_gpus_use_the_largest():
    gpus = sc.parse_nvidia_smi("RTX 3060, 12288, 621.47\nRTX 4090, 24564, 621.47\n")
    assert sc.best_gpu(gpus).memory_mb == 24564
    assert sc.best_gpu([]) is None


@pytest.mark.parametrize("effect", [FileNotFoundError(), subprocess.TimeoutExpired("nvidia-smi", 10),
                                    subprocess.CalledProcessError(9, "nvidia-smi")])
def test_detect_gpus_handles_missing_or_failing_tool(mocker, effect):
    mocker.patch("subprocess.run", side_effect=effect)
    assert sc.detect_gpus() == []


def test_detect_gpus_reads_the_tool(mocker):
    mocker.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, stdout=SMI))
    assert sc.detect_gpus() == [GOOD_GPU]


def test_good_machine_passes(tmp_path):
    checks = sc.run_checks(tmp_path, gpus=[GOOD_GPU], ram_gb=31, ollama=True)
    by_key = _by_key(checks)
    assert set(by_key) == {"gpu", "gpu_memory", "driver", "ram", "disk", "os", "ollama"}
    assert all(by_key[k].status == "ok" for k in ("gpu", "gpu_memory", "driver", "ram", "ollama"))
    assert not sc.blocked(checks)


def test_no_gpu_blocks_with_a_fix(tmp_path):
    checks = sc.run_checks(tmp_path, gpus=[], ram_gb=32, ollama=True)
    assert _by_key(checks)["gpu"].status == "block" and _by_key(checks)["gpu"].fix
    assert sc.blocked(checks)


def test_small_gpu_blocks(tmp_path):
    checks = _by_key(sc.run_checks(tmp_path, gpus=[sc.Gpu("GTX 1660", 6144, "621.47")],
                                   ram_gb=32, ollama=True))
    assert checks["gpu_memory"].status == "block" and checks["gpu_memory"].fix


def test_old_driver_blocks(tmp_path):
    old = f"{sc.MIN_DRIVER[0] - 1}.00"
    checks = _by_key(sc.run_checks(tmp_path, gpus=[sc.Gpu("RTX", 16303, old)], ram_gb=32, ollama=True))
    assert checks["driver"].status == "block" and checks["driver"].fix


def test_low_ram_warns_and_missing_ollama_warns(tmp_path):
    checks = sc.run_checks(tmp_path, gpus=[GOOD_GPU], ram_gb=8, ollama=False)
    assert _by_key(checks)["ram"].status == "warn"
    assert _by_key(checks)["ollama"].status == "warn"
    assert not sc.blocked(checks)


def test_low_disk_blocks(tmp_path, mocker):
    mocker.patch("shutil.disk_usage", return_value=(100 * 2**30, 95 * 2**30, 5 * 2**30))
    checks = _by_key(sc.run_checks(tmp_path, gpus=[GOOD_GPU], ram_gb=32, ollama=True))
    assert checks["disk"].status == "block"


def test_disk_is_checked_on_a_folder_that_does_not_exist_yet(tmp_path):
    checks = _by_key(sc.run_checks(tmp_path / "not" / "yet", gpus=[GOOD_GPU], ram_gb=32, ollama=True))
    assert checks["disk"].value.endswith("GB free")


def test_missing_drive_blocks_with_a_fix(tmp_path, mocker):
    # What Windows raises for a drive letter that isn't there.
    mocker.patch("shutil.disk_usage", side_effect=FileNotFoundError(3, "The system cannot find the path"))
    checks = _by_key(sc.run_checks(tmp_path, gpus=[GOOD_GPU], ram_gb=32, ollama=True))
    assert checks["disk"].status == "block"
    assert "another drive" in checks["disk"].fix


def test_another_program_on_ollamas_port_is_not_ollama():
    with socket.create_server(("127.0.0.1", 0)) as server:
        def answer():
            connection, _ = server.accept()
            with connection:
                connection.recv(1024)
                connection.sendall(b"not http at all\r\n")

        threading.Thread(target=answer, daemon=True).start()
        assert sc.ollama_reachable(f"http://127.0.0.1:{server.getsockname()[1]}") is False


def test_report_names_every_check_and_the_tier(tmp_path):
    checks = sc.run_checks(tmp_path, gpus=[GOOD_GPU], ram_gb=31, ollama=True)
    report = sc.format_report(checks, sc.choose_tier(16303))
    assert all(c.label in report for c in checks)
    assert "qwen3:14b" in report


def test_runs_without_memex_dependencies():
    # system_check must import on a bare interpreter: nothing outside the stdlib.
    tree = ast.parse(Path(sc.__file__).read_text(encoding="utf-8"))
    roots = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            roots.add((node.module or "").split(".")[0])
    assert roots <= set(sys.stdlib_module_names) | {"__future__"}


# Linux drivers have three-part versions (570.133.07); Windows two (621.47).
@pytest.mark.parametrize("driver,status", [("570.133.07", "ok"), ("580.65.06", "ok"),
                                           ("621.47", "ok"), ("570.00", "ok"),
                                           ("535.104.05", "block"), ("garbage", "block")])
def test_driver_versions_from_both_platforms(tmp_path, driver, status):
    checks = _by_key(sc.run_checks(tmp_path, gpus=[sc.Gpu("RTX", 16303, driver)], ram_gb=32, ollama=True))
    assert checks["driver"].status == status


def test_report_is_plain_ascii(tmp_path):
    # Windows consoles and redirected output use cp1252; a non-ASCII report crashes there.
    checks = sc.run_checks(tmp_path, gpus=[], ram_gb=8, ollama=False)
    assert sc.format_report(checks, None).isascii()


def test_runs_as_a_standalone_script():
    # The README's pre-install check: a bare interpreter, isolated mode, no Memex packages.
    result = subprocess.run([sys.executable, "-I", sc.__file__], capture_output=True,
                            env={"PYTHONIOENCODING": "cp1252", "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", "")},
                            timeout=60)
    assert result.returncode in (0, 1), result.stderr.decode(errors="replace")
    assert b"Memex system check" in result.stdout
