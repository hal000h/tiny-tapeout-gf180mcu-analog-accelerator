## How it works

A small analog characterisation chip for the GF180MCU Tiny Tapeout platform. Its main experiment is switched-capacitor charge sharing (the basis of charge-domain compute-in-memory), measured through the Tiny Tapeout analog pads. A few supporting structures help interpret those results.

Two analog pins are used: **FORCE** (`ua[0]`, driven by the instrument) and **SENSE** (`ua[1]`, measured). An on-chip decoder connects one experiment at a time between them, selected by `MODE` (`ui[2:0]`):

| MODE | Experiment | What it connects |
|---|---|---|
| 0 | Idle | All analog switches open (leakage baseline for the pads; the comparator's input gates stay on them) |
| 1 | Pad loopback | FORCE to SENSE through one large transmission gate |
| 2 | Test transistors | `SEL` (`ui[4:3]`) picks a diode-connected device, Kelvin-connected: FORCE carries the current, SENSE measures the voltage |
| 3 | Charge sharing | With `uio[1]` = 0, `SEL` picks one of four sample/share cells; `SAMPLE` and `SHARE` (`ui[5]`, `ui[6]`) drive its switches. With `uio[1]` = 1 and `SEL` = 0: the MOS-capacitor cell |
| 4 | Dot product | Four capacitor units charged from FORCE where X[i] AND W[i], then shared; read via a follower on SENSE |
| 5 | Test devices, second set | Slot = {`uio[1]`, `SEL`} picks one of six devices, Kelvin-connected like MODE 2 |
| 6 (`uio[1]` = 0) | Retention cells | `SEL` picks one of four hold cells; SAMPLE drives its switch, and its own follower drives SENSE |
| 6 (`uio[1]` = 1) | Capacitor mismatch | Unit = {`uio[2]`, `SEL`} picks one of eight capacitor units to share with a reference unit; read via a follower on SENSE |
| 7 | Comparator | A StrongARM latched comparator with FORCE as its + input and SENSE as its − input. SAMPLE clocks it; each decision is held on `uo[2]` |

**Charge-sharing cells (MODE 3).** Each cell has a sample switch (FORCE to C1), a share switch (C1 to C2), and a PMOS source follower that buffers C2 onto SENSE. The follower's body is tied to its source, and it needs an external pull-up on SENSE. C1 and C2 are metal-oxide-metal (MOM) finger capacitors on Metal1–Metal4, built from identical ~238 fF unit cells, so each ratio is set by unit count:

| SEL | C1 : C2 | Extracted C1 / C2 | Expected V(C2) / V(C1) after sharing |
|---|---|---|---|
| 0 | 1 : 1 | 240 / 242 fF | 0.498 |
| 1 | 2 : 1 | 478 / 243 fF | 0.663 |
| 2 | 1 : 2 | 240 / 480 fF | 0.333 |
| 3 | 1 : 4 | 240 / 956 fF | 0.201 |

There is no reset transistor. C1 and C2 are reset by driving FORCE to 0 V with SAMPLE and SHARE both on.

**MOS-capacitor cell (MODE 3, `uio[1]` = 1, `SEL` = 0).** The same circuit as `SEL` 0 (1 : 1), but each capacitor is the gate of an 8 × 8 µm NMOS transistor (source, drain and body grounded) instead of a MOM unit. Its capacitance (about 250 fF above threshold) collapses below about 0.6 V. So the share ratio depends strongly on V_in, where the MOM cell gives a flat 0.5.

**Dot product (MODE 4).** Four identical MOM units (about 238 fF each). The inputs are X[3:0] (`ui[7]`, `uio[1..3]`) and W[3:0] (`uio[4..7]`). The decoder closes unit i's sample switch only when SAMPLE is on and X[i] AND W[i] (or SHARE is also on, for reset). SHARE then joins the four units, and a PMOS follower reads them. The result is V ≈ V_FORCE × S / 4, where S = Σ X[i]·W[i].

**Retention cells (MODE 6, `uio[1]` = 0).** Four hold cells, each a ~238 fF MOM unit with its own follower. They are charged from FORCE through different switches, so their hold droop compares the switches' leakage:

| SEL | Switch |
|---|---|
| 0 | Minimum-length transmission gate (1/2 µm, L = 0.28 µm) |
| 1 | Long-channel transmission gate (L = 1 µm) |
| 2 | Two minimum-length transmission gates in series |
| 3 | NMOS-only switch; can't pass the top ~0.7 V |

**Capacitor mismatch (MODE 6, `uio[1]` = 1).** Eight identical MOM units (about 238 fF each), each joined through its own share switch to a common node y. y carries a reference unit, the sample switch from FORCE, and a PMOS follower to SENSE. Unit k is charged, y alone is reset to 0 V, then the two are shared: V(y) = V_in × C_k / (C_k + C_y). The spread of V(y) over the eight units is the unit-to-unit capacitor mismatch. Unit = {`uio[2]`, `SEL[1]`, `SEL[0]`}. SAMPLE drives the sample switch, and SHARE drives the selected unit's share switch, or every unit's while ALL (`uio[3]`) is high. A dummy unit at each end of the row gives every unit the same surroundings.

**Test transistors (MODE 2).** All are 3.3 V devices, diode-connected:

| SEL | Device | W / L |
|---|---|---|
| 0 | NMOS | 1 / 0.28 µm |
| 1 | NMOS | 10 / 1 µm |
| 2 | PMOS | 1 / 0.28 µm |
| 3 | PMOS | 10 / 1 µm |

**Second set of test devices (MODE 5).** Selected by slot = {`uio[1]`, `SEL[1]`, `SEL[0]`}, with the same Kelvin force/sense switches as MODE 2:

| Slot | Device | Use |
|---|---|---|
| 0, 1 | Matched NMOS pair, 2/1 µm | Mismatch |
| 2, 3 | Matched PMOS pair, 2/1 µm | Mismatch |
| 4 | Vertical PNP (10 × 10 µm emitter); emitter = node, base and collector to ground | V_EB is an on-die thermometer |
| 5 | P+ poly resistor, 1 × 20 µm, node to ground | Sheet resistance |

**Comparator (MODE 7).** A StrongARM latched comparator: NMOS input pair (4/0.5 µm) with its gates directly on FORCE (+) and SENSE (−), a cross-coupled latch, and reset transistors. SAMPLE clocks it, but only in MODE 7, so it never clocks or kicks back onto the pads in other modes. A latch in the digital block holds each decision on `uo[2]`: 1 means FORCE > SENSE. The inputs work from about 1 V to VDD. The layout is mirror-symmetric, and the two cross-coupled outputs swap tracks at the centre, so both sides see the same wiring.

**Ring oscillators.** Two oscillators, each with 31 inversions (a NAND2 enable stage and 30 inverters), and RO_EN (`uio[0]`) enables one of them. With `ui[7]` = 0, the standard-cell oscillator runs; a ripple divider outputs it divided by 256 on `uo[0]` and by 16384 on `uo[1]`. With `ui[7]` = 1, an oscillator drawn from custom 3.3 V transistors (NMOS 1/0.28 µm, PMOS 2/0.28 µm) runs instead, divided by 256 on `uo[3]`. Comparing the two separates the transistors from the standard cells' layout. Only one runs at a time, so they can't pull each other through the supply. `rst_n` resets the dividers.

All numbers here are from simulation and post-layout extraction, not silicon.

## How to test

All `uio` pins are inputs. Set `MODE` before connecting instruments to the analog pins, and keep `MODE` at 0 between measurements.

**Pad baseline (MODE 0).** Apply a voltage to FORCE and to SENSE and measure the currents. This is the leakage of the pad path with every switch open, to subtract from the other measurements.

**Pad loopback (MODE 1).** Apply a small voltage difference between FORCE and SENSE and measure the current. This gives the pin-to-pin resistance of both pad paths plus about 0.1–0.35 kΩ of on-chip switch. Simulation with the Tiny Tapeout SKY130 pad figures (under 500 Ω) gives 1.2–1.4 kΩ. A step on FORCE shows the bandwidth.

**Test transistors (MODE 2).**
1. Drive FORCE from a waveform generator through a series resistor: 10 kΩ for currents up to ~150 µA, 1 MΩ for subthreshold.
2. Measure the FORCE pin and the SENSE pin. Device current is (V_generator − V_FORCE) / R_series. The device voltage is V_SENSE.
3. Use 10× probes (10 MΩ) on both pins, and subtract the probe currents (V / 10 MΩ) from the device current. With 1 MΩ inputs, the probe current swamps the subthreshold region, and the PMOS devices can't reach low currents.

**Charge sharing (MODE 3).** Keep `uio[1]` = 0 for the four MOM cells. Connect a pull-up of about 330 kΩ from SENSE to 3.3 V. The follower output sits about 0.7–1.1 V above V(C2). Then, for the selected `SEL`:
1. **Reset:** FORCE = 0 V, SAMPLE = 1, SHARE = 1.
2. Set SHARE = 0.
3. **Sample:** FORCE = V_in, then SAMPLE = 0.
4. **Share:** SHARE = 1, then SHARE = 0.
5. Read SENSE.

To calibrate the follower, set SAMPLE = 1 and SHARE = 1 together and sweep FORCE. C2 then follows FORCE directly, giving the follower's transfer curve.

To measure leakage, leave SHARE off after sharing and watch SENSE drift. During this hold, park FORCE near the held voltage: the open sample switch otherwise leaks FORCE into C1 and on into C2.

For `SEL` = 1 (C2 ends up at about 0.66 × V_in), keep FORCE at or below about 2.4 V so the follower stays in its linear range.

Simulated, post-layout, across process corners and −40 to 85 °C:
- Share gain within about 0.007 of C1 / (C1 + C2)
- Offset −1 to −4 mV
- Non-linearity under 1.7 mV
- C2 droop under 2.6 mV per ms

**Dot product (MODE 4).** Use the same 330 kΩ pull-up as MODE 3, and keep FORCE at or below about 1.6 V.
1. **Reset:** FORCE = 0 V, SAMPLE = 1, SHARE = 1. This resets all units, whatever X and W are.
2. Set SHARE = 0.
3. Set X and W.
4. **Sample:** FORCE = V_in, then SAMPLE = 0. Units with X[i]·W[i] = 1 charge to V_in; the rest stay at 0 V.
5. **Share:** SHARE = 1. **Read SENSE while SHARE is still on.** Releasing SHARE first adds switch charge injection (about 28 mV of non-linearity in simulation).

Post-layout simulation, FORCE = 1 V, across corners and −40 to 85 °C:
- step 242.2–243.6 mV per unit of S;
- non-linearity under 0.6 mV;
- constant offset of +15 to +20 mV (from coupling onto the shared node; S = 0 measures it).

**Second set of test devices (MODE 5).** Use the same method as MODE 2 (series resistor, 10× probes, subtract the probe currents). Simulated:
- **Matched pairs:** compare V_GS at equal current; on silicon the difference is the mismatch.
- **PNP:** V_EB at 10 µA is 0.809, 0.689 and 0.582 V at −40, 27 and 85 °C, about −1.9 mV/°C.
- **Resistor:** about 7.5 kΩ typical; the resistor corners give about 6.0 kΩ (ff). Divide by the 20 squares for sheet resistance; the contacts add a little.

**Capacitor mismatch (MODE 6, `uio[1]` = 1).** Use the 330 kΩ pull-up on SENSE. For each unit k (keep V_in at or below about 2.4 V):
1. **Reset everything:** FORCE = 0 V, ALL = 1, SAMPLE = 1, SHARE = 1. Then SHARE = 0, SAMPLE = 0, ALL = 0.
2. **Charge unit k:** select k, FORCE = V_in, SAMPLE = 1, SHARE = 1. Then SHARE = 0 and SAMPLE = 0.
3. **Reset y:** FORCE = 0 V, SAMPLE = 1, then SAMPLE = 0.
4. **Share:** SHARE = 1. Read SENSE.

To calibrate the follower, set SAMPLE = 1 (y then follows FORCE) and sweep FORCE. With r = V(y) / V_in ≈ 0.455, a unit whose capacitance is off by ΔC/C moves V(y) by about V_in × r × (1 − r) × ΔC/C. That is 0.6 mV per 0.1 % at V_in = 2.4 V, so average many readings per unit.

Post-layout simulation across corners and −40 to 85 °C:
- r = 0.4529–0.4571;
- the layout itself puts every unit within 15 ppm of the mean (no systematic edge effect), so measured differences are mismatch.

**MOS-capacitor cell (MODE 3, `uio[1]` = 1, `SEL` = 0).** Use the MODE 3 procedure and sweep V_in. Post-layout simulation, V(C2) / V_in across corners and −40 to 85 °C:

| V_in (V) | 0.2 | 0.6 | 1.0 | 1.5 | 2.4 | 3.0 |
|---|---|---|---|---|---|---|
| V(C2) / V_in | 0.53–0.56 | 0.49–0.65 | 0.64–0.69 | 0.61–0.66 | 0.57–0.61 | 0.55–0.58 |

Above threshold the result follows V(C2) ≈ (V_in + V_t) / 2: only charge above threshold is shared. Keep the follower range in mind: SENSE readings above about 2.4 V on C2 are compressed.

**Comparator (MODE 7).** Drive both pins from voltage sources; SENSE is an input here, not a measurement, so use no pull-up. Hold SENSE at a reference V_ref. Toggle SAMPLE (each rising edge makes one decision; up to tens of MHz) and read `uo[2]`. Sweep FORCE slowly around V_ref:
- **Offset:** the FORCE − V_ref at which `uo[2]` is 1 half the time.
- **Noise:** the width of the region where `uo[2]` is sometimes 1 and sometimes 0.

Repeat at several V_ref (common modes) and temperatures.

Simulated post-layout across corners and −40 to 85 °C. The layout's own systematic offset is under 0.25 mV at 1 V common mode, 0.25–0.5 mV at 1.65 V and 0.5–1 mV at 2.5 V. Expect a random offset of a few mV from device mismatch, which simulation doesn't include. Every ±5 mV decision is correct. Clock-to-output delay is 0.4–6.6 ns (slowest at 1 V common mode). Kickback onto a 550 Ω / 5 pF pad is 0.8–3 mV.

**Retention cells (MODE 6).** Set `uio[1]` = 0, choose `SEL`, and use the 330 kΩ pull-up on SENSE.
1. **Sample:** FORCE = V_in (keep it below about 2.4 V), SAMPLE = 1, then SAMPLE = 0.
2. **Park:** move FORCE to a chosen voltage V_park and watch SENSE drift over milliseconds to seconds.

An open transmission gate leaks strongly only when one of its transistors sits at V_gs = 0: the NMOS when FORCE is near 0 V, the PMOS when FORCE is near 3.3 V. With FORCE between, only junction leakage remains.

Post-layout simulation, V_in = 1 V. Drift in mV/ms for SEL 0/1/2/3:

| V_park | Typical, 27 °C | Worst corner (85 °C) |
|---|---|---|
| 0 V | −0.34 / −0.05 / −0.05 / −0.36 | −188 / −37 / −61 / −190 |
| 1 V | about +0.015 | under 0.03 |
| 3.3 V | +0.06 / +0.02 / +0.03 / +0.005 | +75 / +11 / +12 / +9 |

Temperature has a strong effect, so heating the board shows it directly.

**Ring oscillators.** Release `rst_n` and set `uio[0]` = 1.
- **Standard-cell oscillator (`ui[7]` = 0):** measure `uo[0]` (÷256) or `uo[1]` (÷16384). The oscillator frequency is 256 × f(`uo[0]`). Simulated before layout: 141–337 MHz at 3.3 V across corners and temperatures, so `uo[0]` is about 0.55–1.3 MHz. The standard-cell netlists have no wiring or junction capacitance, so expect lower on silicon.
- **Custom oscillator (`ui[7]` = 1):** measure `uo[3]` (÷256). Post-layout simulation: 198–363 MHz at 3.3 V (typical 267 MHz, about +24 % per volt of VDPWR), so `uo[3]` is about 0.77–1.4 MHz.

Sweep VDPWR or temperature to see each oscillator's sensitivity.

## External hardware

- Waveform generator and two-channel oscilloscope, or an Analog Discovery-class USB instrument.
- 10× probes (10 MΩ) for the analog pins.
- Series resistors for driving FORCE: 10 kΩ and 1 MΩ.
- Pull-up resistor of about 330 kΩ from SENSE (`ua[1]`) to 3.3 V, for the charge-sharing readout.
