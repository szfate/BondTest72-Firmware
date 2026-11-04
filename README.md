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

The adapter board is specific to a die form factor (e.g. 1×0.5, 1×1) and connector type. Different adapters can also support testing customer boards directly, provided a compatible connector is used. The adapter's EEPROM stores metadata (hardware ID, pad map ID, insertion count, manufacturing date) so the firmware automatically selects the correct test sequence when an adapter is plugged in.

| Component | Part | Notes |
|-----------|------|-------|
| MCU | RP2350 (Raspberry Pi Pico 2) | Dual-core Cortex-M33, 520 kB SRAM |
| Muxes | 3× CH446X 24:5 matrix | 72 channels total |
| LEDs | 2× SK6812 addressable RGB | Single-GPIO series chain (D1 status, D2 result) |
| EEPROM | AT21CS01 | Microchip Single-Wire Interface (SWI) — **not** Dallas/Maxim 1-Wire |
| Host interface | USB CDC serial | 115200 baud, line-oriented text |

### ADC buses

| Bus | GPIO | ADC | Role |
|-----|------|-----|------|
| COM_D | GP26 | ADC0 | Not sampled by the test path — available for debug tooling |
| COM_A | GP27 | ADC1 | Kelvin sense — the production measurement input |
| COM_C | GP28 | ADC2 | Not sampled by the test path — available for debug tooling |

### Known adapters

| Adapter | Sticker | Pad map ID | Die | Notes |
|---------|---------|-----------|-----|-------|
| Mezzanine70 r1 | COB v1  | 1 | 1x1   | Early die samples with an unconnected trace |
| Mezzanine70 r2 | 1x1 v2+ | 2 | 1x1   | Fixed COB boards |
| Mezzanine70 r2 | 1x0p5       | 3 | 1x0p5 | First 1x0p5 die adapter |
| Mezzanine70 r2 | MOSB | 4 | 1x1 ring | Unique pinout; single GND; no bypass caps, both directions measured; VDD pads untested (no DC path to GND or IO); presence via VDD↔GND diode |
| Mezzanine70 r2 | 0p5x1       | 5 | 0p5x1 | 0.5×1 die orientation; mirror counterpart of 1x0p5 |

Hardware IDs (`ahw` / EEPROM byte 2): `0x01` = Mezzanine70 r1, `0x02` = Mezzanine70 r2. The r2 board is identical except the onboard self-test diode is replaced with a 1 kΩ precision resistor, so `selfTest()` checks measured resistance instead of diode asymmetry.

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
BOOT ──────────────────────────────────────────────► FAULT
  │ self-test ok                                       ▲
  ▼                                                    │ mux/ADC error,
NO_ADAPTER ◄──────────────────────────┐               │ unknown adapter,
  │ adapter detected                  │               │ blank EEPROM
  ▼                                   │ adapter       │
ADAPTER_DETECTED ──EOL reached──► EOL_ADAPTER          │
  │ DUT detected                      │ removed       │
  ▼                                   │               │
READY ──── button / RUN cmd ──► TESTING ──────────────┘
  ▲  \                              │
  │   \─ DUT inserted backwards ─► WRONG_ORIENTATION
  │ new DUT detected                │
  │ (clears result LEDs)            ▼
  └──────────────────────────  PASS / FAIL
```

Result LEDs stay lit after the DUT is removed. They clear only when the next DUT is detected.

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

Line-oriented text over USB CDC, 115200 baud. All messages with arguments use `key=value` pairs. Commands are sent from host to tester; events and results are streamed back.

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
| `PROVISION hw=<uint> padmap=<uint>[,<uint>...] lifespan=<uint> date=<YYYYMMDD> [ins=<uint>] [tests=<uint>] [eol=<0\|1>]` | Write adapter EEPROM (factory use). Counters default to 0 when omitted |

### Responses (tester → host)

```
HELLO name=<string> build=<string> uid=<hex16> proto=<uint>

ADAPTER aid=<hex16> ahw=<uint> pm=<uint>[,<uint>...] active=<uint> lifespan=<uint> mfg_date=<YYYYMMDD> ins=<uint> tests=<uint> eol=<0|1> dut=<0|1> state=<string>

SLOT slot=<uint> present=<0|1> tested=<0|1>          # sent before that slot's PAD lines

PAD slot=<uint> apin=<uint> dp=<uint> type=<IO|VDDIO|VDD_CORE|PWR_AUX|GND> method=STD_REV result=<GOOD|OPEN> rr=<f,f,f> vr=<f,f,f>
PAD slot=<uint> apin=<uint> dp=<uint> type=<IO|VDDIO|VDD_CORE|PWR_AUX|GND> method=CAP_REV result=<GOOD|OPEN> vrs=<f,f,f,f,f>

# method= encodes which direction group(s) the line carries:
#   STD / CAP       both directions (rf= + rr= / vfs= + vrs=)
#   STD_FW / CAP_FW forward only (rf= / vfs=)
#   STD_REV / CAP_REV reverse only (rr= / vrs=)
# Directions are set per pad map; most are reverse-only (STD_REV / CAP_REV).
# Unmeasured groups are never sent as zeros.

SUMMARY outcome=<PASS|FAIL> good=<uint> tested=<uint> [fail_reason=DUT_REMOVED]

EVENT ADAPTER_DETECTED aid=<hex16> ahw=<uint> pm=<uint>[,<uint>...] active=<uint>
EVENT ADAPTER_REMOVED
EVENT DUT_INSERTED
EVENT DUT_REMOVED
EVENT TEST_START aid=<hex16> ahw=<uint> ins=<uint> tests=<uint> pm=<uint>[,<uint>...] active=<uint> current_list_ua=<f,f,f> [max_bond_r_ohms=<float>] [cap_time_list_us=<uint,...>]
EVENT EOL_WARNING ins=<uint>
EVENT WRONG_ORIENTATION
EVENT FAULT msg=<string>

OK PROVISION

ERROR code=<uint> msg=<string>
```

### Error codes

`ERROR` lines carry a numeric `code=` and a `msg=` name. The full list is in [docs/BONDTEST72_HOST_PROTOCOL.md — Error Responses](docs/BONDTEST72_HOST_PROTOCOL.md#error-responses).

---

## Adapter EEPROM

Each adapter carries an AT21CS01 EEPROM with a 36-byte, CRC-protected record: hardware ID, supported pad maps (the first is the default), designed lifespan, manufacture date, and the insertion and test counters. The firmware reads it when an adapter is inserted and writes the counters back after each test. When the insertion count passes the designed lifespan, the adapter is marked end-of-life and its ID LED lights.

Byte layout, CRC and the versioning rules: [docs/ARCHITECTURE.md — AT21CS01 EEPROM Layout](docs/ARCHITECTURE.md#at21cs01-eeprom-layout).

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
├── DUT_PADMAP_MOSB.md      pad map — MOSB die (no bypass caps)
├── GLOSSARY.md           shared vocabulary
└── RP2350 PINMAP.md      MCU GPIO assignments
tools/                    host-side Python scripts
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full firmware design reference.
