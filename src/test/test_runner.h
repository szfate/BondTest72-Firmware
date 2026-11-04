#pragma once
#include "pad_map.h"
#include "result.h"
#include "dut_detector.h"
#include "hal/mux.h"
#include "hal/adc.h"
#include "adapter/adapter_base.h"

// Runs a test one step at a time, so the main loop keeps answering the host
// and watching the adapter between pads. A step is one test case (a few ms,
// up to ~50 ms for a CAP_SENSE pad in both directions) or a slot's closing
// DUT presence check.
class TestRunner {
public:
    TestRunner(MuxController& mux, AdcDriver& adc, DutDetector& dutDetector);

    // Starts a run. The result is written into `out` (caller-owned storage,
    // ~9 KB, too large for the stack) as the run goes. `adapter`, `padMap` and
    // `out` must stay valid until step() returns true or abort() is called.
    void begin(AdapterBase& adapter, const PadMap& padMap, TestResult& out);

    // Runs the next step. Returns true once the run is finished and `out`
    // holds the complete result (also when nothing is running).
    bool step();

    // Stops a run in progress and opens every switch. `out` is left partial.
    void abort();

    bool running() const { return _running; }

private:
    PadResult sweepPad(const TestCase& tc, MeasureDirections dirs);
    void      startSlot();
    void      finish();

    MuxController& _mux;
    AdcDriver&     _adc;
    DutDetector&   _dutDetector;

    AdapterBase*   _adapter = nullptr;
    const PadMap*  _padMap  = nullptr;
    TestResult*    _out     = nullptr;
    uint8_t        _slot    = 0;
    uint8_t        _case    = 0;   // next test case in the current slot
    bool           _running = false;
};
