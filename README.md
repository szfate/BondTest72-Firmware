# BondTest72 Firmware

Firmware for the BondTest72 wirebond integrity tester — a bench instrument for testing bare IC die (up to 72 pads) from [wafer.space](https://wafer.space) runs.

---

## How it works

The tester measures each die pad with a Kelvin resistance sweep. The pad under test is driven through one of three pullup strengths (280 kΩ / 27.4 kΩ / 2.49 kΩ — ~10/100/1000 µA through a good bond, weakest current first; values calculated from bench IV measurements) against the pad map's GND reference pin, and the driven node is Kelvin-sensed on COM_A. The apparent bond resistance `R = Rpu · V / (VCC − V)` is computed for each reading; a pad is **GOOD** if any reading falls below the resistance ceiling (60 kΩ), **OPEN** if none do — there is no fixed voltage-threshold table.

```
                        3.3 V
                          │
                 280k / 27.4k / 2.49k   ← pullup sweep, weakest current first
                          │
       driven pin ────────┤ ← Kelvin sense (COM_A, ADC1)
                          │
                   path under test
             (bond · die trace · ESD structure)
                          │
      reference pin ──────┴──→ tester GND return (Bus::B)
```

The measured directions are set per pad map (`PadMap::directions` in `src/test/pad_map.h`). Pad maps for DUTs with bypass caps measure **reverse only**, so the adapter-side bypass cap is never charged; capless DUTs (MOSB) measure both directions.

### Test strategies

Each pad map is a flat list of per-pad test cases — every pad is measured independently against its own reference pin (there is no neighbour-ring concept):

1. **STANDARD** — most IO pads. One reading per pullup level per measured direction (3 readings for a reverse-only pad map, 6 for both directions).
2. **CAP_SENSE** — pads with a real bypass/decoupling cap (VDDIO/VDD_CORE/PWR_AUX) that can't settle at 280k/27.4k (τ = R·C). Uses only the 2.49k level and samples a 5-point charging curve; classification uses the final (most-settled) sample.

Before every reading the pad and its return are grounded to a known baseline, and the driven node is drained again before the mux releases — the order is defence in depth against CH446X latch-up, which the board's negative VEE keeps out of reach (`groundAndDischarge`/`drainAndRelease` in `src/hal/kelvin.cpp`).

---

## Hardware

The system is a two-board design:

```
┌──────────────────────────────────┐     ┌──────────────────────────┐
│         Tester Board             │     │       Adapter Board      │
│                                  │     │                          │
│  RP2350 (Raspberry Pi Pico 2)    │     │  DUT connector (70-pin)  │
│  3× CH446X matrix analog MUX ───────── │  AT21CS01 EEPROM         │
│  2× SK6812 RGB LED               │     │  (carries pad map ID)    │
│  Start button                    │     │                          │
│  USB CDC to host PC              │     └──────────────────────────┘
└──────────────────────────────────┘
```

The adapter board is specific to a DUT connector and its pinout, not to a die: the pad map describes the die. Different adapters can also support testing customer boards directly, provided a compatible connector is used. The adapter's EEPROM stores metadata (hardware ID, pad map IDs, insertion count, manufacturing date), and the firmware selects the adapter's default pad map when it is plugged in. The host can select another one.

| Component | Part | Notes |
|-----------|------|-------|
| MCU | RP2350 (Raspberry Pi Pico 2) | Dual-core Cortex-M33, 520 kB SRAM |
| Muxes | 3× CH446X 24:5 matrix | 72 channels total |
| LEDs | 2× SK6812 addressable RGB | Single-GPIO series chain (D1 status, D2 result) |
| EEPROM | AT21CS01 | Microchip Single-Wire Interface (SWI) — **not** Dallas/Maxim 1-Wire |
| Host interface | USB CDC serial | Micro-USB connector on the Pico 2; 115200 baud, line-oriented text |

### Mux buses

Each CH446X connects any of its 24 channels to five shared buses (Y0–Y4).

| Bus | CH446X | Role | GPIO / ADC |
|-----|--------|------|------------|
| COM_A | Y0 | Kelvin sense, the measurement input | GP27 / ADC1 |
| COM_B | Y1 | GND return (reference pin) | — |
| COM_C | Y2 | 280 kΩ pullup, ~10 µA source | GP28 / ADC2, debug only |
| COM_D | Y3 | 27.4 kΩ pullup, ~100 µA source | GP26 / ADC0, debug only |
| COM_E | Y4 | 2.49 kΩ pullup, ~1 mA source | — (tester header J1 pin 7) |

### Known adapters

| Adapter | Hardware ID (`ahw` / EEPROM byte 2) | Self-test part |
|---------|-------------------------------------|----------------|
| Mezzanine70 r1 | `0x01` | Diode: `selfTest()` checks its asymmetry |
| Mezzanine70 r2 | `0x02` | 1 kΩ precision resistor: `selfTest()` checks the measured resistance |

Electrically the two revisions are otherwise the same, and they share one connector pinout.

### Pad maps

A pad map belongs to the DUT (the die and its COB board), not to the adapter revision. All of these are written for the Mezzanine70 pinout, so each one runs on both r1 and r2. The sticker on an adapter names the default pad map it was provisioned with.

| ID | Name | Die | Sticker | Notes |
|----|------|-----|---------|-------|
| 1 | 1x1 v1    | 1x1       | COB v1  | v1 COB boards: the trace of die pad 63 is unconnected, so that pad is not tested |
| 2 | 1x1 v2    | 1x1       | 1x1 v2+ | v2 and later COB boards, with that trace fixed |
| 3 | 1x0p5     | 1x0p5     | 1x0p5   | |
| 4 | G801-MOSB | G801-MOSB | MOSB    | Only for the MOSB die and board design |
| 5 | 0p5x1     | 0p5x1     | 0p5x1   | |
| 6 | G801-TQVA | G801-TQVA | TQVA    | Only for the TQVA die and board design |
| 7 | 0p5x0p5   | 0p5x0p5   | 0p5x0p5 | |

---

## Firmware Architecture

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

Adapter liveness and DUT polling are folded into `StateMachine::update()` — there is no separate AdapterMonitor class.

### State machine

```
NO_ADAPTER ◄──────── adapter removed (from any state; aborts a running test)
  │ adapter inserted
  ▼
adapter check ──── fails ─────────────────────────► FAULT
  │ ok        └─── end of life ───────────────────► EOL_ADAPTER
  ▼
ADAPTER_DETECTED ◄──────── DUT removed ─────────┐
  │ DUT inserted                                │
  ├──── backwards ──────► WRONG_ORIENTATION ────┘
  ▼
READY ──── button / RUN ───► TESTING ───► PASS / FAIL
  ▲                                           │
  └──────────── next DUT inserted ────────────┘
```

- **FAULT** means the adapter can't be used: blank EEPROM (not provisioned), setup or self-test failed, a connector pin shorted to GND, or an EEPROM write failed. `EVENT FAULT msg=` says which. The tester leaves FAULT when the adapter is removed or a `PROVISION` succeeds.
- **EOL_ADAPTER** is also entered when a DUT insertion uses up the adapter's lifespan.
- Result LEDs stay lit after the DUT is removed. They clear only when the next DUT is detected.

### LED states

| State | LED 0 (D1) — Status | LED 1 (D2) — Result |
|-------|--------------------|---------------------|
| No adapter / EOL adapter | dim red | dim red |
| Adapter detected | yellow slow blink | off |
| Ready | yellow solid | off |
| Testing | yellow solid | off |
| Wrong orientation | red slow blink | off |
| Pass | off | green solid |
| Fail | off | red solid |
| Fault | red fast blink | off |

---

## Building and Flashing

Built with [PlatformIO](https://platformio.org/) using the `earlephilhower/arduino-pico` core.

```bash
pio run                            # build
pio run -t upload                  # build and flash (via picotool)
pio device monitor --baud 115200   # open serial monitor
```

Hold the BOOTSEL button on the Pico 2 while connecting USB to enter the bootloader if picotool cannot find the device.

---

## Host Protocol

Line-oriented text over USB CDC, 115200 baud. All messages with arguments use `key=value` pairs. Commands are sent from host to tester; events and results are streamed back. The full reference — every reply, event, error code, and which commands each state accepts — is [docs/BONDTEST72_HOST_PROTOCOL.md](docs/BONDTEST72_HOST_PROTOCOL.md).

### Commands (host → tester)

| Command | Description |
|---------|-------------|
| `HELLO` | Request firmware name, build ID, board UID and protocol version |
| `RUN` | Trigger a test (same as pressing the button) |
| `GET_RESULTS` | Re-send the last result set |
| `GET_ADAPTER` | Query current adapter info |
| `LIST_PADMAPS` | List the built-in pad maps usable with the connected adapter |
| `SET_PADMAP id=<uint>` | Select the pad map for this adapter session |
| `SET_DEFAULT_PADMAP id=<uint>` | Store a pad map as the adapter's default, and select it |
| `SET_BUTTON enabled=<0\|1>` | Enable or disable the START button (not stored; re-enabled on reset or when the host closes the port). Presses while disabled send `EVENT BUTTON_IGNORED` |
| `PROVISION hw=<uint> padmap=<uint>[,<uint>...] lifespan=<uint> date=<YYYYMMDD> [ins=<uint>] [tests=<uint>] [eol=<0\|1>]` | Write adapter EEPROM (factory use). Counters default to 0 when omitted |

While a test runs, `HELLO`, `GET_ADAPTER`, `LIST_PADMAPS` and `SET_BUTTON` are answered; other commands get `ERROR msg=BUSY`. Removing the adapter mid-test aborts the test with `EVENT ADAPTER_REMOVED` and no `SUMMARY`.

---

## Adapter EEPROM

Each adapter carries an AT21CS01 EEPROM with a 36-byte, CRC-protected record: hardware ID, supported pad maps (the first is the default), designed lifespan, manufacture date, and the insertion and test counters. The firmware reads it when an adapter is inserted and writes the counters back after each test. When the insertion count passes the designed lifespan, the adapter is marked end-of-life and the EOL LED on the adapter blinks.

Byte layout, CRC and the versioning rules: [docs/ARCHITECTURE.md — AT21CS01 EEPROM Layout](docs/ARCHITECTURE.md#at21cs01-eeprom-layout).

---

## GUI

Desktop app for running tests and viewing results: die drawing, per-pad table, charts and a results history. See [gui/README.md](gui/README.md).

---

## Tools

Host-side Python scripts for interacting with the tester. See [tools/README.md](tools/README.md) for full usage.

---

## Repository Layout

```
src/
├── main.cpp              entry point — constructs and wires all layers
├── hal/                  hardware drivers (MUX, Kelvin measurement, ADC, LEDs, buttons, EEPROM)
├── adapter/              adapter abstraction, EEPROM layout/manager, Mezzanine70 drivers
├── test/                 test runner, pad maps, DUT detector
├── app/                  state machine, LED manager, host protocol
└── debug/                logging
docs/
├── ARCHITECTURE.md       detailed firmware design notes
├── BONDTEST72_HOST_PROTOCOL.md  full host protocol reference
├── ADAPTER_MEZ70.md      Mezzanine70 adapter pin map and behaviour
├── MUX_MAP.md            logical pad → MUX chip/channel mapping
├── DUT_PADMAP_TEMPLATE.md  pad map template for new adapters
├── DUT_PADMAP_1X1.md       pad map — 1x1 die (Mezzanine70)
├── DUT_PADMAP_1X0P5.md     pad map — 1x0p5 die
├── DUT_PADMAP_0P5X1.md     pad map — 0p5x1 die
├── DUT_PADMAP_MOSB.md      pad map — G801-MOSB die
├── DUT_PADMAP_TQVA.md      pad map — G801-TQVA die
├── DUT_PADMAP_0P5X0P5.md   pad map — 0p5x0p5 die
├── RESULTS_JSONL.md      results file format (GUI and factory tool)
├── GLOSSARY.md           shared vocabulary
└── RP2350 PINMAP.md      MCU GPIO assignments
gui/                      desktop GUI (PySide6)
tools/                    host-side Python scripts
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full firmware design reference.
