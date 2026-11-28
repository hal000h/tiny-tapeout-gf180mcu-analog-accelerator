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
ROW_TOP = um(271.0)
MACRO_Y = um(325.36 - 29.6)
VDPWR_X, VGND_X = um(3.84), um(203.84)
Y_VDD, Y_FORCE, Y_SENSE = um(272.0), um(272.8), um(273.6)
TRACK0, TRACK_PITCH = um(274.4), um(0.68)
JUMP = um(1.2)            # metal4 antenna jumper length at each enable drop
UA0_X, UA1_X = um(327.32), um(283.64)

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


def macro_pins():
    """{net: x centre} of the macro's bottom-edge pins, from dig.def (DEF units 2000/um)."""
    import re
    d = (DIG / "dig.def").read_text()
    out = {}
    for n, x1, y1, x2, y2, px, py in re.findall(
            r"- (\S+) \+ NET \S+.*?\+ LAYER \S+ \( (-?\d+) (-?\d+) \) \( (-?\d+) (-?\d+) \).*?\+ PLACED \( (-?\d+) (-?\d+) \)", d, re.S):
        if int(py) < 4000:
            out[n.replace("\\", "")] = (int(px) + (int(x1) + int(x2)) // 2) // 10   # 2000/um -> 200/um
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
    # ---- enables: channel routing ----
    route_enables(c, blk)
    return c


def pick_stub_x(name, p, b, leads):
    """x for a block's vdd stub on its vdd rail, >= 0.6 um from every control lead."""
    _, xv, yv = p["vdd"]
    for dx in range(0, um(12), 20):
        for x in (xv + dx, xv - dx):
            if all(abs(x - lx) >= um(0.6) for lx in leads) and b[0] + um(0.5) < x < b[2] - um(0.5):
                return x
    raise RuntimeError(f"no vdd stub position in {name}")


def route_enables(c, blk):
    pins = macro_pins()
    y_pin = MACRO_Y + um(0.26)
    nets = []
    for n, (bname, port) in NETS.items():
        layer, xt, yt = blk[bname][0][port]
        nets.append((n, pins[n], xt, yt, layer))
    # vertical constraints: if net b's drop column is near net a's pin column, b's track
    # must be below a's (b's drop would otherwise cross a's pin drop)
    D = um(0.7)
    below = {n: set() for n, *_ in nets}            # below[a] = nets that must be lower than a
    for a, xpa, *_ in nets:
        for b_, _, xtb, *_ in nets:
            if a != b_ and abs(xpa - xtb) < D:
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
    for n, xp, xt, yt, layer in nets:
        y = track[n]
        c.wire("metal2", xp, y_pin, xp, y); c.via("via2", xp, y)
        # metal4 jumper next to the drop (antenna): the long metal3 track stops JUMP short of
        # the drop and hops over on metal4, so while metal3 is etched the gate sees only its
        # short local stub (the macro reaches some drivers only through metal4)
        jx = xt - JUMP if xp < xt else xt + JUMP
        assert all(abs(jx - sx) > um(2) and abs(xt - sx) > um(2) for sx in (VDPWR_X, VGND_X)), f"{n}: jumper on a power stripe"
        c.wire("metal3", xp, y, jx, y)
        c.via("via3", jx, y); c.wire("metal4", jx, y, xt, y); c.via("via3", xt, y)
        c.via("via2", xt, y)
        c.wire("metal2", xt, y, xt, yt)
        if layer == "metal3":
            c.via("via2", xt, yt)
    # report
    print(f"routed {len(nets)} enables on tracks {TRACK0/U:.2f}-{max(track.values())/U:.2f} um")


def schematic_top():
    """Flatten sim/cells/top.spice to PDK devices and std-cell instances for LVS."""
    import re
    files = ("devices.spice", "tg.spice", "dlite_core.spice", "sf.spice", "devs.spice", "ro.spice", "top.spice")
    text = "\n".join((B.SIM / f).read_text() for f in files)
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
    print("DRC:", re.findall(r"DRC_COUNT (.*)", out))
    for w in re.findall(r"DRC_WHY (.*)", out)[:24]:
        print("  ", w[:220])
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
