"""Crashes and Qt messages must leave a trace in the log files."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

SETUP = """
from backend.logging_config import (
    install_crash_handlers, install_qt_message_handler, setup_logging)
setup_logging()
install_crash_handlers()
install_qt_message_handler()
"""


@pytest.fixture
def run(tmp_path):
    """Runs code in its own process, since each case ends or alters it."""

    def _run(code):
        env = dict(
            os.environ,
            APPDATA=str(tmp_path),
            XDG_CONFIG_HOME=str(tmp_path),
            HOME=str(tmp_path),
            QT_QPA_PLATFORM="offscreen",
        )
        result = subprocess.run(
            [sys.executable, "-c", SETUP + code],
            cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=60,
        )
        logs = {p.name: p.read_text(encoding="utf-8") for p in tmp_path.rglob("*.log")}
        return result, logs

    return _run


def test_uncaught_exception_is_logged(run):
    result, logs = run("raise ValueError('boom')")

    assert result.returncode == 1
    assert "ValueError: boom" in result.stderr
    assert "ValueError: boom" in logs["octave-error.log"]
    assert "Traceback" in logs["octave-error.log"]


def test_uncaught_thread_exception_is_logged(run):
    _, logs = run(
        "import threading\n"
        "def work(): raise ValueError('boom')\n"
        "t = threading.Thread(target=work, name='obd-worker'); t.start(); t.join()\n"
    )

    assert "Uncaught exception in thread obd-worker" in logs["octave-error.log"]
    assert "ValueError: boom" in logs["octave-error.log"]


def test_native_crash_leaves_stack_trace(run):
    result, logs = run("import faulthandler; faulthandler._sigsegv()")

    assert result.returncode != 0
    assert "Python session started" in logs["octave-crash.log"]
    assert "most recent call first" in logs["octave-crash.log"]


def test_qt_and_qml_messages_are_logged(run):
    _, logs = run(
        "from PySide6.QtCore import QCoreApplication, qWarning\n"
        "from PySide6.QtQml import QJSEngine\n"
        "app = QCoreApplication([])\n"
        "engine = QJSEngine()\n"
        "engine.installExtensions(QJSEngine.Extension.ConsoleExtension)\n"
        "engine.evaluate(\"console.log('from qml')\")\n"
        "qWarning('from qt')\n"
    )

    assert "from qml" in logs["octave.log"]
    assert "from qt" in logs["octave.log"]
