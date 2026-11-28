## How it works

A small analog characterisation chip for the GF180MCU Tiny Tapeout platform. Its main experiment is switched-capacitor charge sharing (the basis of charge-domain compute-in-memory), measured through the Tiny Tapeout analog pads. A few supporting structures help interpret those results.

Two analog pins are used: **FORCE** (`ua[0]`, driven by the instrument) and **SENSE** (`ua[1]`, measured). An on-chip decoder connects one experiment at a time between them, selected by `MODE` (`ui[2:0]`):

| MODE | Experiment | What it connects |
|---|---|---|
| 0 | Idle | All analog switches open (leakage baseline for the pads) |
| 1 | Pad loopback | FORCE to SENSE through one large transmission gate |
| 2 | Test transistors | `SEL` (`ui[4:3]`) picks a diode-connected device, Kelvin-connected: FORCE carries the current, SENSE measures the voltage |
| 3 | Charge sharing | `SEL` picks one of four sample/share cells; `SAMPLE` and `SHARE` (`ui[5]`, `ui[6]`) drive its switches |
| 4–7 | Idle | As MODE 0 |

**Charge-sharing cells (MODE 3).** Each cell has a sample switch (FORCE to C1), a share switch (C1 to C2), and a PMOS source follower that buffers C2 onto SENSE. The follower's body is tied to its source, and it needs an external pull-up on SENSE. C1 and C2 are metal-oxide-metal (MOM) finger capacitors on Metal1–Metal4, built from identical ~243 fF unit cells, so each ratio is set by unit count:

| SEL | C1 : C2 | Extracted C1 / C2 | Expected V(C2) / V(C1) after sharing |
|---|---|---|---|
| 0 | 1 : 1 | 246 / 248 fF | 0.498 |
| 1 | 2 : 1 | 487 / 248 fF | 0.662 |
| 2 | 1 : 2 | 246 / 488 fF | 0.335 |
| 3 | 1 : 4 | 246 / 967 fF | 0.203 |

There is no reset transistor. C1 and C2 are reset by driving FORCE to 0 V with SAMPLE and SHARE both on.

**Test transistors (MODE 2).** All are 3.3 V devices, diode-connected:

| SEL | Device | W / L |
|---|---|---|
| 0 | NMOS | 1 / 0.28 µm |
| 1 | NMOS | 10 / 1 µm |
| 2 | PMOS | 1 / 0.28 µm |
| 3 | PMOS | 10 / 1 µm |

**Ring oscillator.** It is built from 31 inversions of standard cells and enabled by `uio[0]`. A ripple divider outputs it divided by 256 on `uo[0]` and by 16384 on `uo[1]`. `rst_n` resets the divider.

All numbers here are from simulation and post-layout extraction, not silicon.

## How to test

All `uio` pins are inputs. Set `MODE` before connecting instruments to the analog pins, and keep `MODE` at 0 between measurements.

**Pad baseline (MODE 0).** Apply a voltage to FORCE and to SENSE and measure the currents. This is the leakage of the pad path with every switch open, to subtract from the other measurements.

**Pad loopback (MODE 1).** Apply a small voltage difference between FORCE and SENSE and measure the current. This gives the pin-to-pin resistance of both pad paths plus about 0.1–0.35 kΩ of on-chip switch. Simulation with the Tiny Tapeout SKY130 pad figures (under 500 Ω) gives 1.2–1.4 kΩ. A step on FORCE shows the bandwidth.

**Test transistors (MODE 2).**
1. Drive FORCE from a waveform generator through a series resistor: 10 kΩ for currents up to ~150 µA, 1 MΩ for subthreshold.
2. Measure the FORCE pin and the SENSE pin. Device current is (V_generator − V_FORCE) / R_series. The device voltage is V_SENSE.
3. Use 10× probes (10 MΩ) on both pins, and subtract the probe currents (V / 10 MΩ) from the device current. With 1 MΩ inputs, the probe current swamps the subthreshold region, and the PMOS devices can't reach low currents.

**Charge sharing (MODE 3).** Connect a pull-up of about 330 kΩ from SENSE to 3.3 V. The follower output sits about 0.7–1.1 V above V(C2). Then, for the selected `SEL`:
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
- Non-linearity under 1.6 mV
- C2 droop under 2.5 mV per ms

**Ring oscillator.** Release `rst_n`, set `uio[0]` = 1, and measure the frequency on `uo[0]` (÷256) or `uo[1]` (÷16384). The oscillator frequency is 256 × f(`uo[0]`). Simulated before layout: 141–337 MHz at 3.3 V across corners and temperatures, so `uo[0]` is about 0.55–1.3 MHz; expect lower on silicon. Sweep VDPWR or temperature to see the oscillator's sensitivity.

## External hardware

- Waveform generator and two-channel oscilloscope, or an Analog Discovery-class USB instrument.
- 10× probes (10 MΩ) for the analog pins.
- Series resistors for driving FORCE: 10 kΩ and 1 MΩ.
- Pull-up resistor of about 330 kΩ from SENSE (`ua[1]`) to 3.3 V, for the charge-sharing readout.
