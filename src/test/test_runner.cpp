#include "test_runner.h"
#include "hal/kelvin.h"
#include "debug/log.h"
#include <Arduino.h>

TestRunner::TestRunner(MuxController& mux, AdcDriver& adc, DutDetector& dutDetector)
    : _mux(mux)
    , _adc(adc)
    , _dutDetector(dutDetector)
{
}

PadResult TestRunner::sweepPad(const TestCase& tc, MeasureDirections dirs) {
    PadResult pr = {};
    const float maxOhms = tc.thresholds->maxBondResistanceOhms;
    uint8_t adapterCh = _adapter->channelForPin(tc.adapterPin);
    uint8_t gndCh     = _adapter->channelForPin(tc.gndPin);

    if (tc.strategy == TestStrategy::CAP_SENSE) {
        const PullupLevel& lvl = PULLUP_LEVELS[PULLUP_LEVEL_COUNT - 1];  // strongest

        if (measuresForward(dirs)) {
            // forward: adapterPin driven + Kelvin-sensed, gndPin sinks
            measureKelvinCurve(_mux, _adc, adapterCh, gndCh, lvl.bus, lvl.ohms, tc.settleUs, maxOhms, pr.fwd);
        }
        if (measuresReverse(dirs)) {
            // reverse: gndPin driven + Kelvin-sensed, adapterPin sinks
            measureKelvinCurve(_mux, _adc, gndCh, adapterCh, lvl.bus, lvl.ohms, tc.settleUs, maxOhms, pr.rev);
        }

        // Classify on the last (settled) sample.
        bool fwdConducted = measuresForward(dirs) && pr.fwd[readingsPerDir(tc.strategy) - 1].conducted;
        bool revConducted = measuresReverse(dirs) && pr.rev[readingsPerDir(tc.strategy) - 1].conducted;
        pr.bond = (fwdConducted || revConducted) ? BondResult::GOOD : BondResult::OPEN;
        return pr;
    }

    bool anyConducted = false;
    for (uint8_t i = 0; i < PULLUP_LEVEL_COUNT; i++) {
        if (measuresForward(dirs)) {
            // forward: adapterPin driven + Kelvin-sensed, gndPin sinks
            PadReading fwd = measureKelvin(_mux, _adc, adapterCh, gndCh,
                                            PULLUP_LEVELS[i].bus, PULLUP_LEVELS[i].ohms, tc.settleUs, maxOhms);
            pr.fwd[i] = fwd;
            anyConducted |= fwd.conducted;
        }
        if (measuresReverse(dirs)) {
            // reverse: gndPin driven + Kelvin-sensed, adapterPin sinks
            PadReading rev = measureKelvin(_mux, _adc, gndCh, adapterCh,
                                            PULLUP_LEVELS[i].bus, PULLUP_LEVELS[i].ohms, tc.settleUs, maxOhms);
            pr.rev[i] = rev;
            anyConducted |= rev.conducted;
        }
    }

    pr.bond = anyConducted ? BondResult::GOOD : BondResult::OPEN;
    return pr;
}

void TestRunner::begin(AdapterBase& adapter, const PadMap& padMap, TestResult& out) {
    _adapter = &adapter;
    _padMap  = &padMap;
    _out     = &out;
    _running = true;

    out = {};
    out.slotCount = adapter.getDutCount();
    out.outcome   = TestOutcome::PASS;

    if (out.slotCount == 0 || out.slotCount > MAX_DUT_SLOTS) {
        LOG_E("test: invalid slot count %u", out.slotCount);
        out.outcome = TestOutcome::FAIL;
        out.slotCount = 0;
        finish();
        return;
    }
    _slot = 0;
    startSlot();
}

void TestRunner::startSlot() {
    _case = 0;
    _adapter->selectDut(_slot);
}

bool TestRunner::step() {
    if (!_running) return true;
    TestResult& result = *_out;
    SlotResult& sr = result.slots[_slot];

    if (_case < _padMap->caseCount) {
        const TestCase& tc = _padMap->cases[_case++];
        _mux.clearAll();
        PadResult pr = sweepPad(tc, _padMap->directions);

        // Full per-reading detail goes out via sendPadResult; keep this to a summary.
        LOG_I("slot%u apin%u die%u: result=%s", _slot, tc.adapterPin, tc.diePad,
              pr.bond == BondResult::GOOD ? "GOOD" : pr.bond == BondResult::OPEN ? "OPEN" : "NOT_TESTED");

        sr.byChannel[_adapter->channelForPin(tc.adapterPin)] = pr;
        sr.testedCount++;
        if (pr.bond == BondResult::GOOD) {
            sr.goodCount++;
        } else {
            // Every measured pad must pass for the run to PASS. A later
            // FAIL_DUT_REMOVED overwrites this.
            result.outcome = TestOutcome::FAIL;
        }
        return false;
    }

    // Slot done: a DUT pulled mid-test makes the remaining pads read OPEN,
    // so check it is still there before trusting them.
    sr.present = true;   // was present when the slot started
    if (!_dutDetector.checkNow()) {
        result.outcome = TestOutcome::FAIL_DUT_REMOVED;
        sr.tested = false;
        finish();
        return true;
    }
    sr.tested = true;

    if (++_slot >= result.slotCount) {
        finish();
        return true;
    }
    startSlot();
    return false;
}

void TestRunner::abort() {
    if (_running) LOG_W("test: aborted");
    finish();
}

void TestRunner::finish() {
    _mux.clearAll();
    _running = false;
}
