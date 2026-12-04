# DUT Pad Map — 0p5x0p5

Adapter: 0p5x0p5 (COB die on Mezzanine70 connector)
Source: user-provided die-pad → PCB-pad → connector-pin table, 2026-12-04
(corrected the same day: the first version's die labels were rotated 180°,
which put clk at die pad 28). Every die pad is bonded (no NC pads). The
source's "Connector pin" column is the DUT connector pin (clk → 8, rst_n → 7,
as on 1x0p5). PCB pad = die pad + 1 throughout.

Die pad 0 (clk) is at the top-right corner; numbers increase counter-clockwise:
top 0–10, left 11–27, bottom 28–38, right 39–55. These edges (the Edge column
below) are in the die's own orientation.

**Board orientation:** from run 2 COBs on, the die sits on the board rotated
180°, so as seen on the board die pad 0 / PCB pad 1 is at the **bottom-left**,
and pads 28–38 run along the top. Electrically nothing changes (same pad map).
The GUI draws the die as seen on run 2+ boards. Run 1 COBs show the die in its
own orientation, so their drawing is upside down relative to the board.

Generic 0.5×0.5 die, 1936 × 2531 µm (portrait).

**Mapping layers:**

| Layer | Formula | Owner |
|-------|---------|-------|
| Die Pad → DUT Pin | physical bond wires on the DUT PCB (die pad n → PCB pad n + 1) | this die |
| DUT Pin → Adapter Pin | `adapter_pin = 71 − dut_pin` | DUT PCB (connector orientation) |
| Adapter Pin → Tester Ch | `tester_ch = adapter_pin − 1` | adapter — see `ADAPTER_MEZ70.md` |

> ⚠️ **WARNING — DUT PIN ≠ ADAPTER PIN.** The source numbers are DUT
> connector pins, NOT adapter pins. Adapter Pin = 71 − dut_pin throughout.

> **DUT Pin is reference only.** It traces the physical bond wire path and is
> not used in firmware. Only Adapter Pin values appear in `pad_map_registry.cpp`.
> See `GLOSSARY.md` for definitions.

---

## Identity

| Field | Value |
|-------|-------|
| `id` (pad map registry) | 7 |
| `name` (short human-readable string) | `0p5x0p5` |

---

## Die Pad to Adapter Pin Cross-Reference

| Die Pad | Edge | Signal | PCB Pad | DUT Pin | Adapter Pin | Role |
|---------|------|--------|---------|---------|-------------|------|
| 0  | T | clk | 1 | 8 | 63 | IO |
| 1  | T | rst_n | 2 | 7 | 64 | IO |
| 2  | T | DVSS | 3 | GND | — | GND (plane) |
| 3  | T | DVDD (VDD_IO_3) | 4 | 9 & 11 | 62 & 60 | VDDIO — bypass cap; two DUT pins on one net (test apin 62, note apin 60) |
| 4  | T | bidir[0] | 5 | 6 | 65 | IO |
| 5  | T | bidir[1] | 6 | 5 | 66 | IO |
| 6  | T | bidir[2] | 7 | 4 | 67 | IO |
| 7  | T | bidir[3] | 8 | 3 | 68 | IO |
| 8  | T | bidir[4] | 9 | 2 | 69 | IO |
| 9  | T | bidir[5] | 10 | 1 | 70 | IO |
| 10 | T | bidir[6] | 11 | 70 | 1 | IO |
| 11 | L | bidir[7] | 12 | 69 | 2 | IO |
| 12 | L | bidir[8] | 13 | 68 | 3 | IO |
| 13 | L | bidir[9] | 14 | 67 | 4 | IO |
| 14 | L | bidir[10] | 15 | 66 | 5 | IO |
| 15 | L | bidir[11] | 16 | 65 | 6 | IO |
| 16 | L | bidir[12] | 17 | 64 | 7 | IO |
| 17 | L | bidir[13] | 18 | 63 | 8 | IO |
| 18 | L | bidir[14] | 19 | 60 | 11 | IO |
| 19 | L | DVSS | 20 | GND | — | GND (plane) |
| 20 | L | DVDD (VDD_IO_1) | 21 | 54 | 17 | VDDIO — bypass cap |
| 21 | L | bidir[15] | 22 | 59 | 12 | IO |
| 22 | L | bidir[16] | 23 | 58 | 13 | IO |
| 23 | L | bidir[17] | 24 | 57 | 14 | IO |
| 24 | L | bidir[18] | 25 | 56 | 15 | IO |
| 25 | L | bidir[19] | 26 | 55 | 16 | IO |
| 26 | L | bidir[20] | 27 | 52 | 19 | IO |
| 27 | L | bidir[21] | 28 | 51 | 20 | IO |
| 28 | B | bidir[22] | 29 | 50 | 21 | IO |
| 29 | B | bidir[23] | 30 | 49 | 22 | IO |
| 30 | B | bidir[24] | 31 | 48 | 23 | IO |
| 31 | B | bidir[25] | 32 | 47 | 24 | IO |
| 32 | B | bidir[26] | 33 | 43 | 28 | IO |
| 33 | B | analog[0] | 34 | 42 | 29 | IO |
| 34 | B | analog[1] | 35 | 41 | 30 | IO |
| 35 | B | DVDD (VDD_IO_2) | 36 | 44 & 46 | 27 & 25 | VDDIO — bypass cap; two DUT pins on one net (test apin 25, note apin 27) |
| 36 | B | DVSS | 37 | GND | — | GND (plane) |
| 37 | B | analog[2] | 38 | 40 | 31 | IO |
| 38 | B | analog[3] | 39 | 31 | 40 | IO |
| 39 | R | input[0] | 40 | 30 | 41 | IO |
| 40 | R | input[1] | 41 | 29 | 42 | IO |
| 41 | R | DVDD (VDD_CORE_1) | 42 | 24 | 47 | VDD_CORE — bypass cap |
| 42 | R | DVSS | 43 | GND | — | GND (plane) |
| 43 | R | input[2] | 44 | 28 | 43 | IO |
| 44 | R | input[3] | 45 | 27 | 44 | IO |
| 45 | R | bidir[27] | 46 | 26 | 45 | IO |
| 46 | R | bidir[28] | 47 | 23 | 48 | IO |
| 47 | R | bidir[29] | 48 | 22 | 49 | IO |
| 48 | R | bidir[30] | 49 | 21 | 50 | IO |
| 49 | R | bidir[31] | 50 | 20 | 51 | IO |
| 50 | R | bidir[32] | 51 | 17 | 54 | IO |
| 51 | R | bidir[33] | 52 | 16 | 55 | IO |
| 52 | R | bidir[34] | 53 | 15 | 56 | IO |
| 53 | R | bidir[35] | 54 | 14 | 57 | IO |
| 54 | R | bidir[36] | 55 | 13 | 58 | IO |
| 55 | R | bidir[37] | 56 | 12 | 59 | IO |

**Self-consistency check:** adapter pins 1–70 each appear at most once:
48 IO + 6 VDD (4 pads, two of them on two pins) + 6 GND connector pins
(10, 18, 26, 46, 53, 61) = 60. The remaining 10 adapter pins are not connected
on this DUT: 9, 32–39, 52 (DUT pins 62, 39–32, 19).

---

## GND Pads

The four DVSS die pads (2, 19, 36, 42) bond to the DUT GND plane; the source
gives no connector pin for them. The plane is assumed to reach the connector
on the same six pins as the other Mezzanine70 maps (1x1, 1x0p5, 0p5x1). The
source doesn't say so, but the table leaves all six free (verify at bring-up):

| DUT Pin | Adapter Pin |
|---------|-------------|
| 61 | 10 |
| 53 | 18 |
| 45 | 26 |
| 25 | 46 |
| 18 | 53 |
| 10 | 61 |

```
gndPin = 53  // adapter pin 53 (DUT pin 18) — any GND pin would do
```

---

## IO Adapter Pins in Ring Order

Counter-clockwise from die pad 0 (top-right corner), IO connections only.
Values are **adapter pins**. GND/VDD die pads are skipped.

```
ioAdapterPinsInRingOrder = [
   63, 64,                              // die pads  0– 1
   65, 66, 67, 68, 69, 70,  1,          // die pads  4–10
    2,  3,  4,  5,  6,  7,  8, 11,      // die pads 11–18
   12, 13, 14, 15, 16, 19, 20,          // die pads 21–27
   21, 22, 23, 24, 28, 29, 30,          // die pads 28–34
   31, 40,                              // die pads 37–38
   41, 42,                              // die pads 39–40
   43, 44, 45, 48, 49, 50, 51,          // die pads 43–49
   54, 55, 56, 57, 58, 59               // die pads 50–55
]
```

---

## Presence Detection

| Signal | DUT Pin | Adapter Pin |
|--------|---------|-------------|
| GND | 45 | 26 |
| GND | 25 | 46 |

The GND DUT-pin set {10, 18, 25, 45, 53, 61} is partly mirror-closed under the
flip `71 − dut`: 10↔61 and 18↔53 are both GND, so a reversed DUT would still
read PRESENT on those pairs. Apins 26/46 avoid that: reversed, apin 26 sees
DUT pin 26 (bidir[27], an IO pad) and apin 46 sees DUT pin 46 (VDD_IO_2). The
only path between them is an ESD diode (~0.6 V), above the 0.3 V threshold, so
the orientation check should fire. **TODO(bench): confirm a reversed DUT reads
open on this pair.**

```
presenceThresholdV = 0.3  // default — calibrate if needed
```

---

## Test Thresholds

Leave blank until hardware calibration. Defaults from ARCHITECTURE.md are
shown; override here if this die's process differs.

| Signal | Threshold | Default | This die |
|--------|-----------|---------|----------|
| COM_D good bond min | V | 0.50 V | |
| COM_D good bond max | V | 0.70 V | |
| COM_D open bond min | V | 2.50 V | |
| COM_D short max | V | 0.10 V | |
| COM_A / COM_C short max | V | 0.30 V | |

---

## Notes

- 48 IO pads (38 bidir, 4 analog, 4 input, clk, rst_n) + 3 VDDIO + 1 VDD_CORE
  = **52 test cases**. Analog pads are tested as IO, as on 1x0p5.
- VDD pads are assumed to carry bypass caps (CAP_SENSE), like the rest of the
  Mezzanine70 family — not stated in the source.
- **Shared-net VDD pads**: die pad 3 is on DUT pins 9 & 11 (apins 62 & 60) and
  die pad 35 on 44 & 46 (apins 27 & 25). One measurement per pad; a broken
  connection on the untested sibling pin can't be seen through the shared
  bypass cap (see the kelvin.h note on shared-PCB-net power pins).
- The four DVSS pads have no adapter pin of their own and are not measured;
  they are exercised only as the GND return.
