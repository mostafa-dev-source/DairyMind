import os
import subprocess
import sys
from unittest.mock import MagicMock, call

import pytest

import start


def test_busy_port_stops_before_preparing_dependencies_or_frontend(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["start.py", "--port", "8000"])
    connect = MagicMock()
    python = MagicMock()
    frontend = MagicMock()
    monkeypatch.setattr(start.socket, "create_connection", connect)
    monkeypatch.setattr(start, "prepare_python", python)
    monkeypatch.setattr(start, "prepare_frontend", frontend)

    assert start.main() == 1
    connect.assert_called_once_with(("127.0.0.1", 8000), timeout=.3)
    python.assert_not_called()
    frontend.assert_not_called()
    assert "Port 8000 is already in use" in capsys.readouterr().err


@pytest.mark.parametrize("existing", [True, False])
def test_bootstrap_uses_the_project_python(tmp_path, monkeypatch, existing):
    monkeypatch.chdir(tmp_path)
    environment = tmp_path / ".venv"
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if existing:
        python.parent.mkdir(parents=True)
        python.touch()
    run = MagicMock()
    monkeypatch.setattr(start.subprocess, "run", run)

    assert start.prepare_python() == python
    install = call([
        str(python), "-m", "pip", "--disable-pip-version-check", "install",
        "--quiet", "-r", "requirements.txt",
    ], check=True)
    bootstrap = call([start.sys.executable, "-m", "venv", str(environment)], check=True)
    assert run.call_args_list == ([install] if existing else [bootstrap, install])


@pytest.mark.parametrize("stuck", [True, False])
def test_server_interrupt_allows_uvicorn_to_shut_down(monkeypatch, stuck):
    process = MagicMock()
    process.wait.side_effect = [KeyboardInterrupt, subprocess.TimeoutExpired("uvicorn", 5) if stuck else 0]
    popen = MagicMock()
    popen.return_value.__enter__.return_value = process
    monkeypatch.setattr(start.subprocess, "Popen", popen)

    assert start.serve("local-python", 8011) == 130
    assert popen.call_args.args[0][:3] == ["local-python", "-m", "uvicorn"]
    assert process.wait.call_args_list == [call(), call(timeout=5)]
    assert process.terminate.call_count == int(stuck)
