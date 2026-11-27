#!/usr/bin/env python3
"""Scripted Magic layout for the analog leaf cells, with DRC + LVS checks.

Each cell function builds a list of Magic commands from device terminal positions
(devices.py), in internal units (5 nm). `python build.py <cell>` writes cells/<cell>.mag,
then runs Magic DRC/extraction and netgen LVS against the matching subckt in sim/cells.
"""
import os, re, subprocess, sys
from pathlib import Path
import devices as dv

HERE = Path(__file__).resolve().parent
CELLS = HERE / "cells"
SIM = HERE.parents[1] / "sim" / "cells"
# Via pads (internal units, 5 nm): cut 0.26 um (via1) / 0.28 um (via2, via3); each metal pad is
# 0.38 x 0.40 um, which meets the 0.06/0.04 (via1) and 0.05/0.03 (via2/3) directional
# enclosures and the 0.1444 um^2 minimum metal area.
CUT = {"via1": 26, "via2": 28, "via3": 28}
LOWER = {"via1": "metal1", "via2": "metal2", "via3": "metal3"}
UPPER = {"via1": "metal2", "via2": "metal3", "via3": "metal4"}
PAD_HX, PAD_HY = 38, 40
W2 = 28   # half-width of a 0.28 um metal2/metal3 wire
M1HW = 23  # half-width of a 0.23 um metal1 wire
TAP_H = 60  # half-size of a body-tap diffusion (0.6 um)
GATE_CLEAR = 62  # gate via pad edge to S/D contact: 0.31 um = 0.055 um m1 overhang + 0.255 um spacing


def ctr(b):
    return ((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)


class Cell:
    """Accumulates Magic commands for one cell."""

    def __init__(self, name):
        self.name, self.cmds = name, ["snap internal", f"load {name}", "box 0 0 0 0"]

    def use(self, dev, x, y, inst):
        """Place device cell `dev` with its origin at (x, y); return its terminals shifted."""
        self.cmds += [f"box {x} {y} {x} {y}", f"getcell {dev} child 0 0", f"identify {inst}"]
        t = dv.terminals(dev)
        sh = lambda b: (b[0] + x, b[1] + y, b[2] + x, b[3] + y)
        return {k: ([sh(b) for b in v] if k != "bbox" else sh(v)) for k, v in t.items()}

    def rect(self, layer, x1, y1, x2, y2):
        self.cmds += [f"box {min(x1,x2)} {min(y1,y2)} {max(x1,x2)} {max(y1,y2)}", f"paint {layer}"]

    def via(self, kind, x, y):
        """Via with metal pads on both layers. kind: via1 (m1-m2), via2 (m2-m3), via3 (m3-m4)."""
        for layer in (LOWER[kind], UPPER[kind]):
            self.rect(layer, x - PAD_HX, y - PAD_HY, x + PAD_HX, y + PAD_HY)
        h = CUT[kind]
        self.rect(kind, x - h, y - h, x + h, y + h)

    def tap(self, kind, x, y):
        """Body tap: kind 'psub' (p+ substrate tap, NMOS body) or 'nsub' (n+ well tap, PMOS body).

        Diffusion 0.6 um square (its implant then meets the 0.35 um^2 minimum even when
        isolated) around a 0.23 um contact; metal1 pad extends 0.06 um past the contact in y.
        """
        diff, cont = {"psub": ("psubdiff", "psubdiffcont"), "nsub": ("nsubdiff", "nsubdiffcont")}[kind]
        self.rect(diff, x - TAP_H, y - TAP_H, x + TAP_H, y + TAP_H)
        self.rect(cont, x - 23, y - 23, x + 23, y + 23)
        self.rect("metal1", x - 23, y - 35, x + 23, y + 35)

    def tap_row(self, kind, x0, x1, y):
        """Continuous body-tap strip from x0 to x1 (0.6 um tall), contacts every 0.6 um,
        under a metal1 rail. Used where taps would otherwise sit closer than diffusion spacing."""
        diff, cont = {"psub": ("psubdiff", "psubdiffcont"), "nsub": ("nsubdiff", "nsubdiffcont")}[kind]
        self.rect(diff, x0 - TAP_H, y - TAP_H, x1 + TAP_H, y + TAP_H)
        n = max(1, (x1 - x0) // 120 + 1)
        for i in range(n):
            x = x0 + i * 120
            self.rect(cont, x - 23, y - 23, x + 23, y + 23)
        self.rect("metal1", x0 - 35, y - 23, x0 + (n - 1) * 120 + 35, y + 23)

    def poly_gate(self, g, x_to):
        """Extend gate contact `g` sideways in poly to x_to, add a poly contact and via1 there.

        Keeps the gate via away from the S/D columns. Returns the via centre.
        """
        gx, gy = ctr(g)
        # the device's own gate contact metal1 is now unused: grow it (away from the S/D,
        # assuming a bottom contact) to the 0.1444 um^2 minimum area
        self.rect("metal1", g[0] - 11, g[3] - 85, g[2] + 11, g[3])
        self.rect("polysilicon", min(x_to - 37, gx), gy - 28, max(x_to + 37, gx), gy + 28)
        self.rect("polysilicon", x_to - 37, gy - 37, x_to + 37, gy + 37)  # 0.07 um around the contact
        self.rect("polycontact", x_to - 23, gy - 23, x_to + 23, gy + 23)
        self.via("via1", x_to, gy)
        return x_to, gy

    def wire(self, layer, x1, y1, x2, y2, hw=W2):
        """Straight wire between two points (must share x or y)."""
        self.rect(layer, min(x1, x2) - hw, min(y1, y2) - hw, max(x1, x2) + hw, max(y1, y2) + hw)

    def port(self, name, layer, x, y, use="signal"):
        self.cmds += [f"box {x-10} {y-10} {x+10} {y+10}", f"label {name} FreeSans 0.1u -{layer}",
                      "port make", f"port use {use}", "port class bidirectional"]

    def save(self):
        CELLS.mkdir(exist_ok=True)
        self.cmds += ["select top cell", f"save {CELLS}/{self.name}.mag"]
        return self.cmds


def gate_via(c, g, sd, outward):
    """Via1 for a gate contact `g`, pushed outward (+1 up, -1 down) clear of the S/D metal1."""
    gx = ctr(g)[0]
    if outward > 0:
        y = max(sd[3] + GATE_CLEAR + PAD_HY, g[1] + PAD_HY)
    else:
        y = min(sd[1] - GATE_CLEAR - PAD_HY, g[3] - PAD_HY)
    c.via("via1", gx, y)
    return gx, y


def tg(name, ndev, pdev):
    """Transmission gate: a<->b when en=1, en_b=0.

    NMOS at the bottom with a vss rail and substrate taps below it; PMOS above inside an
    n-well extended over a vdd rail with well taps. a/b: vertical metal2 joining the S/D
    columns; en (NMOS gates) leaves downward, en_b (PMOS gates) upward, both on metal2.
    """
    c = Cell(name)
    nb, pb = dv.terminals(ndev)["bbox"], dv.terminals(pdev)["bbox"]
    n = c.use(ndev, 0, 0, "MN")
    ndiff_top = max(b[3] for b in n["sd"]) + 13
    py = ndiff_top + 200 - pb[1]          # 1 um from NMOS diffusion to the PMOS n-well
    p = c.use(pdev, 0, py, "MP")
    xs_all = [ctr(b)[0] for b in n["sd"]]
    # a/b columns
    for side, cols in (("a", range(0, len(n["sd"]), 2)), ("b", range(1, len(n["sd"]), 2))):
        xs = []
        for i in cols:
            (xn, yn), (xp, yp) = ctr(n["sd"][i]), ctr(p["sd"][i])
            c.via("via1", xn, yn); c.via("via1", xp, yp)
            c.wire("metal2", xn, yn, xp, yp)
            xs.append(xn)
        if len(xs) > 1:
            y = (ctr(n["sd"][0])[1] + ctr(p["sd"][0])[1]) // 2 + (100 if side == "a" else -100)  # straps 0.6 um apart
            for x in xs: c.via("via2", x, y)
            c.wire("metal3", xs[0], y, xs[-1], y)
        c.port(side, "metal2", xs[0], (ctr(n["sd"][0])[1] + ctr(p["sd"][0])[1]) // 2)
    # gates
    nsd, psd = n["sd"][0], p["sd"][0]
    gn = [g for g in n["gate"] if ctr(g)[1] < ctr(nsd)[1]]
    gp = [g for g in p["gate"] if ctr(g)[1] > ctr(psd)[1]]
    vn = [gate_via(c, g, nsd, -1) for g in gn]
    vp = [gate_via(c, g, psd, +1) for g in gp]
    y_en, y_enb = vn[0][1], vp[0][1]
    if len(vn) > 1: c.wire("metal2", vn[0][0], y_en, vn[-1][0], y_en)
    if len(vp) > 1: c.wire("metal2", vp[0][0], y_enb, vp[-1][0], y_enb)
    # rails and taps
    x0, x1 = min(xs_all) - 40, max(xs_all) + 40
    y_vss = y_en - PAD_HY - 120
    y_vdd = y_enb + PAD_HY + 120
    c.wire("metal1", x0, y_vss, x1, y_vss, M1HW)
    c.wire("metal1", x0, y_vdd, x1, y_vdd, M1HW)
    c.tap_row("psub", min(xs_all), max(xs_all), y_vss)
    c.tap_row("nsub", min(xs_all), max(xs_all), y_vdd)
    c.rect("nwell", p["bbox"][0], p["bbox"][1], p["bbox"][2], y_vdd + TAP_H + 80)
    # gate leads past the rails (metal2 crosses the metal1 rails)
    c.wire("metal2", vn[0][0], y_en, vn[0][0], y_vss - 100)
    c.wire("metal2", vp[0][0], y_enb, vp[0][0], y_vdd + 100)
    c.port("en", "metal2", vn[0][0], y_vss - 80)
    c.port("en_b", "metal2", vp[0][0], y_vdd + 80)
    c.port("vss", "metal1", x0 + 30, y_vss, "ground")
    c.port("vdd", "metal1", x0 + 30, y_vdd, "power")
    return c.save()


def sf(name):
    """PMOS source follower (body = source, own n-well) with an NMOS switch in its drain.

    Ports: in (PMOS gates, metal2 strap on top), out (sources + well, metal3 strap),
    en (switch gate, metal2), vss (metal1 rail with substrate taps).
    """
    c = Cell(name)
    pb = dv.terminals("p_16_05")["bbox"]
    nb = dv.terminals("n_2_028")["bbox"]
    p = c.use("p_16_05", 0, 0, "MP")
    sd = p["sd"]
    yc = ctr(sd[0])[1]
    src, drn = sd[0::2], sd[1::2]
    # sources -> metal3 strap (via1 + via2 at each source column), drains -> metal2 strap
    ys, yd = yc + 150, yc - 150
    for b in src:
        x = ctr(b)[0]; c.via("via1", x, ys); c.via("via2", x, ys)
    c.wire("metal3", ctr(src[0])[0], ys, ctr(src[-1])[0], ys)
    for b in drn:
        c.via("via1", ctr(b)[0], yd)
    c.wire("metal2", ctr(drn[0])[0], yd, ctr(drn[-1])[0], yd)
    # gates (top contacts) -> metal2 strap
    gv = [gate_via(c, g, sd[0], +1) for g in p["gate"]]
    c.wire("metal2", gv[0][0], gv[0][1], gv[-1][0], gv[-1][1])
    # body taps left of the first source column, joined to it on metal1; well extended over them
    xt = sd[0][0] - TAP_H - 120
    for dy in (-200, 0, 200):
        c.tap("nsub", xt, yc + dy)
    c.wire("metal1", xt, yc - 200, xt, yc + 200, M1HW)
    c.wire("metal1", xt, yc, ctr(sd[0])[0], yc, M1HW)
    c.rect("nwell", xt - TAP_H - 80, pb[1], pb[2], pb[3])
    # NMOS switch below: drain (col 0) up to the PMOS drain strap, source (col 1) down to vss
    ny = pb[1] - 200 - (max(b[3] for b in dv.terminals("n_2_028")["sd"]) + 13)
    n = c.use("n_2_028", ctr(drn[0])[0] - ctr(dv.terminals("n_2_028")["sd"][0])[0], ny, "MN")
    (xd, ydn), (xs_, ysn) = ctr(n["sd"][0]), ctr(n["sd"][1])
    c.via("via1", xd, ydn); c.wire("metal2", xd, ydn, xd, yd)
    gx, gy = c.poly_gate(n["gate"][0], n["bbox"][0] - 200)
    y_vss = min(gy, ysn - 300) - PAD_HY - 200
    c.via("via1", xs_, ysn); c.wire("metal2", xs_, ysn, xs_, y_vss); c.via("via1", xs_, y_vss)
    x0 = min(xt, n["bbox"][0]) - 40; x1 = max(n["bbox"][2], xs_) + 120
    c.wire("metal1", x0, y_vss, x1, y_vss, M1HW)
    c.tap_row("psub", xd - 120, xs_ + 120, y_vss)
    # en: straight down on metal2 from the extended gate's via, past the rail
    xe = gx
    c.wire("metal2", xe, gy, xe, y_vss - 120)
    c.port("en", "metal2", xe, y_vss - 100)
    c.port("vss", "metal1", x0 + 30, y_vss, "ground")
    c.port("in", "metal2", gv[0][0], gv[0][1])
    c.port("out", "metal3", ctr(src[0])[0], ys)
    return c.save()


CELLDEFS = {
    "tg_s": (lambda: tg("tg_s", "n_1_028", "p_2_028"), "tg", {"wn": "1u", "wp": "2u"}),
    "tg_l": (lambda: tg("tg_l", "n_10_028", "p_20_028"), "tg", {"wn": "10u", "wp": "20u"}),
    "sf": (lambda: sf("sf"), "sf_p", {}),
}


def run_magic(tcl_lines, log):
    rc = Path(os.environ["PDK_ROOT"]) / "gf180mcuD/libs.tech/magic/gf180mcuD.magicrc"
    f = CELLS / f"{log}.tcl"
    f.write_text("\n".join(tcl_lines + ["quit -noprompt"]) + "\n")
    p = subprocess.run(["magic", "-dnull", "-noconsole", "-rcfile", str(rc), str(f)],
                       cwd=HERE / "gen", capture_output=True, text=True)
    (CELLS / f"{log}.log").write_text(p.stdout + p.stderr)
    return p.stdout + p.stderr


def check(name):
    """DRC + extract + LVS for cells/<name>.mag against its sim subckt."""
    # DRC on a flattened copy: subcells checked alone report errors (e.g. a gate contact's
    # small metal1) that the parent's via pad fixes; TT's precheck also checks flat layout.
    out = run_magic([f"addpath {CELLS}", f"load {name}", "select top cell",
                     f"flatten {name}_flat", f"load {name}_flat", "select top cell",
                     "drc euclidean on", "drc style drc(full)", "drc check", "drc catchup",
                     "puts \"DRC_COUNT [drc listall count total]\"",
                     "foreach w [drc listall why] { puts \"DRC_WHY $w\" }",
                     f"load {name}", "select top cell",
                     "extract path " + str(CELLS), "extract all", "ext2spice lvs",
                     f"ext2spice -p {CELLS} -o {CELLS}/{name}_ext.spice {name}"], f"{name}_check")
    drc = re.findall(r"DRC_COUNT (.*)", out)
    whys = re.findall(r"DRC_WHY (.*)", out)
    return drc, whys


def lvs(name, subckt, params):
    """netgen LVS of cells/<name>_ext.spice against sim subckt `subckt` with `params`.

    The schematic is the simulated subckt, flattened to PDK devices: devices.spice wrappers
    are replaced by the PDK models with W/L only (areas come from layout).
    """
    sch = CELLS / f"{name}_sch.spice"
    sch.write_text(schematic(subckt, params, name))
    setup = Path(os.environ["PDK_ROOT"]) / "gf180mcuD/libs.tech/netgen/gf180mcuD_setup.tcl"
    tcl = CELLS / f"{name}_lvs.tcl"
    tcl.write_text(f'lvs "{CELLS}/{name}_ext.spice {name}" "{sch} {name}" {setup} {CELLS}/{name}_lvs.out\nquit\n')
    p = subprocess.run(["netgen", "-batch", "source", str(tcl)], capture_output=True, text=True)
    res = re.findall(r"Final result: (.*)", (CELLS / f"{name}_lvs.out").read_text())
    return res[-1] if res else "no result"


def schematic(subckt, params, name):
    """Flatten a sim/cells subckt to nfet_03v3/pfet_03v3 instances, as a subckt named `name`."""
    import itertools
    text = "\n".join((SIM / f).read_text() for f in ("devices.spice", "tg.spice", "dlite_core.spice", "sf.spice", "devs.spice"))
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
        e = {k: v for k, v in defaults.items()}; e.update(env)
        for t in body:
            args = [a for a in t[1:] if "=" not in a]
            kv = dict(a.split("=") for a in t[1:] if "=" in a)
            cell, nets = args[-1], [conn.get(n, prefix + n) for n in args[:-1]]
            if cell in ("nmos3", "pmos3"):
                w, l = ev(kv.get("w", "1u"), e), ev(kv.get("l", "0.28u"), e)
                model = "nfet_03v3" if cell == "nmos3" else "pfet_03v3"
                out.append(f"X{prefix}{t[0]} {' '.join(nets)} {model} w={w} l={l}")
            elif t[0][0] in "Cc":
                continue  # capacitors are drawn as MOM structures, checked separately
            else:
                sub_env = {k: ev(v, e) for k, v in kv.items()}
                flat(cell, dict(zip(defs[cell][0], nets)), sub_env, prefix + t[0] + "_")
    ports = defs[subckt][0]
    flat(subckt, {p: p for p in ports}, params, "")
    return f".subckt {name} {' '.join(ports)}\n" + "\n".join(out) + "\n.ends\n"


if __name__ == "__main__":
    name = sys.argv[1]
    build, _, _ = CELLDEFS[name]
    run_magic([f"addpath {dv.GEN}"] + build(), f"{name}_build")
    drc, whys = check(name)
    print("DRC:", drc)
    for w in whys[:20]: print("  ", w[:200])
    _, subckt, params = CELLDEFS[name]
    print("LVS:", lvs(name, subckt, params))
