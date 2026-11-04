"""TesterConnection: device identity checks and stale reader-thread notices."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication  # noqa: E402

from bondtest72_gui.connection import TesterConnection  # noqa: E402


class FakeSerial:
    port = "/dev/fake"

    def __init__(self):
        self.sent: list[str] = []
        self.closed = False

    def send(self, command):
        self.sent.append(command)

    def close(self):
        self.closed = True


@pytest.fixture
def conn():
    QCoreApplication.instance() or QCoreApplication([])
    c = TesterConnection()
    c._serial = FakeSerial()
    c._generation = 1
    closes: list[tuple[str, bool]] = []
    c.disconnected.connect(lambda reason, rejected: closes.append((reason, rejected)))
    c.closes = closes
    return c


def test_another_device_is_disconnected_and_rejected(conn):
    serial = conn._serial
    conn._on_line(1, "HELLO name=OtherPico build=x uid=01")
    assert serial.closed and not conn.is_open
    [(reason, rejected)] = conn.closes
    assert rejected and "OtherPico" in reason


def test_no_hello_reply_is_rejected(conn):
    conn._check_hello()
    assert conn.closes and conn.closes[0][1]


def test_tester_is_kept(conn):
    conn._on_line(1, "HELLO name=BondTest72 build=x uid=01 proto=4")
    conn._check_hello()
    assert conn.is_open and conn.closes == []


def test_notices_from_a_closed_port_are_ignored(conn):
    conn._on_line(0, "HELLO name=OtherPico build=x uid=01")    # queued from an earlier port
    conn._on_closed(0, "device reports readiness to read but returned no data")
    assert conn.is_open and conn.closes == [] and conn.session.hello is None


def test_lines_queued_after_close_are_dropped(conn):
    conn._on_closed(1, "USB unplugged")
    assert conn.closes == [("USB unplugged", False)]
    conn._on_line(1, "HELLO name=BondTest72 build=x uid=01 proto=4")
    assert conn.session.hello is None
