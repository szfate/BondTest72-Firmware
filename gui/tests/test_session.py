from datetime import datetime

from bondtest72_gui import protocol as p
from bondtest72_gui.session import TEST_TIMEOUT, TesterSession, fault_text

ADAPTER_READY = ("ADAPTER aid=00000000000000AA ahw=2 pm=2,5 active=2 lifespan=9999 "
                 "mfg_date=20261015 ins=1 tests=4 eol=0 dut=1 state=READY")


def feed_all(session, lines):
    return [session.feed(line) for line in lines]


def test_startup_queries_identity_adapter_and_padmaps():
    assert TesterSession().startup_commands() == [p.cmd_hello(), p.cmd_get_adapter(), p.cmd_list_padmaps()]


def test_adapter_reply_sets_state_and_active_padmap():
    s = TesterSession()
    s.feed(ADAPTER_READY)
    assert s.state == "READY" and s.active_padmap == 2
    assert s.can_run


def test_padmap_list_is_replaced_only_when_the_reply_completes():
    s = TesterSession()
    feed_all(s, ["PADMAP id=1 pads=63 default=0 active=0 name=old", "OK LIST_PADMAPS"])
    s.feed("PADMAP id=2 pads=64 default=1 active=1 name=1x1 Mezzanine70 v2")
    assert [m.id for m in s.padmaps] == [1]              # second reply still arriving
    s.feed("OK LIST_PADMAPS")
    assert [m.id for m in s.padmaps] == [2]
    assert s.padmap_name(2) == "1x1 Mezzanine70 v2"


def test_events_trigger_a_state_refresh():
    s = TesterSession()
    assert s.feed("EVENT DUT_INSERTED").send == [p.cmd_get_adapter()]
    assert s.feed("EVENT ADAPTER_DETECTED aid=AA ahw=2 pm=2 active=2").send == [
        p.cmd_get_adapter(), p.cmd_list_padmaps()]
    assert s.feed("OK SET_PADMAP id=3").send == [p.cmd_get_adapter(), p.cmd_list_padmaps()]


def test_adapter_removed_clears_adapter_and_padmaps():
    s = TesterSession()
    feed_all(s, [ADAPTER_READY, "PADMAP id=2 pads=64 default=1 active=1 name=x", "OK LIST_PADMAPS",
                 "EVENT ADAPTER_REMOVED"])
    assert s.adapter is None and s.padmaps == [] and s.state == "NO_ADAPTER"
    assert not s.can_run and not s.can_set_padmap


def test_no_adapter_error_clears_adapter():
    s = TesterSession()
    feed_all(s, [ADAPTER_READY, "ERROR code=1 msg=NO_ADAPTER"])
    assert s.adapter is None and s.last_error == p.Error(1, "NO_ADAPTER")


def test_real_trace_gives_one_live_result(trace_lines):
    s = TesterSession(clock=lambda: datetime(2026, 10, 18, 12, 0))
    updates = feed_all(s, trace_lines)
    finished = [u for u in updates if u.result is not None]
    assert len(finished) == 1 and finished[0].live
    assert finished[0].send == [p.cmd_get_adapter()]
    assert s.state == "FAIL"
    assert s.hello is not None and s.hello.uid == "0000000000000001"


def test_get_results_replay_is_not_live(trace_lines):
    s = TesterSession()
    feed_all(s, trace_lines)
    replay = [line for line in trace_lines if line.startswith(("SLOT", "PAD ", "SUMMARY"))]
    finished = [u for u in feed_all(s, replay) if u.result is not None]
    assert len(finished) == 1 and not finished[0].live
    assert s.state == "FAIL"                              # a replay doesn't change state


def test_v1_firmware_without_state_falls_back_to_dut_flag():
    s = TesterSession()
    s.feed("ADAPTER aid=00 ahw=1 pm=2 lifespan=100 mfg_date=20260601 ins=3 tests=2 eol=0 dut=1")
    assert s.state is None and s.can_run


# ——— test end, faults and device identity ——————————————————————————————————

def _test_lines(trace_lines):
    start = next(line for line in trace_lines if line.startswith("EVENT TEST_START"))
    replay = [line for line in trace_lines if line.startswith(("SLOT", "PAD ", "SUMMARY"))]
    return start, replay


def test_fault_ends_the_test_and_drops_its_pads(trace_lines):
    start, replay = _test_lines(trace_lines)
    s = TesterSession()
    feed_all(s, [start, *replay[:4], "EVENT FAULT msg=EEPROM_WRITE_FAILED"])
    assert s.state == "FAULT" and s.fault == "EEPROM_WRITE_FAILED"

    finished = [u for u in feed_all(s, replay) if u.result is not None]   # a later GET_RESULTS
    assert len(finished) == 1 and not finished[0].live
    assert len(finished[0].result.pads) == 64              # none of the aborted test's pads


def test_adapter_removed_mid_test_ends_it_without_a_result(trace_lines):
    start, replay = _test_lines(trace_lines)
    s = TesterSession()
    feed_all(s, [start, "EVENT ADAPTER_REMOVED"])
    assert s.state == "NO_ADAPTER"
    finished = [u for u in feed_all(s, replay) if u.result is not None]
    assert len(finished) == 1 and not finished[0].live


def test_overdue_test_is_requeried_and_ended_by_the_reply(trace_lines):
    start, _ = _test_lines(trace_lines)
    now = [datetime(2026, 11, 4, 12, 0, 0)]
    s = TesterSession(clock=lambda: now[0])
    s.feed(start)
    assert s.overdue_commands() == []
    now[0] += TEST_TIMEOUT
    assert s.overdue_commands() == [p.cmd_get_adapter()]
    assert s.overdue_commands() == []                      # once per timeout, not every call
    s.feed(ADAPTER_READY)                                  # the tester has moved on
    assert s.state == "READY"
    now[0] += TEST_TIMEOUT
    assert s.overdue_commands() == []


def test_testing_reply_keeps_the_test_running(trace_lines):
    start, replay = _test_lines(trace_lines)
    s = TesterSession()
    feed_all(s, [start, ADAPTER_READY.replace("state=READY", "state=TESTING")])
    finished = [u for u in feed_all(s, replay) if u.result is not None]
    assert finished[0].live


def test_fault_is_cleared_when_the_tester_leaves_fault():
    s = TesterSession()
    s.feed("EVENT FAULT msg=CONNECTOR_SHORT")
    assert s.fault == "CONNECTOR_SHORT"
    s.feed("EVENT ADAPTER_REMOVED")
    assert s.fault is None and s.state == "NO_ADAPTER"


def test_not_provisioned_error_reports_the_fault():
    s = TesterSession()
    s.feed("ERROR code=7 msg=ADAPTER_NOT_PROVISIONED")
    assert s.state == "FAULT" and s.fault == "ADAPTER_NOT_PROVISIONED"
    assert "Provision" in fault_text(s.fault)


def test_unknown_fault_still_gets_instructions():
    assert "SOMETHING_NEW" in fault_text("SOMETHING_NEW")
    assert "Re-seat" in fault_text(None)


def test_hello_from_another_device_closes_the_connection():
    s = TesterSession()
    assert s.feed("HELLO name=BondTest72 build=x uid=01 proto=4").close is None
    assert "OtherPico" in s.feed("HELLO name=OtherPico build=x uid=01").close


def test_old_firmware_protocol_is_flagged():
    s = TesterSession()
    s.feed(f"HELLO name=BondTest72 build=x uid=01 proto={p.PROTOCOL_VERSION - 1}")
    assert s.old_protocol
    s.feed(f"HELLO name=BondTest72 build=x uid=01 proto={p.PROTOCOL_VERSION}")
    assert not s.old_protocol
