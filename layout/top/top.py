#!/usr/bin/env python3
"""Top-level layout of tt_um_hal000h_analog_char in the TT GF180 1x2 analog template.

Floorplan (um): digital macro across the top (y 295.76-325.36); below it a routing
channel with VDD, FORCE and SENSE metal3 buses and one metal3 track per enable net;
under the channel one row of blocks: dl3, dl1, dl2 | VGND stripe | dl0, kblock, all
driven from their top edges. VDPWR/VGND are TT's full-height metal4 stripes at x = 3.84
and 203.84 um (the macro's own straps continue them). FORCE/SENSE reach the ua[0]/ua[1]
pads through the kblock buses and metal4 drops.

`python top.py` writes cells/tt_um_hal000h_analog_char.mag, then runs DRC on a flattened
copy and writes the GDS/LEF.
"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "analog"))
import build as B          # noqa: E402  (analog cell builder: Cell, ports, bbox, magic runner)
import devices as dv       # noqa: E402

TOP = "tt_um_hal000h_analog_char"
DIG = HERE.parent / "digital"
TT = HERE.parent / "tt"
U = 200                    # internal units per um


def um(v):
    return int(round(v * U))


# ---- placement -------------------------------------------------------------------------
# Vertical floorplan derived from the net counts (layout_heights below): the main
# channel's tracks fill down from just below the macro; the row-1 buses and row 1 sit
# below them; row 2's buses and channel sit below row 1's lowest block, row 2 below them.
MACRO_H = float(re.search(r"^set DIE_H ([0-9.]+)", (DIG / "flow.tcl").read_text(), re.M).group(1))
MACRO_Y = um(325.36 - MACRO_H)
VDPWR_X, VGND_X = um(3.84), um(203.84)
TRACK_PITCH = um(0.68)
JUMP = um(1.2)            # metal4 antenna jumper length at each enable drop
UA0_X, UA1_X = um(327.32), um(283.64)
STRIP_X0 = um(320.4)      # first strip column (right of kblock), one column per row-2 net
ROW2 = [("cim4", 8.0), ("ret4", None), ("kblock2", 207.0)]
NO_METAL4 = {"kblock", "kblock2"}   # blocks the metal4 pad drops (and row-3 columns) may cross
ROW3 = [("mma8", 8.0), ("dl4", 209.0)]
ROW4 = [("roc", 8.0), ("sa", 90.0)]   # custom RO, comparator; fed like row 3, from channel 4
# row-3 nets cross rows 1 and 2 on metal4 columns over the two Kelvin blocks (no metal4 in
# them), between kblock's force/sense risers and kblock2's right edge
COL3_X = (um(252.6), um(315.0))
ROW1_DEPTH = um(34.4)     # tallest row-1 block (the D-lite cells)

# block, left edge (um); placed left to right with their tops at ROW_TOP
ROW = [("dl3", 8.0), ("dl1", None), ("dl2", None), ("dl0", 209.0), ("kblock", None)]
ROW_GAP = um(4.0)

# macro output -> (block, port)
NETS = {
    "lb": ("kblock", "lb"), "lb_b": ("kblock", "lb_b"),
    **{f"d{k}": ("kblock", f"en{k}") for k in range(4)},
    **{f"d{k}_b": ("kblock", f"en{k}_b") for k in range(4)},
    **{f"g{k}": (f"dl{k}", "en") for k in range(4)},
    **{f"a{k}": (f"dl{k}", "sample") for k in range(4)},
    **{f"a{k}_b": (f"dl{k}", "sample_b") for k in range(4)},
    **{f"h{k}": (f"dl{k}", "share") for k in range(4)},
    **{f"h{k}_b": (f"dl{k}", "share_b") for k in range(4)},
}
# macro output -> (row-2 block, port)
NETS2 = {
    **{f"cf{k}": ("cim4", f"f{k}") for k in range(4)},
    **{f"cf{k}_b": ("cim4", f"f{k}_b") for k in range(4)},
    "csh": ("cim4", "sh"), "csh_b": ("cim4", "sh_b"), "cen": ("cim4", "en"),
    **{f"s{k}o": ("ret4", f"s{k}") for k in range(4)},
    **{f"s{k}o_b": ("ret4", f"s{k}_b") for k in range(3)},
    **{f"e{k}": ("ret4", f"e{k}") for k in range(4)},
    **{f"q{k}": ("kblock2", f"en{k}") for k in range(6)},
    **{f"q{k}_b": ("kblock2", f"en{k}_b") for k in range(6)},
}
# macro output -> (row-3 block, port)
NETS3 = {
    "ma": ("mma8", "sa"), "ma_b": ("mma8", "sa_b"), "men": ("mma8", "en"),
    **{f"mh{k}": ("mma8", f"h{k}") for k in range(8)},
    **{f"mh{k}_b": ("mma8", f"h{k}_b") for k in range(8)},
    "g4": ("dl4", "en"), "a4": ("dl4", "sample"), "a4_b": ("dl4", "sample_b"),
    "h4": ("dl4", "share"), "h4_b": ("dl4", "share_b"),
}
# macro pin <-> (row-4 block, port); rco runs the other way, from the RO to the macro's divider
NETS4 = {"rcen": ("roc", "en"), "rco": ("roc", "out"),
         "sclk": ("sa", "clk"), "cqp": ("sa", "qp"), "cqn": ("sa", "qn")}
# block -> (port on FORCE, port on SENSE), rows 3 and 4
PAD_PORTS = {"mma8": ("vin", "sense"), "dl4": ("vin", "sense"), "sa": ("inp", "inn")}



def layout_heights():
    """y of every channel element from the macro down, sized by the number of nets."""
    y_pin = MACRO_Y + um(0.26)
    n1 = len(NETS) + len(NETS2) + len(NETS3) + len(NETS4)   # every net has a main-channel track
    track0 = y_pin - um(0.7) - (n1 - 1) * TRACK_PITCH
    y_sense, y_force, y_vdd = track0 - um(0.8), track0 - um(1.6), track0 - um(2.4)
    row_top = y_vdd - um(1.0)
    row1_bottom = row_top - ROW1_DEPTH
    track2_top = row1_bottom - um(1.2)
    track2_0 = track2_top - (len(NETS2) - 1) * TRACK_PITCH
    y_sense2, y_force2, y_vdd2 = track2_0 - um(0.8), track2_0 - um(1.6), track2_0 - um(2.4)
    row2_top = y_vdd2 - um(1.0)
    # row 2 shares one vss rail; its lowest block sets the row's bottom
    over = max(B.cell_bbox(n)[3] - B.ports(n)["vss"][2] for n, _ in ROW2)
    under = max(B.ports(n)["vss"][2] - B.cell_bbox(n)[1] for n, _ in ROW2)
    row2_bottom = row2_top - over - under
    track3_top = row2_bottom - um(1.2)
    track3_0 = track3_top - (len(NETS3) - 1) * TRACK_PITCH
    y_sense3, y_force3, y_vdd3 = track3_0 - um(0.8), track3_0 - um(1.6), track3_0 - um(2.4)
    row3_top = y_vdd3 - um(1.0)
    over3 = max(B.cell_bbox(n)[3] - B.ports(n)["vss"][2] for n, _ in ROW3)
    under3 = max(B.ports(n)["vss"][2] - B.cell_bbox(n)[1] for n, _ in ROW3)
    track4_top = row3_top - over3 - under3 - um(1.2)
    track4_0 = track4_top - (len(NETS4) - 1) * TRACK_PITCH
    y_sense4, y_force4, y_vdd4 = track4_0 - um(0.8), track4_0 - um(1.6), track4_0 - um(2.4)
    row4_top = y_vdd4 - um(1.0)
    return dict(TRACK4_0=track4_0, Y_SENSE4=y_sense4, Y_FORCE4=y_force4, Y_VDD4=y_vdd4, ROW4_TOP=row4_top,
                TRACK0=track0, Y_SENSE=y_sense, Y_FORCE=y_force, Y_VDD=y_vdd, ROW_TOP=row_top,
                TRACK2_0=track2_0, Y_SENSE2=y_sense2, Y_FORCE2=y_force2, Y_VDD2=y_vdd2, ROW2_TOP=row2_top,
                TRACK3_0=track3_0, Y_SENSE3=y_sense3, Y_FORCE3=y_force3, Y_VDD3=y_vdd3, ROW3_TOP=row3_top)


globals().update(layout_heights())
print("floorplan: row4 top %.2f um; " % (ROW4_TOP / U), end="")
print("row1 top %.2f, row2 top %.2f, row3 top %.2f um; main tracks from %.2f, channel 2 from %.2f, "
      "channel 3 from %.2f" % (ROW_TOP / U, ROW2_TOP / U, ROW3_TOP / U, TRACK0 / U, TRACK2_0 / U, TRACK3_0 / U))


def macro_pins():
    """{net: x centre} of the macro's bottom-edge pins, from dig.def (DEF units 2000/um).

    Each pin's DEF entry is parsed on its own: TT's top-edge pins are FIXED rather than
    PLACED, and a pattern spanning entries would swallow the following pin.
    """
    import re
    d = (DIG / "dig.def").read_text()
    pins = d[d.index("\nPINS"):d.index("END PINS")]
    out = {}
    for entry in re.split(r"\n\s+- ", pins)[1:]:
        name = entry.split()[0].replace("\\", "")
        lay = re.search(r"\+ LAYER \S+ \( (-?\d+) (-?\d+) \) \( (-?\d+) (-?\d+) \)", entry)
        pl = re.search(r"\+ (?:PLACED|FIXED) \( (-?\d+) (-?\d+) \)", entry)
        if lay and pl and int(pl.group(2)) < 4000:
            out[name] = (int(pl.group(1)) + (int(lay.group(1)) + int(lay.group(3))) // 2) // 10   # 2000/um -> 200/um
    return out


def build():
    c = B.Cell(TOP)
    c.cmds = ["snap internal", f"def read {TT / 'tt_analog_1x2.def'}",
              f"cellname rename tt_um_template {TOP}", f"load {TOP}", "box 0 0 0 0"]
    # digital macro, its TT pins over the template pins
    c.cmds += [f"box 0 {MACRO_Y} 0 {MACRO_Y}", "getcell dig child 0 0", "identify XDIG"]
    # TT power stripes (ports), full height as the template script draws them
    for name, x, use in (("VDPWR", VDPWR_X, "power"), ("VGND", VGND_X, "ground")):
        c.rect("metal4", x - um(1), um(5), x + um(1), um(320.36))
        # label the whole stripe (as TT's template script does) so the LEF port is the stripe
        c.cmds += [f"box {x - um(1)} {um(5)} {x + um(1)} {um(320.36)}", f"label {name} FreeSans 0.25u -metal4",
                   "port make", f"port use {use}", "port class bidirectional", "port connections n s e w"]
    # block row
    blk, x = {}, None
    for name, left in ROW:
        bb = B.cell_bbox(name)
        xl = um(left) if left is not None else x + ROW_GAP
        ox, oy = xl - bb[0], ROW_TOP - bb[3]
        p, b = c.sub(name, ox, oy, "X" + name.upper())
        blk[name] = (p, b)
        x = b[2]
        assert not (b[0] < VGND_X + um(1.5) and b[2] > VGND_X - um(1.5)), f"{name} overlaps the VGND stripe"
    assert blk["kblock"][1][2] < UA0_X - um(2), "kblock reaches the ua[0] drop"
    # ---- power ----
    # vss: one metal1 row rail through all D-lite cells, tied to the VGND stripe
    y_vss = blk["dl3"][0]["vss"][2]
    c.wire("metal1", blk["dl3"][1][0], y_vss, blk["dl0"][1][2], y_vss, B.M1HW)
    for v in ("via1", "via2", "via3"):
        c.via(v, VGND_X, y_vss)
    pk, bk = blk["kblock"]
    yk = pk["vss"][2]
    xg = (blk["dl0"][1][2] + bk[0]) // 2
    c.wire("metal1", blk["dl0"][1][2], y_vss, xg, y_vss, B.M1HW)
    c.wire("metal1", xg, y_vss, xg, yk, B.M1HW)
    c.wire("metal1", xg, yk, pk["vss"][1], yk, B.M1HW)
    # vdd: metal3 bus in the channel from the VDPWR stripe; metal2 stubs up from each block
    c.wire("metal3", VDPWR_X, Y_VDD, bk[2], Y_VDD)
    c.via("via3", VDPWR_X, Y_VDD)
    lead_x = {}   # block -> x of its metal2 control leads (stubs must keep clear)
    for name, (p, b) in blk.items():
        lead_x[name] = [v[1] for k, v in p.items() if k not in ("vdd", "vss", "vin", "sense", "force")
                        and not k.startswith("n")]
    for name, (p, b) in blk.items():
        _, xv, yv = p["vdd"]
        xs = pick_stub_x(name, p, b, lead_x[name])
        c.wire("metal1", xv, yv, xs, yv, B.M1HW)
        c.via("via1", xs, yv)
        c.wire("metal2", xs, yv, xs, Y_VDD)
        c.via("via2", xs, Y_VDD)
    # ---- FORCE / SENSE ----
    c.wire("metal3", blk["dl3"][1][0], Y_FORCE, bk[0] + um(1), Y_FORCE)
    c.wire("metal3", blk["dl3"][1][0], Y_SENSE, bk[0] + um(2), Y_SENSE)
    for k in range(4):
        p, b = blk[f"dl{k}"]
        _, xv, yv = p["vin"]
        c.via("via2", xv, yv); c.via("via3", xv, yv)
        c.wire("metal4", xv, yv, xv, Y_FORCE); c.via("via3", xv, Y_FORCE)
        _, xs_, ys_ = p["sense"]
        c.via("via3", xs_, ys_)
        c.wire("metal4", xs_, ys_, xs_, Y_SENSE); c.via("via3", xs_, Y_SENSE)
    # kblock buses: up to the channel buses, and down to the pads
    _, xf, yf = pk["force"]; _, xs0, ys0 = pk["sense"]
    xf1, xs1 = bk[0] + um(1), bk[0] + um(2)
    for (y, x) in ((yf, xf1), (ys0, xs1)):
        c.via("via3", x, y)
    c.wire("metal4", xf1, yf, xf1, Y_FORCE); c.via("via3", xf1, Y_FORCE)
    c.wire("metal4", xs1, ys0, xs1, Y_SENSE); c.via("via3", xs1, Y_SENSE)
    c.wire("metal3", bk[2] - um(0.5), yf, UA0_X, yf)        # FORCE bus out to the ua[0] drop
    c.via("via3", UA0_X, yf); c.wire("metal4", UA0_X, yf, UA0_X, um(0.5))
    c.via("via3", UA1_X, ys0); c.wire("metal4", UA1_X, ys0, UA1_X, um(0.5))
    # ---- row 2 ----
    # row-2 blocks share one vss rail height; the row's tallest block above it sets it
    blk2, x = {}, None
    over = max(B.cell_bbox(n)[3] - B.ports(n)["vss"][2] for n, _ in ROW2)
    y_rail2 = ROW2_TOP - over
    for name, left in ROW2:
        bb = B.cell_bbox(name)
        xl = um(left) if left is not None else x + ROW_GAP
        p, b = c.sub(name, xl - bb[0], y_rail2 - B.ports(name)["vss"][2], "X" + name.upper())
        blk2[name] = (p, b)
        x = b[2]
        assert not (b[0] < VGND_X + um(1.5) and b[2] > VGND_X - um(1.5)), f"{name} overlaps the VGND stripe"
        assert name in NO_METAL4 or b[2] < UA1_X - um(2), f"{name} reaches the ua[1] drop"
        assert b[2] < STRIP_X0 - um(1.5), f"{name} reaches the metal2 strip"
    xr = max(b[2] for _, b in blk2.values())
    # vss: row-2 rail (all row-2 cells share the D-lite rail height) out to the VGND stripe
    y_vss2 = next(iter(blk2.values()))[0]["vss"][2]
    c.wire("metal1", min(b[0] for _, b in blk2.values()), y_vss2, max(b[2] for _, b in blk2.values()), y_vss2, B.M1HW)
    for v in ("via1", "via2", "via3"):
        c.via(v, VGND_X, y_vss2)
    # vdd: metal3 bus from the VDPWR stripe, stubs up from each block
    c.wire("metal3", VDPWR_X, Y_VDD2, xr, Y_VDD2)
    c.via("via3", VDPWR_X, Y_VDD2)
    for name, (p, b) in blk2.items():
        leads = [v[1] for k, v in p.items() if k not in ("vdd", "vss", "vin", "force", "sense") and not k.startswith("n")]
        _, xv, yv = p["vdd"]
        xs = pick_stub_x(name, p, b, leads)
        c.wire("metal1", xv, yv, xs, yv, B.M1HW)
        c.via("via1", xs, yv); c.wire("metal2", xs, yv, xs, Y_VDD2); c.via("via2", xs, Y_VDD2)
    # FORCE2 / SENSE2: metal3 buses tapped from the metal4 drops to ua[0] / ua[1]
    c.via("via3", UA0_X, Y_FORCE2); c.wire("metal3", min(b[0] for _, b in blk2.values()), Y_FORCE2, UA0_X, Y_FORCE2)
    c.via("via3", UA1_X, Y_SENSE2); c.wire("metal3", min(b[0] for _, b in blk2.values()), Y_SENSE2, UA1_X, Y_SENSE2)
    for name, (p, b) in blk2.items():
        _, xv, yv = p["vin"] if "vin" in p else p["force"]
        c.via("via3", xv, yv); c.wire("metal4", xv, yv, xv, Y_FORCE2); c.via("via3", xv, Y_FORCE2)
        _, xs_, ys_ = p["sense"]
        c.via("via3", xs_, ys_); c.wire("metal4", xs_, ys_, xs_, Y_SENSE2); c.via("via3", xs_, Y_SENSE2)
    # ---- row 3 ----
    # row-3 blocks share one vss rail height; the row's tallest block above it sets it
    blk3 = {}
    over3 = max(B.cell_bbox(n)[3] - B.ports(n)["vss"][2] for n, _ in ROW3)
    y_rail3 = ROW3_TOP - over3
    for name, left in ROW3:
        bb = B.cell_bbox(name)
        p, b = c.sub(name, um(left) - bb[0], y_rail3 - B.ports(name)["vss"][2], "X" + name.upper())
        blk3[name] = (p, b)
        assert not (b[0] < VGND_X + um(1.5) and b[2] > VGND_X - um(1.5)), f"{name} overlaps the VGND stripe"
        assert b[2] < UA1_X - um(2), f"{name} reaches the ua[1] drop"
        assert b[1] > um(6), f"{name} reaches the bottom of the tile"
    xr3 = max(b[2] for _, b in blk3.values())
    xl3 = min(b[0] for _, b in blk3.values())
    # vss: rail out to the VGND stripe
    y_vss3 = next(iter(blk3.values()))[0]["vss"][2]
    c.wire("metal1", xl3, y_vss3, max(xr3, VGND_X), y_vss3, B.M1HW)
    for v in ("via1", "via2", "via3"):
        c.via(v, VGND_X, y_vss3)
    # vdd: metal3 bus from the VDPWR stripe, stubs up from each block
    c.wire("metal3", VDPWR_X, Y_VDD3, xr3, Y_VDD3)
    c.via("via3", VDPWR_X, Y_VDD3)
    for name, (p, b) in blk3.items():
        leads = [v[1] for k, v in p.items() if k not in ("vdd", "vss", "vin", "force", "sense")]
        _, xv, yv = p["vdd"]
        xs = pick_stub_x(name, p, b, leads)
        c.wire("metal1", xv, yv, xs, yv, B.M1HW)
        c.via("via1", xs, yv); c.wire("metal2", xs, yv, xs, Y_VDD3); c.via("via2", xs, Y_VDD3)
    # FORCE3 / SENSE3: metal3 buses tapped from the metal4 drops to ua[0] / ua[1]
    c.via("via3", UA0_X, Y_FORCE3); c.wire("metal3", xl3, Y_FORCE3, UA0_X, Y_FORCE3)
    c.via("via3", UA1_X, Y_SENSE3); c.wire("metal3", xl3, Y_SENSE3, UA1_X, Y_SENSE3)
    for name, (p, b) in blk3.items():
        lv, xv, yv = p["vin"]
        if lv == "metal2":
            c.via("via2", xv, yv)
        c.via("via3", xv, yv); c.wire("metal4", xv, yv, xv, Y_FORCE3); c.via("via3", xv, Y_FORCE3)
        _, xs_, ys_ = p["sense"]
        c.via("via3", xs_, ys_); c.wire("metal4", xs_, ys_, xs_, Y_SENSE3); c.via("via3", xs_, Y_SENSE3)
    # ---- row 4 ----
    # one vss rail height for the row; the tallest block above it sets it
    blk4 = {}
    over4 = max(B.cell_bbox(n)[3] - B.ports(n)["vss"][2] for n, _ in ROW4)
    y_rail4 = ROW4_TOP - over4
    for name, left in ROW4:
        bb = B.cell_bbox(name)
        p, b = c.sub(name, um(left) - bb[0], y_rail4 - B.ports(name)["vss"][2], "X" + name.upper())
        blk4[name] = (p, b)
        assert b[2] < VGND_X - um(1.5), f"{name} reaches the VGND stripe"
        assert b[1] > um(6), f"{name} reaches the bottom of the tile"
    xl4 = min(b[0] for _, b in blk4.values()); xr4 = max(b[2] for _, b in blk4.values())
    # vss: a 1 um rail through the row (over each block's own tap rail) to the VGND stripe;
    # the ring oscillator draws ~0.1-0.6 mA
    x_vs4 = min(p["vss"][1] for p, _ in blk4.values())
    c.wire("metal1", x_vs4, y_rail4, VGND_X, y_rail4, 100)
    for v in ("via1", "via2", "via3"):
        c.via(v, VGND_X, y_rail4)
    # vdd: metal3 bus from the VDPWR stripe, a stub up from each block
    c.wire("metal3", VDPWR_X, Y_VDD4, xr4, Y_VDD4)
    c.via("via3", VDPWR_X, Y_VDD4)
    for name, (p, b) in blk4.items():
        leads = [v[1] for k, v in p.items() if k not in ("vdd", "vss")]
        _, xv, yv = p["vdd"]
        xs = pick_stub_x(name, p, b, leads)
        c.wire("metal1", xv, yv, xs, yv, B.M1HW)
        c.via("via1", xs, yv); c.wire("metal2", xs, yv, xs, Y_VDD4); c.via("via2", xs, Y_VDD4)
    # FORCE4 / SENSE4 for blocks on the pads, tapped from the metal4 drops to ua[0] / ua[1]
    on_pads = [(n, pb) for n, pb in blk4.items() if n in PAD_PORTS]
    if on_pads:
        xb = min(pb[1][0] for _, pb in on_pads)
        c.via("via3", UA0_X, Y_FORCE4); c.wire("metal3", xb, Y_FORCE4, UA0_X, Y_FORCE4)
        c.via("via3", UA1_X, Y_SENSE4); c.wire("metal3", xb, Y_SENSE4, UA1_X, Y_SENSE4)
        for name, (p, b) in on_pads:
            for port, ybus in zip(PAD_PORTS[name], (Y_FORCE4, Y_SENSE4)):
                lv, xv, yv = p[port]
                if lv == "metal2":
                    c.via("via2", xv, yv)
                c.via("via3", xv, yv); c.wire("metal4", xv, yv, xv, ybus); c.via("via3", xv, ybus)
    # ---- enables: channel routing ----
    route_enables(c, blk, blk2, blk3, blk4)
    return c


def pick_stub_x(name, p, b, leads):
    """x for a block's vdd stub on its vdd rail, >= 0.7 um from every control lead (the
    stub's 0.38 um via pads then clear a 0.28 um lead by the 0.28 um metal2 spacing)."""
    _, xv, yv = p["vdd"]
    for dx in range(0, um(12), 20):
        for x in (xv + dx, xv - dx):
            if all(abs(x - lx) >= um(0.7) for lx in leads) and b[0] + um(0.5) < x < b[2] - um(0.5):
                return x
    raise RuntimeError(f"no vdd stub position in {name}")


def col3_positions(blk, blk2, pins, n):
    """x of n metal4 columns for the row-3 nets inside COL3_X, >= 0.6 um (centre to the edge
    of any via3 pad) from every other metal4 they would cross: the ua[1] drop and the
    antenna jumpers of the kblock (row 1) and kblock2 (row 2) enables."""
    bad = [(UA1_X - um(1.2), UA1_X + um(1.2))]
    for nets, bl, east in ((NETS, blk, None), (NETS2, blk2, True)):
        for net, (bname, port) in nets.items():
            if bname not in NO_METAL4:
                continue
            xt = bl[bname][0][port][1]
            go_east = east if east is not None else pins[net] > xt
            jx = xt + JUMP if go_east else xt - JUMP
            bad.append((min(jx, xt) - um(0.2), max(jx, xt) + um(0.2)))
    cols, x = [], COL3_X[0]
    while len(cols) < n:
        assert x <= COL3_X[1], f"only {len(cols)} of {n} row-3 columns fit"
        hit = [hi for lo, hi in bad if lo - um(0.6) < x < hi + um(0.6)]
        if hit:
            x = max(hit) + um(0.6) + 1
            continue
        cols.append(x); x += TRACK_PITCH
    return cols


def route_enables(c, blk, blk2, blk3, blk4):
    """Main channel: one metal3 track per net. Row-1 nets drop straight to their block;
    row-2 nets run east to their own strip column, down on metal2 to a channel-2 track,
    then west to their block; row-3 nets run to their own metal4 column over the Kelvin
    blocks, down to a channel-3 track, then west to their block. Every final drop starts
    with a metal4 antenna hop."""
    pins = macro_pins()
    y_pin = MACRO_Y + um(0.26)
    nets = []                                  # (net, pin x, main-channel x end, target)
    strip = {}
    for i, n in enumerate(NETS2):
        strip[n] = STRIP_X0 + i * TRACK_PITCH
    for n, (bname, port) in NETS.items():
        layer, xt, yt = blk[bname][0][port]
        nets.append((n, pins[n], xt, (xt, yt, layer)))
    for n, (bname, port) in NETS2.items():
        layer, xt, yt = blk2[bname][0][port]
        nets.append((n, pins[n], strip[n], (xt, yt, layer)))
    col = dict(zip(list(NETS3) + list(NETS4), col3_positions(blk, blk2, pins, len(NETS3) + len(NETS4))))
    for n, (bname, port) in NETS3.items():
        layer, xt, yt = blk3[bname][0][port]
        nets.append((n, pins[n], col[n], (xt, yt, layer)))
    for n, (bname, port) in NETS4.items():
        layer, xt, yt = blk4[bname][0][port]
        nets.append((n, pins[n], col[n], (xt, yt, layer)))
    # vertical constraints in the main channel: a net whose drop column (or strip column)
    # is near another net's pin column must take a lower track
    D = um(0.7)
    below = {n: set() for n, *_ in nets}
    for a, xpa, *_ in nets:
        for b_, _, xeb, _ in nets:
            # (a row-3 net leaves its track on metal4: no metal2 below it to collide with)
            if a != b_ and b_ not in NETS3 and b_ not in NETS4 and abs(xpa - xeb) < D:
                below[a].add(b_)
    order, seen, temp = [], set(), set()
    def visit(n):
        if n in seen: return
        if n in temp: raise RuntimeError("cyclic track constraints at " + n)
        temp.add(n)
        for m in below[n]: visit(m)
        temp.discard(n); seen.add(n); order.append(n)
    for n, *_ in sorted(nets, key=lambda t: t[2]):
        visit(n)
    track = {n: TRACK0 + i * TRACK_PITCH for i, n in enumerate(order)}
    assert max(track.values()) + um(0.6) < y_pin, "channel too small"
    track2 = {n: TRACK2_0 + i * TRACK_PITCH for i, n in enumerate(NETS2)}
    row1_bottom = min(b[1] for _, b in blk.values())
    assert max(track2.values()) + um(0.6) < row1_bottom, "channel 2 too small"
    track3 = {n: TRACK3_0 + i * TRACK_PITCH for i, n in enumerate(NETS3)}
    row2_bottom = min(b[1] for _, b in blk2.values())
    assert max(track3.values()) + um(0.6) < row2_bottom, "channel 3 too small"
    track4 = {n: TRACK4_0 + i * TRACK_PITCH for i, n in enumerate(NETS4)}
    row3_bottom = min(b[1] for _, b in blk3.values())
    assert max(track4.values()) + um(0.6) < row3_bottom, "channel 4 too small"

    def drop(xfrom, y, target):
        """Metal4 antenna hop next to the drop, then metal2 down to the port."""
        xt, yt, layer = target
        jx = xt - JUMP if xfrom < xt else xt + JUMP
        assert all(abs(jx - sx) > um(2) and abs(xt - sx) > um(2) for sx in (VDPWR_X, VGND_X)), "jumper on a power stripe"
        c.wire("metal3", xfrom, y, jx, y)
        c.via("via3", jx, y); c.wire("metal4", jx, y, xt, y); c.via("via3", xt, y)
        c.via("via2", xt, y)
        c.wire("metal2", xt, y, xt, yt)
        if layer == "metal3":
            c.via("via2", xt, yt)

    for n, xp, xe, target in nets:
        y = track[n]
        if n in NETS and abs(xp - target[0]) < um(1.5):
            # pin almost above its target: two via2 cuts on one track would be too close, so
            # jog across on metal2 at the track height (all metal2, ~45 um: antenna-safe)
            xt, yt, layer = target
            c.wire("metal2", xp, y_pin, xp, y); c.wire("metal2", xp, y, xt, y); c.wire("metal2", xt, y, xt, yt)
            if layer == "metal3":
                c.via("via2", xt, yt)
            print(f"  {n}: pin {abs(xp - xt) / U:.2f} um from its target, metal2 jog")
            continue
        c.wire("metal2", xp, y_pin, xp, y); c.via("via2", xp, y)
        if n in NETS3 or n in NETS4:
            c.wire("metal3", xp, y, xe, y); c.via("via3", xe, y)
            y3 = track3[n] if n in NETS3 else track4[n]
            c.wire("metal4", xe, y, xe, y3); c.via("via3", xe, y3)
            drop(xe, y3, target)
        elif n in NETS2:
            c.wire("metal3", xp, y, xe, y); c.via("via2", xe, y)
            y2 = track2[n]
            c.wire("metal2", xe, y, xe, y2); c.via("via2", xe, y2)
            drop(xe, y2, target)
        else:
            drop(xp, y, target)
    print(f"routed {len(nets)} enables: main tracks {TRACK0/U:.2f}-{max(track.values())/U:.2f} um, "
          f"channel 2 {TRACK2_0/U:.2f}-{max(track2.values())/U:.2f} um, "
          f"channel 3 {TRACK3_0/U:.2f}-{max(track3.values())/U:.2f} um, channel 4 {TRACK4_0/U:.2f} um, "
          f"row-3 columns {min(col.values())/U:.2f}-{max(col.values())/U:.2f} um")


def schematic_top():
    """Flatten sim/cells/top.spice to PDK devices and std-cell instances for LVS."""
    import re
    text = "\n".join(f.read_text() for f in sorted(B.SIM.glob("*.spice")))   # every sim cell netlist
    lines = []
    for l in text.splitlines():
        if l.startswith("+") and lines: lines[-1] += " " + l[1:]
        else: lines.append(l)
    defs, cur = {}, None
    for l in lines:
        t = l.split()
        if not t or t[0].startswith("*"): continue
        if t[0].lower() == ".subckt":
            cur = t[1]; defs[cur] = ([x for x in t[2:] if "=" not in x],
                                     dict(x.split("=") for x in t[2:] if "=" in x), [])
        elif t[0].lower() == ".ends": cur = None
        elif cur: defs[cur][2].append(t)
    out = []
    def ev(v, env):
        v = v.strip("{}")
        for k, val in sorted(env.items(), key=lambda kv: -len(kv[0])):
            v = v.replace(k, str(val))
        return v
    def flat(sub, conn, env, prefix):
        ports, defaults, body = defs[sub]
        e = dict(defaults); e.update(env)
        for t in body:
            args = [a for a in t[1:] if "=" not in a]
            kv = dict(a.split("=") for a in t[1:] if "=" in a)
            cell, nets = args[-1], [conn.get(n, prefix + n) for n in args[:-1]]
            if cell in ("nmos3", "pmos3"):
                w, l = ev(kv.get("w", "1u"), e), ev(kv.get("l", "0.28u"), e)
                out.append(f"X{prefix}{t[0]} {' '.join(nets)} {'nfet_03v3' if cell == 'nmos3' else 'pfet_03v3'} w={w} l={l}")
            elif cell.startswith("gf180mcu_fd_sc"):
                out.append(f"X{prefix}{t[0]} {' '.join(nets)} {cell}")
            elif cell in ("pnp_10p00x10p00", "ppolyf_u"):
                params = " ".join(f"{k}={ev(v, e)}" for k, v in kv.items())
                out.append(f"X{prefix}{t[0]} {' '.join(nets)} {cell} {params}".rstrip())
            elif t[0][0] in "CcRr":
                continue
            else:
                flat(cell, dict(zip(defs[cell][0], nets)), {k: ev(v, e) for k, v in kv.items()}, prefix + t[0] + "_")
    ports = defs[TOP][0]
    flat(TOP, {p: p for p in ports}, {}, "")
    return f".subckt {TOP} {' '.join(ports)}\n" + "\n".join(out) + "\n.ends\n"


def check():
    """DRC on a flattened copy, extraction, and netgen LVS against sim/cells/top.spice."""
    import os, re, subprocess
    out = B.run_magic([f"addpath {dv.GEN}", f"addpath {B.CELLS}", f"addpath {DIG}", f"load {TOP}",
                       "select top cell", f"flatten {TOP}_flat", f"load {TOP}_flat", "select top cell",
                       "drc euclidean on", "drc style drc(full)", "drc check", "drc catchup",
                       "puts \"DRC_COUNT [drc listall count total]\"",
                       "foreach w [drc listall why] { puts \"DRC_WHY $w\" }",
                       f"load {TOP}", "select top cell", f"extract path {B.CELLS}", "extract all",
                       "ext2spice lvs", f"ext2spice -p {B.CELLS} -o {B.CELLS}/{TOP}_ext.spice {TOP}"],
                      f"{TOP}_check")
    # same allow-list as the cell checks (PDK fixed-cell artifacts; see build.DRC_ALLOW)
    whys = re.findall(r"DRC_WHY (.*)", out)
    n_kept, n_allowed, kept = 0, 0, []
    for msg, boxes in zip(whys[0::2], whys[1::2]):
        n = len(re.findall(r"\{", boxes))
        if msg in B.DRC_ALLOW:
            n_allowed += n
        else:
            n_kept += n; kept += [msg, boxes]
    print("DRC:", n_kept, f"({n_allowed} allow-listed PDK-cell artifact boxes ignored)" if n_allowed else "",
          "| Magic count", re.findall(r"DRC_COUNT (.*)", out))
    for w in kept[:24]:
        print("  ", w[:220])
    B.fix_pnp_name(B.CELLS / f"{TOP}_ext.spice")
    sch = B.CELLS / f"{TOP}_sch.spice"
    sch.write_text(schematic_top())
    pdk = Path(os.environ["PDK_ROOT"]) / "gf180mcuD"
    tcl = B.CELLS / f"{TOP}_lvs.tcl"
    tcl.write_text(f"""set c1 [readnet spice {B.CELLS}/{TOP}_ext.spice]
set c2 [readnet spice {pdk}/libs.ref/gf180mcu_fd_sc_mcu7t5v0/spice/gf180mcu_fd_sc_mcu7t5v0.spice]
readnet spice {sch} $c2
lvs "$c1 {TOP}" "$c2 {TOP}" {pdk}/libs.tech/netgen/gf180mcuD_setup.tcl {B.CELLS}/{TOP}_lvs.out
quit
""")
    subprocess.run(["netgen", "-batch", "source", str(tcl)], capture_output=True, text=True)
    res = re.findall(r"Final result: (.*)", (B.CELLS / f"{TOP}_lvs.out").read_text())
    print("LVS:", res[-1] if res else "no result")


def main():
    c = build()
    cmds = c.cmds + ["select top cell", f"save {B.CELLS}/{TOP}.mag"]
    B.run_magic([f"addpath {dv.GEN}", f"addpath {B.CELLS}", f"addpath {DIG}"] + cmds, f"{TOP}_build")
    print("built", TOP)
    if "--nocheck" not in sys.argv:
        check()
    write_outputs()


def write_outputs():
    """GDS and LEF where TT expects them: <repo>/gds/<top>.gds, <repo>/lef/<top>.lef."""
    repo = HERE.parents[1]
    (repo / "gds").mkdir(exist_ok=True); (repo / "lef").mkdir(exist_ok=True)
    B.run_magic([f"addpath {dv.GEN}", f"addpath {B.CELLS}", f"addpath {DIG}", f"load {TOP}",
                 "select top cell", f"gds write {repo}/gds/{TOP}.gds",
                 f"lef write {repo}/lef/{TOP}.lef -hide -pinonly"], f"{TOP}_out")
    print("wrote", repo / "gds" / f"{TOP}.gds", "and lef")


if __name__ == "__main__":
    main()
