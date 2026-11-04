"""Smoke tests for the main window, rendered offscreen."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from bondtest72_gui import main_window as mw  # noqa: E402
from bondtest72_gui.assembler import ResultAssembler  # noqa: E402
from bondtest72_gui import protocol as p  # noqa: E402


@pytest.fixture
def window(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("BondTest72-tests")
    QCoreApplication.setApplicationName("BondTest72-tests")
    QSettings().clear()
    QSettings().setValue("results_folder", str(tmp_path))
    # Never find (and auto-connect to) a real tester on the bench.
    monkeypatch.setattr(mw, "find_tester_ports", lambda: [])
    w = mw.MainWindow()
    w.show()
    app.processEvents()
    yield w
    w.close()
    QSettings().clear()


def trace_result(trace_lines):
    assembler = ResultAssembler()
    results = [r for line in trace_lines if (r := assembler.feed(p.parse_line(line)))]
    return results[0]


def test_starts_disconnected(window):
    assert not window._run_button.isEnabled()
    assert window._connect_button.text() == "Connect"


def test_shows_the_default_pad_maps_die_until_a_tester_reports_one(window):
    assert window._die_view._shape is mw.shape_for_padmap(mw.DEFAULT_PADMAP) is not None


def test_live_result_is_shown_recorded_and_tagged(window, trace_lines, tmp_path):
    window._sample_edit.setText("PANEL-7")
    window._on_result(trace_result(trace_lines), True)

    assert window._banner.text().startswith("FAIL  0/64")
    assert [panel.pad_count for panel in window._panels] == [56, 8]
    [saved] = tmp_path.glob("*.jsonl")
    assert '"panel_id":"PANEL-7"' in saved.read_text()


def test_replayed_result_is_not_recorded(window, trace_lines, tmp_path):
    window._on_result(trace_result(trace_lines), False)
    assert window._history_list.count() == 1
    assert list(tmp_path.glob("*.jsonl")) == []


def test_changing_the_pad_map_clears_the_result_and_redraws_the_die(window, trace_lines):
    feed = window._conn._handle_line
    for line in ["ADAPTER aid=0000AA ahw=2 pm=2,3 ins=1 tests=1 dut=1 active=2 state=READY",
                 "PADMAP id=2 pads=64 default=1 active=1 name=1x1 Mezzanine70 v2",
                 "PADMAP id=3 pads=72 default=0 active=0 name=1x0p5",
                 "OK LIST_PADMAPS"]:
        feed(line)
    window._on_result(trace_result(trace_lines), False)
    assert window._shown is not None

    feed("ADAPTER aid=0000AA ahw=2 pm=2,3 ins=1 tests=1 dut=1 active=2 state=PASS")    # same map: result stays
    assert window._shown is not None

    feed("ADAPTER aid=0000AA ahw=2 pm=2,3 ins=1 tests=1 dut=1 active=3 state=READY")   # after SET_PADMAP id=3
    assert window._shown is None
    assert [panel.pad_count for panel in window._panels] == [0, 0]
    assert window._die_view._shape is mw.shape_for_padmap(3)
    assert window._history_list.count() == 1 and window._history_list.currentRow() == -1


def test_dropdown_marks_the_default_and_set_as_default_stores_the_active_map(window):
    class FakeSerial:
        sent: list[str] = []

        def send(self, command):
            self.sent.append(command)

    window._conn._serial = serial = FakeSerial()
    feed = window._conn._handle_line
    for line in ["ADAPTER aid=0000AA ahw=2 pm=2,3 ins=1 tests=1 dut=1 active=3 state=READY",
                 "PADMAP id=2 pads=64 default=1 active=0 name=1x1 Mezzanine70 v2",
                 "PADMAP id=3 pads=72 default=0 active=1 name=1x0p5",
                 "OK LIST_PADMAPS"]:
        feed(line)
    texts = [window._padmap_combo.itemText(i) for i in range(window._padmap_combo.count())]
    assert texts == ["2 · 1x1 Mezzanine70 v2  (default)", "3 · 1x0p5"]
    assert window._padmap_combo.currentText() == "3 · 1x0p5"

    window._default_button.click()
    assert serial.sent[-1] == "SET_DEFAULT_PADMAP id=3\n"

    for line in ["OK SET_DEFAULT_PADMAP id=3",
                 "PADMAP id=3 pads=72 default=1 active=1 name=1x0p5",
                 "PADMAP id=2 pads=64 default=0 active=0 name=1x1 Mezzanine70 v2",
                 "OK LIST_PADMAPS"]:
        feed(line)
    assert window._padmap_combo.currentText() == "3 · 1x0p5  (default)"
    assert not window._default_button.isEnabled()      # already the default
    window._conn._serial = None


def test_set_as_default_stores_the_map_picked_before_the_tester_confirms_it(window):
    class FakeSerial:
        def __init__(self):
            self.sent: list[str] = []

        def send(self, command):
            self.sent.append(command)

    window._conn._serial = serial = FakeSerial()
    feed = window._conn._handle_line
    for line in ["ADAPTER aid=0000AA ahw=2 pm=2,3,5 ins=1 tests=1 dut=1 active=3 state=READY",
                 "PADMAP id=2 pads=64 default=1 active=0 name=1x1 Mezzanine70 v2",
                 "PADMAP id=3 pads=72 default=0 active=1 name=1x0p5",
                 "PADMAP id=5 pads=64 default=0 active=0 name=other",
                 "OK LIST_PADMAPS"]:
        feed(line)

    index = window._padmap_combo.findData(5)
    window._padmap_combo.setCurrentIndex(index)
    window._padmap_combo.activated.emit(index)         # user picks map 5; no reply yet
    window._default_button.click()
    assert serial.sent[-2:] == ["SET_PADMAP id=5\n", "SET_DEFAULT_PADMAP id=5\n"]
    window._conn._serial = None


def test_toolbar_button_hides_the_bottom_panel_and_the_choice_is_remembered(window):
    assert not window._dock.isHidden() and window._panel_button.isChecked()
    window._panel_button.click()
    assert window._dock.isHidden() and not window._panel_button.isChecked()

    window.close()
    reopened = mw.MainWindow()
    assert reopened._dock.isHidden() and not reopened._panel_action.isChecked()
    reopened._panel_action.trigger()                  # View menu / Ctrl+J
    assert not reopened._dock.isHidden() and reopened._panel_button.isChecked()
    reopened.close()


def test_app_icon_loads(window):
    from PySide6.QtGui import QIcon

    from bondtest72_gui.app import ICON
    assert not QIcon(str(ICON)).pixmap(64, 64).isNull()


def test_fault_is_shown_with_its_action_until_the_tester_leaves_fault(window, trace_lines):
    feed = window._conn._handle_line
    window._on_result(trace_result(trace_lines), False)          # viewing an old result
    feed("EVENT FAULT msg=CONNECTOR_SHORT")
    assert window._shown is None                                 # back to the live view
    assert window._banner.text() == "Tester fault"
    assert "socket" in window._banner_detail.text()
    feed("EVENT DUT_REMOVED")                                    # any later update keeps it
    assert window._banner.text() == "Tester fault"
    feed("EVENT ADAPTER_REMOVED")
    assert window._banner.text() != "Tester fault"


def test_rejected_port_is_not_auto_connected_again(window, monkeypatch):
    from bondtest72_gui.tester_serial import PortInfo
    port = PortInfo("/dev/other", "Pico", "")
    monkeypatch.setattr(mw, "find_tester_ports", lambda: [port])
    opened = []
    monkeypatch.setattr(window, "_open_port", lambda device, quiet: opened.append(device))
    window._port = "/dev/other"
    window._on_disconnected("not a BondTest72", True)
    window._poll_ports()
    assert opened == []
    monkeypatch.setattr(mw, "find_tester_ports", lambda: [])      # unplugged …
    window._poll_ports()
    monkeypatch.setattr(mw, "find_tester_ports", lambda: [port])  # … and back: may be a tester now
    window._poll_ports()
    assert opened == ["/dev/other"]
