"""ELM327 parsing must log enough to rebuild a failed OBD session from the log."""

import logging
from pathlib import Path

import pytest

from backend import elm327_protocol as elm
from backend import logging_config

LOGGER = "octave.elm327"
REPO_ROOT = Path(__file__).resolve().parent.parent
CPP_SOURCE = REPO_ROOT / "src" / "managers" / "elm327protocol.cpp"
CPP_HEADER = REPO_ROOT / "src" / "managers" / "elm327protocol.h"


@pytest.fixture
def records(caplog):
    caplog.set_level(logging.DEBUG, logger=LOGGER)
    return caplog


def messages(caplog, level):
    return [r.getMessage() for r in caplog.records if r.name == LOGGER and r.levelno == level]


# --- printable ---------------------------------------------------------------

def test_printable_escapes_control_bytes():
    assert elm.printable(b"41 0C 1A F8\r\r>") == "41 0C 1A F8\\r\\r>"
    assert elm.printable(b"\x00\xffOK\n") == "\\x00\\xffOK\\n"


def test_printable_accepts_str():
    assert elm.printable("NO DATA\r") == "NO DATA\\r"


def test_printable_truncates_long_input_with_a_count():
    out = elm.printable(b"A" * 250)
    assert out == "A" * 200 + "...(+50)"


def test_printable_keeps_short_and_empty_input_whole():
    assert elm.printable(b"") == ""
    assert elm.printable(b"A" * 200) == "A" * 200


# --- behaviour stays the same ------------------------------------------------

def test_valid_response_parses_without_warnings(records):
    assert elm.parse_response("41 0C 1A F8") == (1, 0x0C, [0x1A, 0xF8])
    assert elm.decode_pid(1, 0x0C, [0x1A, 0xF8]) == ("rpmChanged", 1726.0)
    assert messages(records, logging.WARNING) == []


# --- what gets logged --------------------------------------------------------

def test_adapter_error_is_logged_at_debug(records):
    assert elm.parse_response("NO DATA") is None
    assert any("NO DATA" in m for m in messages(records, logging.DEBUG))


def test_non_hex_response_is_a_warning_with_the_raw_text(records):
    assert elm.parse_response("41 0C ZZ") is None
    assert any("not hex" in m and "41 0C ZZ" in m for m in messages(records, logging.WARNING))


def test_short_response_is_a_warning(records):
    assert elm.parse_response("41") is None
    assert any("too short" in m for m in messages(records, logging.WARNING))


def test_too_few_data_bytes_names_the_pid(records):
    assert elm.decode_pid(1, 0x0C, [0x1A]) is None
    assert any("RPM" in m and "need 2" in m for m in messages(records, logging.WARNING))


def test_unknown_pid_is_debug_only(records):
    assert elm.decode_pid(1, 0xFE, [0]) is None
    assert messages(records, logging.WARNING) == []
    assert any("0xFE" in m for m in messages(records, logging.DEBUG))


def test_decoder_exception_is_logged_with_traceback(records, monkeypatch):
    def boom(_):
        raise ZeroDivisionError("boom")

    name, signal, _, size = elm.PID_TABLE[(1, 0x05)]
    monkeypatch.setitem(elm.PID_TABLE, (1, 0x05), (name, signal, boom, size))
    assert elm.decode_pid(1, 0x05, [100]) is None
    errors = [r for r in records.records if r.name == LOGGER and r.levelno == logging.ERROR]
    assert errors and errors[0].exc_info is not None


def test_malformed_dtc_chunk_is_skipped_and_logged(records):
    assert elm.parse_dtc_response("43 0301 ZZZZ 0420") == ["P0301", "P0420"]
    assert any("ZZZZ" in m for m in messages(records, logging.WARNING))


def test_response_buffer_logs_each_complete_response(records):
    buf = elm.ResponseBuffer()
    buf.feed(b"010C\r41 0C 1A")
    assert buf.get_response() is None
    buf.feed(b" F8\r\r>")
    assert buf.get_response() == "41 0C 1A F8"
    rx = [m for m in messages(records, logging.DEBUG) if m.startswith("RX ")]
    assert rx == ["RX 010C\\r41 0C 1A F8\\r\\r"]


def test_response_buffer_overflow_is_a_warning(records):
    buf = elm.ResponseBuffer()
    buf.feed(b"x" * 5000)
    assert any("no '>' prompt" in m for m in messages(records, logging.WARNING))


# --- desktop transcript and C++ parity --------------------------------------

def test_python_obd_logger_reaches_our_log_files(tmp_path, monkeypatch):
    monkeypatch.setattr(logging_config, "_initialized", False)
    monkeypatch.setattr(logging_config, "_get_log_dir", lambda: str(tmp_path))
    octave = logging.getLogger("octave")
    obd = logging.getLogger("obd")
    saved = (list(octave.handlers), octave.level, list(obd.handlers), obd.level)
    try:
        logging_config.setup_logging(debug=True, console=False, file=True)
        obd.debug("write: '010C\\r'")
        for h in octave.handlers:
            h.flush()
        assert "010C" in (tmp_path / "octave-debug.log").read_text(encoding="utf-8")
    finally:
        for h in octave.handlers:
            if h not in saved[0]:
                h.close()
        octave.handlers[:] = saved[0]
        octave.setLevel(saved[1])
        obd.handlers[:] = saved[2]
        obd.setLevel(saved[3])


def test_cpp_side_has_the_same_instrumentation():
    header = CPP_HEADER.read_text(encoding="utf-8")
    source = CPP_SOURCE.read_text(encoding="utf-8")
    assert "Q_DECLARE_LOGGING_CATEGORY(lcElm327)" in header
    assert "static QString printable(" in header
    assert 'Q_LOGGING_CATEGORY(lcElm327, "octave.elm327")' in source
    for text in ("not hex", "too short", "need ", "malformed DTC", "no '>' prompt", '"RX"'):
        assert text in source, text
