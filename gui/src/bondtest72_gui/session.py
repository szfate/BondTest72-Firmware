"""The tester as the host sees it: identity, adapter, pad maps and state.

TesterSession turns the stream of received lines into current state and
decides which queries to send to keep that state fresh. The tester announces
changes with events (EVENT DUT_INSERTED, ...) but not always the state they
lead to, so the session follows each one with GET_ADAPTER, whose reply carries
state=. Kept free of any GUI toolkit, like the rest of the core.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from . import protocol as p
from .assembler import ResultAssembler
from .models import TestResult

# States in which RUN and SET_PADMAP are accepted (protocol doc, State Machine).
RUN_STATES = frozenset({"READY", "PASS", "FAIL"})
PADMAP_STATES = frozenset({"ADAPTER_DETECTED", "READY", "WRONG_ORIENTATION", "PASS", "FAIL"})

# ERROR codes that mean there is no usable adapter.
_NO_ADAPTER_ERRORS = frozenset({1, 7})   # NO_ADAPTER, ADAPTER_NOT_PROVISIONED
_NOT_PROVISIONED = 7

TESTER_NAME = "BondTest72"    # HELLO name= of the tester; any other device is disconnected

# A full test takes a few seconds. Past this, the session asks for the tester's
# state again, so a lost SUMMARY (or a tester reset mid-test) can't leave the
# GUI waiting forever.
TEST_TIMEOUT = timedelta(seconds=15)

# What an operator should do about each EVENT FAULT msg= (protocol doc, EVENT FAULT).
FAULT_ACTIONS = {
    "ADAPTER_NOT_PROVISIONED": "The adapter's EEPROM is blank. Provision the adapter "
                               "(tools/provision.py or tools/setup_boards.py).",
    "ADAPTER_INIT_FAILED": "The adapter couldn't be set up. Re-seat the adapter.",
    "ADAPTER_SELF_TEST_FAILED": "The adapter's self-test failed. Re-seat the adapter; "
                                "if this persists, the adapter is faulty.",
    "CONNECTOR_SHORT": "A pad pin on the adapter connector is shorted to GND. "
                       "Clean and inspect the socket, then re-seat the adapter.",
    "EEPROM_WRITE_FAILED": "The adapter's EEPROM didn't take a write. Re-seat the adapter; "
                           "if this persists, its EEPROM is failing.",
}


def fault_text(fault: str | None) -> str:
    """Operator instructions for a fault, from its EVENT FAULT msg= (None if not known)."""
    if fault in FAULT_ACTIONS:
        return FAULT_ACTIONS[fault]
    detail = f" ({fault})" if fault else ""
    return f"The tester stopped with a fault{detail}. Re-seat the adapter; the serial log has the details."


@dataclass
class Update:
    """What one received line changed."""

    message: p.Message | None
    result: TestResult | None = None   # a finished test result, if this line completed one
    live: bool = False                 # True if `result` is a new test, False for a GET_RESULTS replay
    send: list[str] = field(default_factory=list)   # commands to write to the tester
    close: str | None = None           # disconnect, for this reason: the device isn't a tester


class TesterSession:
    """Feed it every received line; read the current state from its attributes."""

    __test__ = False  # not a pytest test class, despite the name

    def __init__(self, clock: Callable[[], datetime] = datetime.now) -> None:
        self._clock = clock
        self._assembler = ResultAssembler(clock=clock)
        self.hello: p.Hello | None = None
        self.adapter: p.AdapterInfo | None = None
        self.state: str | None = None             # None until the tester reports one (v1 never does)
        self.padmaps: list[p.PadmapEntry] = []
        self.last_error: p.Error | None = None
        self.fault: str | None = None             # EVENT FAULT msg=, while the tester is in FAULT
        self._padmaps_pending: list[p.PadmapEntry] = []
        self._test_running = False                # between TEST_START and the end of the test
        self._test_checked_at: datetime | None = None   # test start, or the last overdue re-query

    # ——— queries ————————————————————————————————————————————————————————————

    @property
    def active_padmap(self) -> int | None:
        if self.adapter and self.adapter.active is not None:
            return self.adapter.active
        return next((m.id for m in self.padmaps if m.active), None)

    @property
    def can_run(self) -> bool:
        if self.state is not None:
            return self.state in RUN_STATES
        return bool(self.adapter and self.adapter.dut)    # v1 firmware: best guess

    @property
    def can_set_padmap(self) -> bool:
        return self.state in PADMAP_STATES and bool(self.padmaps)

    def padmap_name(self, padmap_id: int) -> str:
        return next((m.name for m in self.padmaps if m.id == padmap_id), "")

    @property
    def old_protocol(self) -> bool:
        """True if the tester's firmware speaks an older protocol than this app."""
        return self.hello is not None and self.hello.proto < p.PROTOCOL_VERSION

    # ——— input ——————————————————————————————————————————————————————————————

    def startup_commands(self) -> list[str]:
        """Commands to send right after opening the port."""
        return [p.cmd_hello(), p.cmd_get_adapter(), p.cmd_list_padmaps()]

    def reset(self) -> None:
        """Forget everything, e.g. after the connection closed."""
        self.__init__(clock=self._clock)

    def overdue_commands(self) -> list[str]:
        """Commands to send if a test has run for longer than TEST_TIMEOUT; call
        it periodically. The reply's state= ends the test if it is over."""
        if not self._test_running or self._test_checked_at is None:
            return []
        now = self._clock()
        if now - self._test_checked_at < TEST_TIMEOUT:
            return []
        self._test_checked_at = now
        return [p.cmd_get_adapter()]

    def feed(self, line: str) -> Update:
        msg = p.parse_line(line)
        update = Update(msg)
        update.result = self._assembler.feed(msg)
        if update.result is not None:
            update.live = self._test_running

        match msg:
            case p.Hello():
                self.hello = msg
                if msg.name != TESTER_NAME:
                    update.close = f"not a {TESTER_NAME} (it reports name={msg.name or '?'})"
            case p.AdapterInfo():
                self.adapter = msg
                if msg.state is not None:
                    self.state = msg.state
                    if msg.state != "TESTING":
                        self._end_test()       # the test is over, even if its SUMMARY was lost
            case p.AdapterDetected():
                self.state = "ADAPTER_DETECTED"
                update.send += [p.cmd_get_adapter(), p.cmd_list_padmaps()]
            case p.SimpleEvent(name="ADAPTER_REMOVED"):
                self.adapter = None
                self.padmaps = []
                self.state = "NO_ADAPTER"
                self._end_test()               # the tester aborts a test without a SUMMARY
            case p.SimpleEvent():               # DUT_INSERTED, DUT_REMOVED, WRONG_ORIENTATION
                update.send.append(p.cmd_get_adapter())
            case p.EolWarning():
                update.send.append(p.cmd_get_adapter())
            case p.Fault():
                self.state = "FAULT"
                self.fault = msg.msg
                self._end_test()
            case p.TestStart():
                self.state = "TESTING"
                self._test_running = True
                self._test_checked_at = self._clock()
            case p.Summary() if self._test_running:
                self._end_test()
                self.state = msg.outcome         # PASS or FAIL
                update.send.append(p.cmd_get_adapter())   # refresh the ins/tests counters
            case p.PadmapEntry():
                self._padmaps_pending.append(msg)
            case p.Ok(command="LIST_PADMAPS"):
                self.padmaps, self._padmaps_pending = self._padmaps_pending, []
            case p.Ok(command="SET_PADMAP" | "SET_DEFAULT_PADMAP"):
                update.send += [p.cmd_get_adapter(), p.cmd_list_padmaps()]
            case p.Error():
                self.last_error = msg
                self._padmaps_pending = []
                if msg.code in _NO_ADAPTER_ERRORS:
                    self.adapter = None
                    self.padmaps = []
                    self._end_test()
                if msg.code == _NOT_PROVISIONED:
                    # A blank adapter always puts the tester in FAULT; this is
                    # how a host that connects later learns why.
                    self.state = "FAULT"
                    self.fault = "ADAPTER_NOT_PROVISIONED"
        if self.state != "FAULT":
            self.fault = None
        return update

    def _end_test(self) -> None:
        """The current test is over: drop any half-received result, so pads of
        an aborted test can't be recorded as part of a later one."""
        if self._test_running:
            self._assembler.reset()
        self._test_running = False
        self._test_checked_at = None
