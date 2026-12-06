## How it works

A small GF180MCU chip that measures analog behaviour using only digital pins. It has no analog pins, so it fits one tile. There are two experiments:

**Leakage timers.** Four hold capacitors (MOM, about 238 fF each). Each is sampled through a different kind of analog switch from a node F that is driven from `ui[0]`:

| Timer | Switch | Output |
|---|---|---|
| 0 | Minimum-length transmission gate (NMOS 1 µm, PMOS 2 µm, L = 0.28 µm) | `uo[4]` |
| 1 | Long-channel transmission gate (L = 1 µm) | `uo[5]` |
| 2 | Two minimum-length transmission gates in series | `uo[6]` |
| 3 | NMOS-only switch (1/0.28 µm) | `uo[7]` |

`ui[1]` (S) closes all four switches together. After the switches open, F is flipped. Only the open switch's leakage then moves its capacitor, and an inverter on each capacitor flags the moment it crosses mid-rail. The time from flipping F to the output edge is C·ΔV / I_leak, so it measures the switch's leakage directly. It ranges from milliseconds (hot) to many minutes (cold).

There are two directions:
- **Falling:** sample 3.3 V, then F = 0. The output goes 0 → 1. This mostly measures subthreshold leakage.
- **Rising:** sample 0 V, then F = 3.3 V. The output goes 1 → 0. The transmission gates leak upward mainly through their PMOS drain junctions, so all three converge when cold. The NMOS-only switch has no such junction and, in simulation, doesn't rise at all.

**Ring oscillators.** Two oscillators, each with 31 inversions (a NAND2 enable stage and 30 inverters), and RO_EN (`uio[0]`) enables one of them:
- **Standard-cell oscillator (`ui[7]` = 0):** a ripple divider outputs it divided by 256 on `uo[0]` and by 16384 on `uo[1]`.
- **Custom oscillator (`ui[7]` = 1):** drawn from custom 3.3 V transistors (NMOS 1/0.28 µm, PMOS 2/0.28 µm), divided by 256 on `uo[3]`.

Comparing the two separates the transistors from the standard cells' layout. Only one runs at a time, so they can't pull each other through the supply. `rst_n` resets the dividers.

All numbers here are from simulation and post-layout extraction, not silicon.

## How to test

All `uio` pins are inputs.

**Leakage timers.** Watch `uo[4..7]` with a logic analyser or scope.
1. **Sample:** set S (`ui[1]`) = 1 and F (`ui[0]`) = 1 for a falling run, or F = 0 for a rising run.
2. Set S = 0.
3. Flip F, and start timing.
4. Record when each output changes.

All four timers run at once. Repeat at several temperatures; heating the board shows the strong temperature dependence.

Post-layout simulation, time from flipping F to the output edge, across process corners:

| Direction | Temperature | Timer 0 | Timer 1 | Timer 2 | Timer 3 |
|---|---|---|---|---|---|
| Falling | 85 °C | 3 ms – 0.37 s | 0.09 – 11 s | 25 ms – 4.6 s | 3 ms – 0.33 s |
| Falling | 27 °C | 0.09 – 26 s | 5 – 74 s, or over 1000 s | 2.7 – 4.7 s, or over 1000 s | 0.08 – 20 s |
| Falling | −40 °C | 39 – 145 s, or over 1000 s | over 1000 s | over 1000 s | 29 – 142 s |
| Rising | 85 °C | 18 ms – 3.5 s | 0.8 – 38 s | 67 ms – 11 s | none |
| Rising | 27 °C | 1.1 – 78 s | 27 – 93 s | 4.4 – 94 s | none |
| Rising | −40 °C | 74 – 134 s | 74 – 139 s | 74 – 139 s | none |

"Or over 1000 s" means some corners didn't fire within the 1000 s the simulation covered. "None" means the NMOS-only switch can't pull its capacitor up.

**Ring oscillators.** Release `rst_n` and set `uio[0]` = 1.
- **Standard-cell oscillator (`ui[7]` = 0):** measure `uo[0]` (÷256) or `uo[1]` (÷16384). Simulated before layout: 141–337 MHz at 3.3 V across corners and temperatures, so `uo[0]` is about 0.55–1.3 MHz. The standard-cell netlists have no wiring or junction capacitance, so expect lower on silicon.
- **Custom oscillator (`ui[7]` = 1):** measure `uo[3]` (÷256). Post-layout simulation: 199–364 MHz at 3.3 V (typical 268 MHz, about +24 % per volt of VDPWR), so `uo[3]` is about 0.78–1.4 MHz.

Sweep VDPWR or temperature to see each oscillator's sensitivity.

## External hardware

- Logic analyser or oscilloscope for `uo[0..7]`.
- A way to change the board temperature (hot air, or a heated plate) for the leakage timers.
