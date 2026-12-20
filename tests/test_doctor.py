# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_doctor.py
#  `python main.py --doctor`: prints the system
#  check and exits 1 when something blocks.
# ─────────────────────────────────────────

import pytest

import main
from utils import system_check as sc

OK = [sc.Check("gpu", "GPU", "RTX 5070 Ti", "ok"), sc.Check("ram", "RAM", "31 GB", "ok")]
BLOCKED = [sc.Check("gpu", "GPU", "No NVIDIA GPU found", "block", "Install a driver."),
           sc.Check("ram", "RAM", "31 GB", "ok")]


@pytest.fixture
def no_hardware(mocker):
    mocker.patch("utils.system_check.detect_gpus", return_value=[])


def test_doctor_exit_code_follows_blocking_checks(mocker, capsys, no_hardware):
    mocker.patch("utils.system_check.run_checks", return_value=BLOCKED)
    assert main.doctor() == 1
    out = capsys.readouterr().out
    assert "GPU" in out and "RAM" in out

    mocker.patch("utils.system_check.run_checks", return_value=OK)
    assert main.doctor() == 0


def test_doctor_checks_the_data_folder(mocker, monkeypatch, tmp_path, no_hardware):
    monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
    run = mocker.patch("utils.system_check.run_checks", return_value=OK)
    main.doctor()
    assert run.call_args.args[0] == tmp_path


def test_doctor_flag_skips_preflight(mocker, no_hardware):
    mocker.patch("utils.system_check.run_checks", return_value=BLOCKED)
    preflight = mocker.patch("main.check_ollama", side_effect=AssertionError("pre-flight ran"))
    with pytest.raises(SystemExit) as exit_info:
        main.main(["--doctor"])
    assert exit_info.value.code == 1
    preflight.assert_not_called()
