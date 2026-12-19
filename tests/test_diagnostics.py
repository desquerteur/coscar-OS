"""The Diagnostics card must show the right log lines and hand them over."""

import os
import re
import time
from pathlib import Path

import pytest

from backend.diagnostics_manager import (
    MAIN_LOG_NAME,
    DiagnosticsManager,
    read_app_version,
    tail_lines,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
CARD_QML = REPO_ROOT / "frontend" / "settings" / "DiagnosticsCard.qml"
CPP_HEADER = REPO_ROOT / "src" / "managers" / "diagnosticsmanager.h"


def write_lines(path, lines, newline="\n"):
    # Bytes, so that Windows does not turn "\n" into "\r\n" behind our back
    path.write_bytes("".join(line + newline for line in lines).encode("utf-8"))


def test_tail_reads_the_last_lines_of_a_long_file(tmp_path):
    write_lines(tmp_path / MAIN_LOG_NAME, [f"line {i}" for i in range(5000)])
    assert tail_lines(tmp_path, MAIN_LOG_NAME, 100) == [f"line {i}" for i in range(4900, 5000)]


def test_tail_continues_into_rotated_backups(tmp_path):
    write_lines(tmp_path / f"{MAIN_LOG_NAME}.2", ["old 1", "old 2"])
    write_lines(tmp_path / f"{MAIN_LOG_NAME}.1", ["mid 1", "mid 2"])
    write_lines(tmp_path / MAIN_LOG_NAME, ["new 1", "new 2"])
    assert tail_lines(tmp_path, MAIN_LOG_NAME, 5) == ["old 2", "mid 1", "mid 2", "new 1", "new 2"]
    # Fewer lines than asked for: everything there is, oldest first
    assert tail_lines(tmp_path, MAIN_LOG_NAME, 100)[0] == "old 1"


def test_tail_strips_windows_line_ends_and_bounds_the_count(tmp_path):
    write_lines(tmp_path / MAIN_LOG_NAME, [f"l{i}" for i in range(1500)], newline="\r\n")
    assert tail_lines(tmp_path, MAIN_LOG_NAME, 0) == ["l1499"]
    lines = tail_lines(tmp_path, MAIN_LOG_NAME, 99999)
    assert len(lines) == 1000 and lines[-1] == "l1499"
    assert not any(line.endswith("\r") for line in lines)


def test_tail_of_a_missing_or_undecodable_log(tmp_path):
    assert tail_lines(tmp_path, MAIN_LOG_NAME, 10) == []
    (tmp_path / MAIN_LOG_NAME).write_bytes(b"ok\n\xff\xfe broken\n")
    assert tail_lines(tmp_path, MAIN_LOG_NAME, 10) == ["ok", "�� broken"]


def test_log_files_lists_only_logs_newest_first(tmp_path):
    for name in ("octave.log.1", "octave-crash.log", "octave.log", "notes.txt"):
        (tmp_path / name).write_text(name, encoding="utf-8")
    now = time.time()
    os.utime(tmp_path / "octave.log.1", (now - 300, now - 300))
    os.utime(tmp_path / "octave-crash.log", (now - 200, now - 200))
    os.utime(tmp_path / "octave.log", (now, now))

    files = DiagnosticsManager(str(tmp_path)).logFiles()
    assert [f["name"] for f in files] == ["octave.log", "octave-crash.log", "octave.log.1"]
    assert files[0]["size"] == len("octave.log")
    assert set(files[0]) == {"name", "size", "modified"}


def test_report_and_clipboard(qapp, tmp_path):
    write_lines(tmp_path / MAIN_LOG_NAME, [f"event {i}" for i in range(300)])
    manager = DiagnosticsManager(str(tmp_path))

    report = manager.reportText(200)
    assert report.startswith(f"coscar-OS {manager.appVersion} (Python backend)\n")
    assert f"Log folder: {os.path.normpath(str(tmp_path))}" in report
    assert "--- last 200 lines of octave.log ---\nevent 100\n" in report
    assert report.endswith("event 299\n")

    assert manager.copyReport(5)
    assert qapp.clipboard().text().endswith("event 295\nevent 296\nevent 297\nevent 298\nevent 299\n")


def test_desktop_python_backend_cannot_share():
    manager = DiagnosticsManager(".")
    assert manager.canShareLogs is False
    assert manager.shareLogs() is False
    assert manager.emailLogs() is False


def test_app_version_is_the_cmake_project_version():
    cmake = (REPO_ROOT / "CMakeLists.txt").read_text(encoding="utf-8")
    expected = re.search(r"project\(\w+ VERSION ([\d.]+)", cmake).group(1)
    assert read_app_version() == expected


def test_every_qml_call_exists_in_both_backends():
    used = set(re.findall(r"diagnosticsManager\.(\w+)", CARD_QML.read_text(encoding="utf-8")))
    assert {"recentLogLines", "logFiles", "copyReport", "shareLogs"} <= used

    header = CPP_HEADER.read_text(encoding="utf-8")
    cpp = set(re.findall(r"Q_PROPERTY\(\w+ (\w+)", header))
    cpp |= set(re.findall(r"Q_INVOKABLE [\w:<> ]+?\b(\w+)\(", header))
    python = {name for name in dir(DiagnosticsManager) if not name.startswith("_")}

    assert used <= cpp, f"missing in C++: {used - cpp}"
    assert used <= python, f"missing in Python: {used - python}"
    assert cpp <= python, f"C++ API not mirrored in Python: {cpp - python}"


@pytest.fixture
def qml_engine(qapp):
    from PySide6.QtQml import QQmlEngine

    engine = QQmlEngine()
    engine.addImportPath(str(REPO_ROOT / "frontend"))
    yield engine
    engine.deleteLater()


def test_card_loads_and_fills_the_log_preview(qml_engine, tmp_path):
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlComponent

    write_lines(tmp_path / MAIN_LOG_NAME, ["first", "second"])
    manager = DiagnosticsManager(str(tmp_path))
    qml_engine.rootContext().setContextProperty("diagnosticsManager", manager)

    component = QQmlComponent(qml_engine, QUrl.fromLocalFile(str(CARD_QML)))
    card = component.create()
    assert card is not None, component.errorString()
    assert card.property("available") is True

    card.setProperty("logVisible", True)
    from PySide6.QtCore import QMetaObject
    QMetaObject.invokeMethod(card, "refresh")
    assert card.property("logText") == "first\nsecond"
    assert card.property("fileSummary") == "octave.log 13 B"
