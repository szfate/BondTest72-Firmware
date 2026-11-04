"""Qt side of the tester connection.

TesterConnection owns the serial port (tester_serial.TesterSerial) and the
TesterSession, and moves received lines from the reader thread onto the Qt
event loop, so everything the window sees arrives as ordinary signals.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from . import protocol as p
from .models import TestResult
from .session import TESTER_NAME, TesterSession, Update
from .tester_serial import TesterSerial

HELLO_TIMEOUT_MS = 5000      # a device that hasn't answered HELLO by then isn't a tester
OVERDUE_CHECK_MS = 1000      # how often to ask the session whether a test is overdue


class TesterConnection(QObject):
    __test__ = False  # not a pytest test class, despite the name

    line_received = Signal(str)              # every line, for the log view
    line_sent = Signal(str)
    updated = Signal(object)                 # session.Update, after the session has applied it
    result_ready = Signal(object, bool)      # TestResult, live (False = GET_RESULTS replay)
    connected = Signal(str)                  # port
    disconnected = Signal(str, bool)         # reason (empty for a normal close), rejected:
                                             # True if the device turned out not to be a tester

    # Reader-thread → event-loop hops. Emitting a signal from another thread
    # queues the call into this object's thread. Each carries the generation
    # of the port it came from, so a notice still queued from a closed port
    # can't reach the next one.
    _line_from_thread = Signal(int, str)
    _closed_from_thread = Signal(int, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.session = TesterSession()
        self._serial: TesterSerial | None = None
        self._generation = 0
        self._line_from_thread.connect(self._on_line)
        self._closed_from_thread.connect(self._on_closed)
        self._overdue_timer = QTimer(self, interval=OVERDUE_CHECK_MS, timeout=self._check_overdue)
        self._hello_timer = QTimer(self, singleShot=True, interval=HELLO_TIMEOUT_MS,
                                   timeout=self._check_hello)

    @property
    def is_open(self) -> bool:
        return self._serial is not None

    @property
    def port(self) -> str:
        return self._serial.port if self._serial else ""

    def open(self, port: str) -> None:
        """Open `port` and query the tester. Raises serial.SerialException on failure."""
        self.close()
        self.session.reset()
        self._generation += 1
        generation = self._generation
        self._serial = TesterSerial(
            port,
            on_line=lambda line: self._line_from_thread.emit(generation, line),
            on_closed=lambda exc: self._closed_from_thread.emit(generation, str(exc) if exc else ""),
        )
        self.connected.emit(port)
        self._overdue_timer.start()
        self._hello_timer.start()
        for command in self.session.startup_commands():
            self.send(command)

    def close(self) -> None:
        if self._serial is not None:
            self._serial.close()        # reports through _on_closed

    def send(self, command: str) -> None:
        if self._serial is None:
            return
        try:
            self._serial.send(command)
        except OSError as exc:          # SerialException is an OSError
            self._closed_from_thread.emit(self._generation, str(exc))
            return
        self.line_sent.emit(command.rstrip("\n"))

    # ——— commands ———————————————————————————————————————————————————————————

    def run(self) -> None:
        self.send(p.cmd_run())

    def set_padmap(self, padmap_id: int) -> None:
        self.send(p.cmd_set_padmap(padmap_id))

    def set_default_padmap(self, padmap_id: int) -> None:
        self.send(p.cmd_set_default_padmap(padmap_id))

    def get_results(self) -> None:
        self.send(p.cmd_get_results())

    # ——— internals ——————————————————————————————————————————————————————————

    @Slot(int, str)
    def _on_line(self, generation: int, line: str) -> None:
        if generation == self._generation:
            self._handle_line(line)

    def _handle_line(self, line: str) -> None:
        self.line_received.emit(line)
        update: Update = self.session.feed(line)
        if update.close is not None:
            self._shut(update.close, rejected=True)
            return
        for command in update.send:
            self.send(command)
        self.updated.emit(update)
        if update.result is not None:
            result: TestResult = update.result
            self.result_ready.emit(result, update.live)

    @Slot(int, str)
    def _on_closed(self, generation: int, reason: str) -> None:
        if generation == self._generation:
            self._shut(reason, rejected=False)

    def _check_overdue(self) -> None:
        for command in self.session.overdue_commands():
            self.send(command)

    def _check_hello(self) -> None:
        if self._serial is not None and self.session.hello is None:
            self._shut(f"no reply to HELLO; not a {TESTER_NAME}?", rejected=True)

    def _shut(self, reason: str, rejected: bool) -> None:
        if self._serial is None:
            return
        serial, self._serial = self._serial, None
        self._generation += 1           # drop lines still queued from this port
        self._overdue_timer.stop()
        self._hello_timer.stop()
        serial.close()
        self.session.reset()
        self.disconnected.emit(reason, rejected)
