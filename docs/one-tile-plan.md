# Plan: moving to a one-tile design

Status: plan only, nothing changed yet. Branch `one-tile-plan`, written 2026-12-06. The TTGF26d deadline is 2026-12-07.

## The constraint that decides it

On GF180, a one-tile (1x1) design can't have analog pins:
- The precheck picks its template from `def/analog/tt_analog_<tiles>.def` (`tt-support-tools` `precheck/precheck.py`, line 494).
- For gf180mcuD, the analog templates exist only for 1x2, 2x2, 3x2 and 4x2 (`tech/gf180mcuD/def/analog/`). `info.yaml` repeats this: "Valid values for analog projects: 1x2, 2x2, 3x2, 4x2".

A 1x1 project is therefore a digital tile (346.64 × 160.72 µm, template `tt_block_1x1_pgvdd.def`). It has `ui`/`uo`/`uio` and no `ua[]` pins.

Area alone isn't the problem. The analog blocks take about 25,800 µm² and a 1x1 tile is 55,700 µm². But without FORCE and SENSE pads, most experiments can't be driven or read:

| Block | Needs the analog pads? | In a 1x1 digital tile |
|---|---|---|
| Pad loopback, Kelvin devices (kblock, kblock2) | Yes, both pads | Dropped |
| D-lite cells dl0–dl3, MOS-cap cell dl4 | Yes: FORCE in, SENSE out | Dropped |
| Dot product (cim4), retention (ret4), mismatch array (mma8) | Yes | Dropped |
| Comparator (sa) | Yes: FORCE/SENSE are its inputs | Dropped, unless given on-chip inputs (new design) |
| Std-cell RO and custom-transistor RO | No: read on `uo[0]`, `uo[1]`, `uo[3]` | Kept |

## Options

| Option | What gets made | Learning kept | Cost | Work and risk before 2026-12-07 |
|---|---|---|---|---|
| **A. Stay 1x2 analog (current main)** | Everything | All 7 additions + original experiments | Paid second tile + 2 analog pins (as agreed earlier) | None: verified and pushed (`2c3a752`) |
| **B. 1x1 digital, custom GDS: ROs only** | Std-cell RO vs custom-transistor RO, with dividers | Transistor speed, the gap between std-cell and custom layout, supply and temperature sensitivity | Free tile | About a day of layout and verification; moderate risk |
| **C. 1x1 digital, custom GDS: ROs + digital-readout analog** | B plus new "leakage timers": a capacitor precharged then discharged by switch leakage, with an inverter flipping when it crosses; time read on `uo` | B plus switch leakage vs temperature | Free tile | New circuits, sims and layout: doesn't fit the deadline |
| **D. Defer analog to a later shuttle** | Submit A or B now, or nothing; keep main as the 1x2 design for e.g. TTGF27a (spec: "Deferred to v2") | Depends on what's submitted now | — | No new work |

**Recommendation: A**, if the cost of the second tile and pins is acceptable. It's the only option that keeps the experiments the chip was built for, and it's ready now.

If it has to be free, choose **B**. Keep main as the 1x2 design, so the analog chip can go on a later shuttle (D).

## Steps for B (if chosen)

1. **Project settings:**
   - `info.yaml`: `tiles: "1x1"`, `analog_pins: 0`, delete the `ua[]` pin descriptions, rewrite the title and description around the two ROs.
   - Pinout: `uio[0]` RO_EN, `ui[7]` RO select, `uo[0]`/`uo[1]` std-cell RO ÷256/÷16384, `uo[3]` custom RO ÷256, `rst_n` resets the dividers.
2. **Circuit (`sim/cells/top.spice`):** keep `rosel`, `ro_div`, `ro_c` and `cdiv`, and the tie-lows. Remove the decoders and every analog block. Rerun `tb_top_ro` (cases 5 and 11) and `tb_roc` over corners.
3. **Digital macro:**
   - `spice2v.py`: only RO-related cells.
   - `flow.tcl`: about 3–4 rows instead of 8, since the macro shrinks to about 40 cells. Bottom pins only `rcen` and `rco`.
4. **Top level (`layout/top/top.py`):**
   - Read `tt_block_1x1_pgvdd.def` instead of `tt_analog_1x2.def` (346.64 × 160.72 µm; signal pins on the top edge, Metal4, as now).
   - Power: verify where TT requires the VDPWR/VGND stripes for a custom-GDS digital tile. This template carries no power pins, unlike the analog one. Check before laying out.
   - Floorplan: macro at the top, `roc` below it, one channel with two nets. Remove rows 1–3, channels 2–3, the Metal4 columns and all FORCE/SENSE code.
5. **CI (`.github/workflows/gds.yaml`):** the `custom_gds` and `precheck` actions stay. The precheck then uses the digital 1x1 template because `analog_pins` is 0. Check that TT accepts a hand-made layout for a digital tile; the action allows an optional Verilog netlist (`verilog_path`).
6. **Verify:** Magic DRC, LVS, local TT precheck, post-layout RO (`pex_roc.py`), push, CI green.
7. **Docs:** rewrite `docs/info.md` for the RO experiment only. Update `spec.md` and `dev-process.md` locally.

## Open questions before starting B

- Is the analog version (A) off the table because of cost, or is this a fallback?
- Does TT accept a custom GDS for a digital (no analog pins) tile on TTGF26d? This needs confirming with the organisers.
- Where must the VDPWR/VGND power stripes go for a 1x1 custom-GDS digital tile?
- What time on 2026-12-07 does submission close? B needs most of a day.
