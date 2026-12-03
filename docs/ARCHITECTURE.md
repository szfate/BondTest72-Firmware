# BondTest72 Firmware Architecture

> Full hardware context: `BondTest72_Overview.md` in the project OneDrive folder.

---

## Hardware Summary (firmware-relevant)

| Item | Detail |
|------|--------|
| MCU | RP2350 (Raspberry Pi Pico 2) |
| Tester board | BondTest72 r2 (hardware repo: `../bondtest72`) |
| Muxes | 3× CH446X (24:5 matrix), covering 72 channels; VEE ≈ −5 V from an ICL7660 (r2) |
| LEDs | 2× SK6812 addressable RGB, single GPIO, series chain (D1 status, D2 result) |
| Buttons | 1× start (10 kΩ external pullup), 1× reset |
| EEPROM | AT21CS01 (Microchip Single-Wire Interface — **not** Dallas/Maxim 1-Wire) |
| ADC | Internal RP2350 ADC; reads COM_D (ADC0/GP26), COM_A (ADC1/GP27), COM_C (ADC2/GP28) — only COM_A (Kelvin sense) is used by the production bond-test path; COM_D/COM_C are debug-only |
| USB | CDC serial to host PC |
| Adapter connector | 2×41 pin (82 pins): 72 measurement channels + 7 adapter-control GPIOs + power/GND |

The last pin of CON6 (adapter header) is dedicated to the AT21CS01 SWI data line.

---

## Layer Diagram

```
┌──────────────────────────────────────────────────────────┐
│                    Application Layer                     │
│      StateMachine  ·  HostProtocol  ·  LedManager        │
├──────────────────────────┬───────────────────────────────┤
│       Test Engine        │       Adapter Layer           │
│  TestRunner  PadMap      │  AdapterBase (interface)      │
│  PadMapRegistry          │  Mezzanine70 / Mezzanine70r2  │
│  DutDetector             │  AdapterRegistry              │
│                          │  EepromManager                │
├──────────────────────────┴───────────────────────────────┤
│               Hardware Abstraction Layer (HAL)           │
│   MuxController · AdcDriver · Kelvin (measurement)       │
│   SK6812Controller · Buttons · AT21CS01Driver            │
├──────────────────────────────────────────────────────────┤
│                    RP2350 / Arduino                      │
└──────────────────────────────────────────────────────────┘
```

---

## Directory Structure

```
src/
├── main.cpp                          # entry point — constructs and wires all layers
│
├── hal/
│   ├── mux.h / mux.cpp              # 3× CH446X bit-bang serial driver: setChannel(logicalPad, bus), clearAll()
│   ├── mux_map.h / mux_map.cpp      # MUX_MAP[72]: logical pad → (chip, channel); filled from schematic
│   ├── adc.h / adc.cpp              # ADC wrapper: readVoltage()
│   ├── kelvin.h / kelvin.cpp        # Kelvin resistance-sweep primitives (measureKelvin, measureKelvinCurve)
│   ├── sk6812.h / sk6812.cpp        # addressable LED driver, 2 pixels, single GPIO
│   ├── buttons.h / buttons.cpp      # debounced start button input
│   └── at21cs01.h / at21cs01.cpp    # Microchip SWI EEPROM driver (NOT Dallas 1-Wire)
│
├── adapter/
│   ├── adapter_base.h               # pure abstract interface
│   ├── eeprom_layout.h / .cpp       # EepromData struct + serialize/deserialize
│   ├── eeprom_manager.h / .cpp      # presence check, CRC-checked read/write, serial UID read
│   ├── mezzanine70.h / .cpp         # 1-DUT adapter (Mezzanine70 r1/r2 — r2 overrides only selfTest())
│   └── adapter_registry.h / .cpp   # (hwId) → AdapterBase* factory
│
├── test/
│   ├── pad_map.h                            # TestCase/PadMap structs, TestStrategy/PadType enums
│   ├── pad_map_registry.h / .cpp            # hardcoded PadMap instances (see PadMapRegistry below)
│   ├── dut_detector.h / dut_detector.cpp   # debounced presence/orientation polling via PadMap recipe
│   ├── test_runner.h / test_runner.cpp      # test orchestration, adapter-agnostic
│   └── result.h                             # result structs (per-pad, per-slot, per-run)
│
└── app/
    ├── state.h                      # State enum
    ├── state_machine.h / .cpp       # top-level states, drives LEDs/buttons; also owns adapter-liveness
    │                                # and DUT polling (no separate AdapterMonitor class)
    ├── led_manager.h / .cpp         # State → LED pattern mapping
    └── host_protocol.h / .cpp      # USB command/response protocol
```

---

## Key Timing Constants

Polling and settle intervals are named constants at the top of
`src/app/state_machine.h`; the DUT debounce count (`DUT_CONFIRM_COUNT`) is in
`src/test/dut_detector.h`.

---

## AT21CS01 EEPROM Layout

This is the single reference for the adapter EEPROM. Adapters in the field carry
this layout, so it can only be extended, never reinterpreted (see Layout versioning
below).

The record is 36 bytes at EEPROM address 0: a 32-byte header plus a 4-byte CRC-32.
Packed/unpacked by `eepromSerialize`/`eepromDeserialize` (`src/adapter/eeprom_layout.h/.cpp`):

```
Offset  Size  Field
──────  ────  ──────────────────────────────────────────────────
0       2     magic sentinel  { 0xB7, 0x72 }
2       1     hwId  (AdapterHardware enum: 0x01=Mezzanine70, 0x02=Mezzanine70r2)
3       1     rfu    (reserved, 0xFF — layout version byte, see below)
4       4     padmap_ids[4]  (0xFF-terminated list; the first usable entry is the
                              default — see PadMap Selection Priority;
                              SET_DEFAULT_PADMAP reorders it)
8       4     reserved (written 0x00)
12      4     designed_lifespan   (uint32, max insertions before EOL — set at manufacture)
16      4     date_of_manufacture (uint32, YYYYMMDD, e.g. 20260101)
20      4     insertion_count     (uint32, physical DUT insertions — wear metric)
24      4     test_count          (uint32, completed test runs)
28      4     eol_reached         (uint32: 0 = ok, 0xFFFFFFFF = EOL)
──────────────────────────────────────────────────────────────
32      4     CRC-32 over bytes 0–31
36..127       unused (not written by v1 firmware)
```

- **Byte order:** all 32-bit fields, including the CRC, are little-endian.
- **CRC:** CRC-32/ISO-HDLC (the zlib/Ethernet CRC: reflected polynomial
  `0xEDB88320`, init and final XOR `0xFFFFFFFF`) over bytes 0–31. In Python,
  `zlib.crc32(header)` gives the same value.
- **Read checks:** the magic must match and the CRC must verify; `rfu` and the
  reserved bytes 8–11 are not checked.

### Layout versioning

Byte 3 (`rfu`) is the layout version. `0xFF` means **v1**, the layout above, and
it keeps that meaning permanently: every adapter shipped so far has `0xFF` there.
Rules for any future layout:

- Firmware must keep reading `rfu = 0xFF` records as v1.
- A new layout uses another value in byte 3, and new data goes in bytes 36–127
  so the v1 header stays where it is.
- Pad map IDs in `padmap_ids` are stored on shipped adapters: an ID in use must
  never be renumbered or reused for a different pad map.

Also read separately (not part of this struct): a factory-burned 64-bit serial
number from the AT21CS01's security register (`AT21CS01Driver::readSerial()`),
exposed as the adapter's `aid=` on `ADAPTER`/`EVENT ADAPTER_DETECTED`/`EVENT TEST_START`.

- `insertion_count` — incremented on DUT **absent → present** transition
- `test_count` — incremented on each completed test run (after it completes)
- `eol_reached` — written by firmware when `insertion_count` exceeds
  `designed_lifespan` (a lifespan of N allows N tested insertions); drives the
  ID LED on the adapter board and blocks further testing (state → `EOL_ADAPTER`)
- If the CRC check fails on read → treat as `CrcError`; a blank (all-0xFF)
  EEPROM is distinguished as `Blank` (`EepromManager::ReadResult`) and reported
  to the host as `EVENT FAULT msg=ADAPTER_NOT_PROVISIONED` on arrival (and as
  `ERROR code=7 msg=ADAPTER_NOT_PROVISIONED` to commands that need an adapter),
  not a generic fault

---

## Adapter Layer

### AdapterBase Interface

```
getDutCount()             → number of DUT slots
selectDut(index)          → activate one slot (no-op for single-DUT adapters)
getAdapterHardware()      → hardware ID enum
getPinout()               → connector pinout; pad maps with the same pinout can run on this adapter
channelForPin(adapterPin) → adapter pin (1-indexed) → mux logical channel
selfTest(mux, adc)        → onboard reference-component sanity check, run once per adapter insertion; failure → FAULT
connectorIsolationSweep(mux, adc, padMap)  → checks for cross-pad shorts on the connector (default: no-op, true)
senseDutPresent(mux, adc, padMap)          → Kelvin sweep on presencePadA/B vs presenceThresholdV
senseDutFlipped(mux, adc, padMap)          → same sweep, mirrored pin pair (adapterPin → 71-adapterPin)
checkDutNow(mux, adc, padMap)              → one-shot presence check (used for the mid/post-test recheck)
setEolLed(bool) / tickEolLed()             → adapter-board EOL indicator (default: no-op)
```

### AdapterRegistry

Maps hardware ID to the correct subclass, instantiated in a static placement-new
buffer (no heap allocation).

```
(0x01)  → Mezzanine70    // 1 DUT; onboard diode used for selfTest()
(0x02)  → Mezzanine70r2  // same board; onboard diode replaced with a 1k precision
                          // resistor, so selfTest() is overridden to check measured
                          // resistance against 1kΩ instead of diode fwd/rev asymmetry
default → nullptr → FAULT (unknown adapter)
```

Everything else about r1/r2 (pad count, channel mapping, presence detection, EOL LED)
is identical — `Mezzanine70r2` subclasses `Mezzanine70` and overrides only
`getAdapterHardware()` and `selfTest()`.

---

## PadMap

Each PadMap describes one die project as a flat list of per-pad test cases —
there is no neighbour-relationship or pad-ring concept; every pad is tested
independently against its own reference pin (`pad_map.h`):

```cpp
struct TestCase {
    uint8_t               adapterPin;  // adapter pin under test (1-indexed)
    uint8_t               gndPin;      // adapter GND pin — reference/return for the sweep
    uint8_t               diePad;      // die pad number (for reporting)
    TestStrategy          strategy;    // STANDARD | CAP_SENSE
    PadType                padType;     // IO | VDDIO | VDD_CORE | PWR_AUX | GND
    uint16_t              settleUs;    // per-case settle time before sampling
    const TestThresholds* thresholds;  // resistance ceiling for GOOD/OPEN
};

struct PadMap {
    uint8_t         id;
    const char*     name;
    const TestCase* cases;
    uint8_t         caseCount;
    uint8_t         presencePadA;        // adapter pin pair used for DUT presence/orientation sensing
    uint8_t         presencePadB;        // (Kelvin-swept, not a simple continuity check)
    float           presenceThresholdV;  // sensed voltage below this, at any pullup level → DUT present
};
```

`STANDARD` pads get a Kelvin resistance sweep (280k/27.4k/2.49k pullup, in the
directions set by the pad map's `PadMap::directions`). `CAP_SENSE` pads
(VDDIO/VDD_CORE/PWR_AUX — real bypass caps
that can't settle fast enough at 280k/27.4k) instead sample a charging curve at
one fixed 2.49k pullup. See `TestRunner` below and `EVENT TEST_START`'s
`max_bond_r_ohms`/`current_list_ua`/`cap_time_list_us` in the host protocol doc
for exactly what's compared against what.

Pad maps are built into `PadMapRegistry` (ids 1–6 today, all for the
Mezzanine70 pinout). Each declares the adapter pinout it is written for
(`PadMap::pinout`); any map whose pinout matches the connected adapter's
(`AdapterBase::getPinout()`) can be selected. Hardware revisions with the same
connector wiring share a pinout, so Mezzanine70 r1 and r2 run the same maps.

### PadMap Selection Priority

1. Host sends `SET_PADMAP id=<n>` (or `SET_DEFAULT_PADMAP`) → replaces
   `_padMap` when no test is running, if the map's pinout fits the adapter.
   The DUT is re-sensed with the new map (`StateMachine::activatePadMap`).
   The choice lasts until the adapter is re-detected.
2. At adapter init (`StateMachine::selectPadMap`): the first ID in the adapter
   EEPROM's padmap list that is registered and fits the adapter's pinout.
   `SET_DEFAULT_PADMAP` moves an ID to the front of this list.
3. If none fit → the first registered map that fits the adapter's pinout.

---

## DUT Detector

`DutDetector::poll()` (`src/test/dut_detector.cpp`) runs every `DUT_POLL_INTERVAL_MS`
(250 ms) in all states **except TESTING, NO_ADAPTER, EOL_ADAPTER, FAULT** — driven
from `StateMachine::update()`, not a standalone ticker.

For each poll, delegates to the active `AdapterBase`:
- `senseDutPresent()` — Kelvin sweep (all 3 pullup levels) between `presencePadA`/`presencePadB`;
  present if any level reads below `presenceThresholdV`
- if not present, `senseDutFlipped()` — same sweep on the mirrored pin pair
  (`71 - presencePadA` / `71 - presencePadB`, for a 70-pad Mezzanine board), to
  distinguish "no DUT" from "DUT inserted backwards"

Transitions are debounced: a candidate state (PRESENT / WRONG_ORIENTATION / ABSENT)
must be seen on `DUT_CONFIRM_COUNT` (2) consecutive polls before an event fires,
to absorb connector bounce. `StateMachine` also holds off polling for
`DUT_INSERT_SETTLE_MS` right after an insertion event.

On **absent → present** (`DutEvent::INSERTED`):
1. Increment `insertion_count`, write EEPROM (`flushEeprom()` — also sets `eol_reached` if the limit is hit)
2. Transition to `READY` (or straight to `EOL_ADAPTER` if the limit was just hit)

On **present → absent** (`DutEvent::REMOVED`):
- If not in PASS/FAIL, transition to `ADAPTER_DETECTED`
- In PASS/FAIL: no state change — result LEDs stay lit; a later `RUN` or button
  press re-checks presence via `checkDutNow()` before starting another test
- Either way, runs `connectorIsolationSweep()` afterward to catch cross-pad shorts

On flipped-pin detection (`DutEvent::WRONG_ORIENTATION`): transition to `WRONG_ORIENTATION` state.

---

## Adapter Liveness

There is no separate `AdapterMonitor` class — this is folded into
`StateMachine::update()`/`checkAdapterAlive()`, called every
`ADAPTER_POLL_INTERVAL_MS` (1500 ms) in any state except `NO_ADAPTER`, and every
`ADAPTER_POLL_INTERVAL_FAST_MS` (100 ms) while `TESTING`:

```
checkAdapterAlive():
    if eepromMgr.isPresent(): return true
    // adapter physically removed
    abort a running test (no SUMMARY, counters not written)
    clear adapter's EOL LED, send EVENT ADAPTER_REMOVED, drop _adapter/_padMap
    transition → NO_ADAPTER
    return false
```

`isPresent()` is a minimal SWI transaction that returns success/fail without
modifying EEPROM state. In `NO_ADAPTER` state, a separate faster poll
(`ADAPTER_POLL_INTERVAL_FAST_MS`) watches for an adapter appearing, reads its
full EEPROM via `tryInitAdapter()`, instantiates the `AdapterBase` subclass via
`AdapterRegistry`, runs the adapter self-test and connector isolation sweep
(`StateMachine::checkAdapter()`), and transitions to `ADAPTER_DETECTED` (or
`EOL_ADAPTER` if already past its insertion limit, or `FAULT` on EEPROM
read/CRC failure, a failed self-test or a connector short).

---

## TestRunner

Adapter-agnostic. Receives an `AdapterBase&` and `PadMap&` (`src/test/test_runner.cpp`).
There is no neighbour concept — every `TestCase` is measured independently
against its own `gndPin`.

The runner is incremental: `begin()` starts a run and `StateMachine::update()`
calls `step()` once per `loop()` pass while in `TESTING`, so between pads the
main loop still answers host queries (other commands get `ERROR BUSY`), watches
the adapter and feeds the watchdog. A step is one test case — a few ms for a
STANDARD pad, up to ~50 ms for a CAP_SENSE pad measured in both directions — or
a slot's closing presence check. Removing the adapter `abort()`s the run.

```
begin(adapter, padMap, out):  reset out, slot = 0, adapter.selectDut(0)

step():                                      // true once the run is finished
    if a test case is left in this slot:
        result = sweepPad(adapter, tc)        // see below
        record result under this slot/channel
        return false
    if not dutDetector.checkNow():
        outcome = FAIL_DUT_REMOVED; return true    // DUT pulled mid-test
    next slot (adapter.selectDut), or return true after the last one
    // PASS only if every tested pad's result is GOOD
```

The state machine sends the results (`SLOT`/`PAD`/`SUMMARY`) once the run has
finished and the counters are written.

A hardware watchdog (`WATCHDOG_TIMEOUT_MS` in `src/main.cpp`, 2 s) resets the
tester if `loop()` stops running; the longest blocking stretch is adapter
arrival at boot, well under a second.

`sweepPad(adapter, tc)`:
- **STANDARD** (most IO pads): for each of the 3 pullup levels (280k/27.4k/2.49k,
  low-current-first) takes one reading per measured direction (forward =
  `adapterPin` driven + Kelvin-sensed with `gndPin` sinking; reverse = roles
  swapped). Which directions are measured is set per pad map
  (`PadMap::directions`): 3 readings for reverse-only maps, 6 for `BOTH`.
  `conducted` = apparent resistance below
  `tc.thresholds->maxBondResistanceOhms` on that reading. Pad is `GOOD` if
  *any* reading conducted (see the rationale for a resistance ceiling over a
  voltage margin in `pad_map.h`).
- **CAP_SENSE** (VDDIO/VDD_CORE/PWR_AUX): single 2.49k pullup, one 5-point
  charging-curve sample set (`measureKelvinCurve`) per measured direction
  instead of one settled reading — classification uses
  only the last (most-settled) sample of each direction.

Apparent resistance: `R = Rpu · V / (VCC − V)`, from the Kelvin voltage read on
COM_A (Bus::A) while the pad under test is driven through one of the pullup
buses (Bus::C/D/E → 280k/27.4k/2.49k) and the reference pin sinks to Bus::B (tester
GND). COM_D/COM_C are not part of this measurement (see Hardware Summary).

### Result Classification

There is no fixed voltage-threshold table — classification is a single
resistance ceiling (`TestThresholds::maxBondResistanceOhms`, currently 60kΩ,
see the calibration note at `kThresh` in `pad_map_registry.cpp`), applied
uniformly at every pullup level via `classifyVoltage()` in `hal/kelvin.cpp`:

- Apparent resistance **below the ceiling at any of the measured-direction
  readings (every reading for STANDARD, the final sample for CAP_SENSE)** →
  `GOOD`
- No reading below the ceiling → `OPEN`

Pad maps for DUTs with bypass caps measure reverse only, so the adapter-side
bypass cap is never charged (latch-up defence in depth; VEE ≈ −VSYS keeps the
CH446X out of reach of latch-up, see `src/hal/kelvin.cpp`). Capless DUTs (MOSB) measure both directions (`PadMap::directions`). The `PAD` line's `method=` field
encodes which directions it carries — `STD`/`STD_FW`/`STD_REV` for STANDARD,
`CAP`/`CAP_FW`/`CAP_REV` for CAP_SENSE, with the corresponding `rf=`/`rr=`/
`vf=`/`vr=`/`vfs=`/`vrs=` groups present only for measured directions — see
`docs/BONDTEST72_HOST_PROTOCOL.md`.

---

## State Machine

```
BOOT ──────────────────────────────────────────────► FAULT
  │ EEPROM ok + self-test ok                          ▲
  ▼                                                   │ mux/ADC error,
NO_ADAPTER ◄────────────────────────────┐             │ unknown adapter
  │ adapter detected                   │             │
  ▼                                    │ adapter     │
ADAPTER_DETECTED                       │ removed     │
  │ DUT detected                       │             │
  ▼                                    │             │
READY ──── button pressed ──► TESTING ─┤             │
  ▲                               │    │             │
  │ new DUT detected              │    └─────────────┘
  │ (from PASS or FAIL)           ▼
  │                          PASS / FAIL
  └──────────────────────────────┘
         (result LEDs stay lit after DUT removed;
          cleared only when new DUT is detected)
```

---

## LED Behaviour (2× SK6812, positions 0–1)

| State | LED 0 (D1) — Status | LED 1 (D2) — Result |
|-------|--------------------|---------------------|
| NO_ADAPTER / EOL_ADAPTER | dim red | dim red |
| ADAPTER_DETECTED | yellow slow blink | off |
| READY | yellow solid | off |
| TESTING | yellow solid | off |
| WRONG_ORIENTATION | red slow blink | off |
| PASS | off | green solid |
| FAIL | off | red solid |
| FAULT | red fast blink | off |

The result LED shows only test outcomes; FAULT is an adapter/tester condition
and blinks on the status LED.

The result LED (PASS / FAIL) stays lit while the DUT is absent. Cleared when the next DUT
is detected, transitioning back to READY.

---

## Host Protocol (USB CDC)

Line-oriented text protocol using `key=value` pairs for all messages with arguments. 115200 baud.

### Commands (host → tester)

```
RUN                              trigger test (same as button press)
GET_ADAPTER                      query adapter info
GET_RESULTS                      re-send last result set
LIST_PADMAPS                     list pad maps usable with the connected adapter
SET_PADMAP id=<uint>             select active pad map for this adapter session
SET_DEFAULT_PADMAP id=<uint>     store pad map as the adapter's default, and select it
SET_BUTTON enabled=<0|1>         enable/disable START button (RAM only; re-enabled on reset or host port close)
PROVISION hw=<uint> padmap=<uint>[,<uint>...] lifespan=<uint> date=<YYYYMMDD>  write adapter EEPROM (factory use)
```

### Events and responses (tester → host)

```
EVENT ADAPTER_DETECTED aid=<hex16> ahw=<uint> pm=<uint>[,<uint>...] active=<uint>
EVENT ADAPTER_REMOVED
EVENT DUT_INSERTED
EVENT DUT_REMOVED
EVENT TEST_START aid=<hex16> ahw=<uint> ins=<uint> tests=<uint> pm=<uint>[,<uint>...] active=<uint> current_list_ua=<f,f,f> [max_bond_r_ohms=<float>] [cap_time_list_us=<uint,...>]
EVENT EOL_WARNING ins=<uint>
EVENT WRONG_ORIENTATION
EVENT BUTTON_IGNORED                                  # START pressed while the host has it disabled
EVENT FAULT msg=<string>

ADAPTER aid=<hex16> ahw=<uint> pm=<uint>[,<uint>...] active=<uint> lifespan=<uint> mfg_date=<YYYYMMDD> ins=<uint> tests=<uint> eol=<0|1> dut=<0|1> state=<string> button=<0|1>

SLOT slot=<uint> present=<0|1> tested=<0|1>          # sent before that slot's PAD lines

PAD slot=<uint> apin=<uint> dp=<uint> type=<IO|VDDIO|VDD_CORE|PWR_AUX|GND> method=STD_REV result=<GOOD|OPEN> rr=<f,f,f> vr=<f,f,f>
PAD slot=<uint> apin=<uint> dp=<uint> type=<IO|VDDIO|VDD_CORE|PWR_AUX|GND> method=CAP_REV result=<GOOD|OPEN> vrs=<f,f,f,f,f>

SUMMARY outcome=<PASS|FAIL> good=<uint> tested=<uint> [fail_reason=DUT_REMOVED]

OK PROVISION
OK SET_BUTTON enabled=<0|1>

ERROR code=<uint> msg=<string>
```

### Error codes

The full list, with the `msg=` values, is in
[BONDTEST72_HOST_PROTOCOL.md — Error Responses](BONDTEST72_HOST_PROTOCOL.md#error-responses).

---

## Mid-Test Removal

DUT polling is **suspended during TESTING** to avoid MUX contention.

If the DUT is removed mid-test, the ESD diode path disappears and remaining pads read
as open (~3.3 V) — they naturally register as FAIL. At the end of each slot,
`TestRunner` performs one `dutDetector.checkNow()`:
- DUT absent → `outcome = FAIL_DUT_REMOVED` (`SUMMARY ... fail_reason=DUT_REMOVED`)
- Result is sent to host; state machine transitions to FAIL

If the adapter is removed mid-test, the liveness poll (every 100 ms while
testing) aborts the run: `EVENT ADAPTER_REMOVED`, no result lines, and the
counters are not written.

---

## Deferred / Future Work

| Item | Notes |
|------|-------|
| External ADC reference | Optional external Vref for Pico 2 ADC — not needed for MVP |
| PadMap over USB | `SET_PADMAP` with full map payload (for new die projects without firmware update) |
| EOL service limit values | Per-model thresholds TBD; placeholders in AdapterRegistry |
