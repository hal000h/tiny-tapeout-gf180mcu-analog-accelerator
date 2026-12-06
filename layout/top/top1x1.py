#!/usr/bin/env python3
"""Top-level layout of tt_um_hal000h_analog_char in the TT GF180 1x1 digital template
(branch one-tile-plan: no analog pins).

Floorplan (um): digital macro across the top; below it a routing channel with a VDD bus
and one metal3 track per net between the macro and the analog blocks; under the channel
one row, aligned on a shared vss rail: lt4 (leakage timers), cap8 (capacitor array) and
roc (custom RO), between the power stripes. VDPWR / VGND are full-height metal4 stripes at
x = 3.84 and 342.6 um (the macro's own straps continue them; VGND sits right of the last
top pin so the row can use the whole width); TT requires them within 10 um of both edges.

Nets drop from their track to their block port: metal2 ports through a metal4 antenna
hop then metal2 (as in top.py); metal3 ports the same plus a via2; the metal4 f bus of
the timers straight down on metal4 from its track.

`python top1x1.py` writes cells/tt_um_hal000h_analog_char.mag, checks DRC and LVS against
sim/cells/top.spice, and writes the GDS/LEF. Verification and output reuse top.py.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "analog"))
sys.path.insert(0, str(HERE))
import build as B          # noqa: E402
import devices as dv       # noqa: E402
import top as T            # noqa: E402  (schematic, check, outputs, macro pins, stub picking)

TOP, TT, DIG, um = T.TOP, T.TT, T.DIG, T.um
U = T.U
TILE_H = 160.72
MACRO_Y = um(TILE_H - T.MACRO_H)
VDPWR_X, VGND_X = T.VDPWR_X, um(342.6)     # as flow.tcl's straps
TRACK_PITCH, JUMP = T.TRACK_PITCH, T.JUMP
ROW = [("lt4", 8.0), ("cap8", None), ("roc", None)]
ROW_GAP = um(4.0)

# macro pin <-> (block, port)
NETS = {"tf": ("lt4", "f"), "ts": ("lt4", "s"), "ts_b": ("lt4", "s_b"),
        **{f"tq{k}": ("lt4", f"q{k}") for k in range(4)},
        "rcen": ("roc", "en"), "rco": ("roc", "out"),
        "cvin": ("cap8", "vin"), "cfo": ("cap8", "fo"), "cfo_b": ("cap8", "fo_b"),
        **{f"cf{k}{t}": ("cap8", f"f{k}{t}") for k in range(4) for t in ("", "_b")},
        **{f"ch{k}{t}": ("cap8", f"h{k}{t}") for k in range(8) for t in ("", "_b")},
        "cpre": ("cap8", "pre"), "cpre_b": ("cap8", "pre_b"), "crun_b": ("cap8", "run_b"),
        "cq8": ("cap8", "q")}

Y_PIN = MACRO_Y + um(0.26)
TRACK0 = Y_PIN - um(0.7) - (len(NETS) - 1) * TRACK_PITCH
Y_VDD = TRACK0 - um(0.8)
ROW_TOP = Y_VDD - um(1.0)


def build():
    c = B.Cell(TOP)
    c.cmds = ["snap internal", f"def read {TT / 'tt_block_1x1_pgvdd.def'}",
              f"cellname rename tt_um_template {TOP}", f"load {TOP}", "box 0 0 0 0"]
    c.cmds += [f"box 0 {MACRO_Y} 0 {MACRO_Y}", "getcell dig child 0 0", "identify XDIG"]
    for name, x, use in (("VDPWR", VDPWR_X, "power"), ("VGND", VGND_X, "ground")):
        c.rect("metal4", x - um(1), um(5), x + um(1), um(TILE_H - 5))
        c.cmds += [f"box {x - um(1)} {um(5)} {x + um(1)} {um(TILE_H - 5)}", f"label {name} FreeSans 0.25u -metal4",
                   "port make", f"port use {use}", "port class bidirectional", "port connections n s e w"]
    # block row on one vss rail; the tallest block above the rail sets it
    blk, x = {}, None
    over = max(B.cell_bbox(n)[3] - B.ports(n)["vss"][2] for n, _ in ROW)
    y_rail = ROW_TOP - over
    for name, left in ROW:
        bb = B.cell_bbox(name)
        xl = um(left) if left is not None else x + ROW_GAP
        p, b = c.sub(name, xl - bb[0], y_rail - B.ports(name)["vss"][2], "X" + name.upper())
        blk[name] = (p, b)
        x = b[2]
        assert b[2] < VGND_X - um(1.5), f"{name} reaches the VGND stripe"
        assert b[1] > um(6), f"{name} reaches the bottom of the tile"
    # vss: the blocks' own rails joined along the row, then 1 um wide from the last block
    # (the RO, up to ~0.65 mA) to the VGND stripe; inside lt4 a wide rail would crowd the
    # switch cells' metal1
    x_vs = min(p["vss"][1] for p, _ in blk.values())
    xr_blk = max(b[2] for _, b in blk.values())
    c.wire("metal1", x_vs, y_rail, VGND_X, y_rail, B.M1HW)
    c.wire("metal1", xr_blk, y_rail, VGND_X, y_rail, 100)
    for v in ("via1", "via2", "via3"):
        c.via(v, VGND_X, y_rail)
    # vdd: metal3 bus from the VDPWR stripe, a stub up from each block
    xr = max(b[2] for _, b in blk.values())
    c.wire("metal3", VDPWR_X, Y_VDD, xr, Y_VDD)
    c.via("via3", VDPWR_X, Y_VDD)
    for name, (p, b) in blk.items():
        leads = [v[1] for k, v in p.items() if k not in ("vdd", "vss")]
        _, xv, yv = p["vdd"]
        xs = T.pick_stub_x(name, p, b, leads)
        c.wire("metal1", xv, yv, xs, yv, B.M1HW)
        c.via("via1", xs, yv); c.wire("metal2", xs, yv, xs, Y_VDD); c.via("via2", xs, Y_VDD)
    route(c, blk)
    return c


def route(c, blk):
    """One metal3 track per net, pin column down to the track, along to the port column,
    then down to the port. A net whose drop column is near another net's pin column takes
    a lower track (topological order)."""
    pins = T.macro_pins()
    nets = []
    for n, (bname, port) in NETS.items():
        layer, xt, yt = blk[bname][0][port]
        nets.append((n, pins[n], xt, (xt, yt, layer)))
    D = um(0.7)
    below = {n: {m for m, _, xe, _ in nets if m != n and abs(xp - xe) < D} for n, xp, _, _ in nets}
    order, seen, temp = [], set(), set()

    def visit(n):
        if n in seen:
            return
        if n in temp:
            raise RuntimeError("cyclic track constraints at " + n)
        temp.add(n)
        for m in below[n]:
            visit(m)
        temp.discard(n); seen.add(n); order.append(n)
    for n, *_ in sorted(nets, key=lambda t: t[2]):
        visit(n)
    track = {n: TRACK0 + i * TRACK_PITCH for i, n in enumerate(order)}
    assert max(track.values()) + um(0.6) < Y_PIN, "channel too small"
    for n, xp, xe, (xt, yt, layer) in nets:
        y = track[n]
        if abs(xp - xt) < um(1.5) and layer == "metal2":
            # pin almost above its port: a metal2 jog at the track height (as in top.py)
            c.wire("metal2", xp, Y_PIN, xp, y); c.wire("metal2", xp, y, xt, y); c.wire("metal2", xt, y, xt, yt)
            print(f"  {n}: pin {abs(xp - xt) / U:.2f} um from its port, metal2 jog")
            continue
        c.wire("metal2", xp, Y_PIN, xp, y); c.via("via2", xp, y)
        if layer == "metal4":
            # the timers' f bus: straight down on metal4 (it only meets switch diffusions)
            c.wire("metal3", xp, y, xt, y); c.via("via3", xt, y)
            c.wire("metal4", xt, y, xt, yt)
            continue
        jx = xt - JUMP if xp < xt else xt + JUMP
        assert all(abs(jx - sx) > um(2) and abs(xt - sx) > um(2) for sx in (VDPWR_X, VGND_X)), "jumper on a power stripe"
        c.wire("metal3", xp, y, jx, y)
        c.via("via3", jx, y); c.wire("metal4", jx, y, xt, y); c.via("via3", xt, y)
        c.via("via2", xt, y)
        c.wire("metal2", xt, y, xt, yt)
        if layer == "metal3":
            c.via("via2", xt, yt)
    print(f"routed {len(nets)} nets: tracks {TRACK0 / U:.2f}-{max(track.values()) / U:.2f} um")


def main():
    c = build()
    cmds = c.cmds + ["select top cell", f"save {B.CELLS}/{TOP}.mag"]
    B.run_magic([f"addpath {dv.GEN}", f"addpath {B.CELLS}", f"addpath {DIG}"] + cmds, f"{TOP}_build")
    print("built", TOP, "(1x1)")
    if "--nocheck" not in sys.argv:
        T.check()
    T.write_outputs()


if __name__ == "__main__":
    main()
