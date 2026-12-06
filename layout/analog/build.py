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


def ports(cell):
    """{port: (layer, x, y)} from the labels of cells/<cell>.mag (label centre)."""
    text = (CELLS / f"{cell}.mag").read_text()
    k = dv.mag_scale(text)
    out = {}
    for l in text.splitlines():
        if l.startswith("flabel"):
            t = l.split()
            out[t[-1]] = (t[1], k * (int(t[2]) + int(t[4])) // 2, k * (int(t[3]) + int(t[5])) // 2)
    return out


def cell_bbox(cell):
    """Bounding box of the drawn geometry in cells/<cell>.mag (own rects only, not subcells)."""
    path = CELLS / f"{cell}.mag"
    if not path.exists():
        path = dv.GEN / f"{cell}.mag"
    r = dv.read_rects(path)
    allr = [b for k, v in r.items() if k != "checkpaint" for b in v]
    # include placed subcells: "use <cell> <inst>", "transform a b c d e f", "box ..." lines
    text = path.read_text(); k = dv.mag_scale(text)
    use, tr = None, None
    for l in text.splitlines():
        t = l.split()
        if not t: continue
        if t[0] == "use": use = t[1]
        elif t[0] == "transform" and use:
            tr = [int(v) for v in t[1:7]]
        elif t[0] == "box" and use and tr:
            cb = cell_bbox(use)
            a, b_, c, d, e, f = tr
            pts = [(a * x + b_ * y + c * k, d * x + e * y + f * k) for x in (cb[0], cb[2]) for y in (cb[1], cb[3])]
            allr.append((min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)))
            use, tr = None, None
    return (min(b[0] for b in allr), min(b[1] for b in allr),
            max(b[2] for b in allr), max(b[3] for b in allr))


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

    def sub(self, cell, x, y, inst):
        """Place my own cell cells/<cell>.mag at (x, y); return its ports and bbox shifted."""
        self.cmds += [f"box {x} {y} {x} {y}", f"getcell {cell} child 0 0", f"identify {inst}"]
        pr = {k: (v[0], v[1] + x, v[2] + y) for k, v in ports(cell).items()}
        b = cell_bbox(cell)
        return pr, (b[0] + x, b[1] + y, b[2] + x, b[3] + y)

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
        """Port label on `layer` at (x, y). A patch of the layer is painted under it: Magic only
        makes a port from a label sitting on the cell's own paint, not on a subcell's."""
        hw = M1HW if layer == "metal1" else W2
        self.cmds += [f"box {x-hw} {y-hw} {x+hw} {y+hw}", f"paint {layer}"]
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
    columns. en and en_b both end above the vdd rail (en climbs the left edge), so the cell
    is controlled from its top.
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
    # gate leads, both ending above the vdd rail so a cell is driven from its top edge:
    # en_b straight up; en sideways under the NMOS, then up the left edge (metal2 crosses
    # the metal1 rails)
    x_l = xs_all[0] - PAD_HX - 56 - W2 - 40     # 0.28 um + margin left of the a-column pads
    y_top = y_vdd + 100
    c.wire("metal2", vn[0][0], y_en, x_l, y_en)
    c.wire("metal2", x_l, y_en, x_l, y_top)
    c.wire("metal2", vp[0][0], y_enb, vp[0][0], y_top)
    c.port("en", "metal2", x_l, y_top - 20)
    c.port("en_b", "metal2", vp[0][0], y_top - 20)
    c.port("vss", "metal1", x0 + 30, y_vss, "ground")
    c.port("vdd", "metal1", x0 + 30, y_vdd, "power")
    return c.save()


def nsw(name):
    """NMOS-only switch a<->b (gate en), with a vss rail and substrate taps below.

    Same construction as the NMOS half of tg(): a/b are vertical metal2 lines from the S/D
    columns up to a common height, and en leaves under the device and climbs the left
    edge so the cell is controlled from its top. Ports: a, b, en, vss.
    """
    c = Cell(name)
    ndev = "n_1_028"
    n = c.use(ndev, 0, 0, "MN")
    sd = n["sd"]; xs_all = [ctr(b)[0] for b in sd]
    y_line = ctr(sd[0])[1] + 652                  # lines as tall as in tg_s, for routing alike
    for side, i in (("a", 0), ("b", 1)):
        x, y = ctr(sd[i])
        c.via("via1", x, y); c.wire("metal2", x, y, x, y_line)
        c.port(side, "metal2", x, (y + y_line) // 2)
    gx, gy = gate_via(c, n["gate"][0], sd[0], -1)
    y_vss = gy - PAD_HY - 120
    c.wire("metal1", min(xs_all) - 40, y_vss, max(xs_all) + 40, y_vss, M1HW)
    c.tap_row("psub", min(xs_all), max(xs_all), y_vss)
    x_l = xs_all[0] - PAD_HX - 56 - W2 - 40
    y_top = y_line + 400
    c.wire("metal2", gx, gy, x_l, gy); c.wire("metal2", x_l, gy, x_l, y_top)
    c.port("en", "metal2", x_l, y_top - 20)
    c.port("vss", "metal1", min(xs_all), y_vss, "ground")
    return c.save()


def sf(name):
    """PMOS source follower (body = source, own n-well) with an NMOS switch in its drain.

    Ports: in (PMOS gates, metal2 strap on top), out (sources + well, metal3 strap),
    en (switch gate, metal2, ending above the gate strap), vss (metal1 rail with taps).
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
    xt = sd[0][0] - TAP_H - 200
    for dy in (-200, 0, 200):
        c.tap("nsub", xt, yc + dy)
    c.wire("metal1", xt, yc - 200, xt, yc + 200, M1HW)
    c.wire("metal1", xt, yc, ctr(sd[0])[0], yc, M1HW)
    c.rect("nwell", xt - TAP_H - 150, pb[1], pb[2], pb[3])   # 0.75 um past the taps (see dut: NP.1)
    # NMOS switch below: drain (col 0) up to the PMOS drain strap, source (col 1) down to vss
    ny = pb[1] - 200 - (max(b[3] for b in dv.terminals("n_2_028")["sd"]) + 13)
    n = c.use("n_2_028", ctr(drn[0])[0] - ctr(dv.terminals("n_2_028")["sd"][0])[0], ny, "MN")
    (xd, ydn), (xs_, ysn) = ctr(n["sd"][0]), ctr(n["sd"][1])
    c.via("via1", xd, ydn); c.wire("metal2", xd, ydn, xd, yd)
    # gate extended in poly far enough left that its metal2 lead can rise past the PMOS
    left_m2 = min(ctr(src[0])[0], gv[0][0]) - PAD_HX
    gx, gy = c.poly_gate(n["gate"][0], min(n["bbox"][0] - 200, left_m2 - 56 - W2 - 20))
    y_vss = min(gy, ysn - 300) - PAD_HY - 200
    c.via("via1", xs_, ysn); c.wire("metal2", xs_, ysn, xs_, y_vss); c.via("via1", xs_, y_vss)
    x0 = min(xt, n["bbox"][0]) - 40; x1 = max(n["bbox"][2], xs_) + 120
    c.wire("metal1", x0, y_vss, x1, y_vss, M1HW)
    c.tap_row("psub", xd - 120, xs_ + 120, y_vss)
    # en: up the left side on metal2 from the extended gate's via to above the PMOS gate
    # strap, so the cell is controlled from its top; it must clear the PMOS metal2 (source
    # via pads on column 0, gate strap)
    xe = gx
    assert xe + W2 + 56 <= left_m2, "en lead too close to the PMOS metal2"
    y_top = max(v[1] for v in gv) + PAD_HY + 150
    c.wire("metal2", xe, gy, xe, y_top)
    c.port("en", "metal2", xe, y_top - 20)
    c.port("vss", "metal1", x0 + 30, y_vss, "ground")
    c.port("in", "metal2", gv[0][0], gv[0][1])
    c.port("out", "metal3", ctr(src[0])[0], ys)
    return c.save()


def dut(name, dev, kind):
    """Kelvin test device: force switch (tg_l) and sense switch (tg_s) to a diode-connected
    device. Ports: force, sense, node (device drain/gate), en, en_b, vdd, vss.

    kind 'n': NMOS, source to vss; 'p': PMOS in its own well, source and body to vdd;
    'q': vertical PNP (emitter = node, base and collector to vss); 'r': poly resistor from
    node to vss.
    """
    c = Cell(name)
    pl, bl = c.sub("tg_l", 0, 0, "XF")
    ps0 = ports("tg_s"); bs0 = cell_bbox("tg_s")
    dy = pl["vss"][2] - ps0["vss"][2]                      # align the vss rails
    xs = bl[2] - bs0[0] + 300
    ps, bs = c.sub("tg_s", xs, dy, "XS")
    y_vss = pl["vss"][2]
    # node bus on metal3 at the height of tg_l's own b-finger strap (same net, mid - 100);
    # tg_s's b line spans that height once the vss rails are aligned
    y_node = pl["b"][2] - 100
    xb_l, xb_s = pl["b"][1], ps["b"][1]
    for x in (xb_l, xb_s): c.via("via2", x, y_node)
    # device right of tg_s
    t = dv.terminals(dev); db = t["bbox"]
    xd0 = bs[2] + 400 - db[0]
    if kind in "np":
        drain0 = t["sd"][0]
        yd0 = y_node - ctr(drain0)[1]                      # drain contact centred on the node bus,
        yd0 = max(yd0, y_vss + TAP_H + 200 - db[1])        # but 1 um clear of the vss tap strip
        assert drain0[1] + yd0 <= y_node <= drain0[3] + yd0, "node bus outside the drain contact"
        d = c.use(dev, xd0, yd0, "XM")
        xdr, ydr = ctr(d["sd"][0]); xso, yso = ctr(d["sd"][1])
        c.via("via1", xdr, y_node); c.via("via2", xdr, y_node)
        c.wire("metal3", xb_l, y_node, xdr, y_node)
        # gate -> drain: poly out to the left of the drain column, then metal1 to the drain
        g = d["gate"][0]
        xg = d["sd"][0][0] - 180
        gx, gy = ctr(g)
        c.rect("polysilicon", xg - 37, gy - 28, gx, gy + 28)
        c.rect("polysilicon", xg - 37, gy - 37, xg + 37, gy + 37)
        c.rect("polycontact", xg - 23, gy - 23, xg + 23, gy + 23)
        c.rect("metal1", xg - 34, gy - 34, xg + 34, gy + 34)
        c.wire("metal1", xg, gy, xg, ydr, M1HW)
        c.wire("metal1", xg, ydr, xdr, ydr, M1HW)
        # the device's own gate-contact metal1 is otherwise unused: grow it away from the
        # device to the 0.1444 um^2 minimum area
        if ctr(g)[1] > ydr:
            c.rect("metal1", g[0] - 11, g[1], g[2] + 11, g[1] + 85)
        else:
            c.rect("metal1", g[0] - 11, g[3] - 85, g[2] + 11, g[3])
        xnode = xdr
    elif kind == "q":
        # vertical PNP, emitter = node; above the tap strip; base and collector rings to vss
        yq0 = y_vss + TAP_H + 200 - db[1]
        d = c.use(dev, xd0, yq0, "XQ")
        lab = dv.labels(dev)
        ex, ey = lab["E"][0][0] + xd0, lab["E"][0][1] + yq0
        c.wire("metal3", xb_l, y_node, ex, y_node)
        # rise to the emitter on metal2: a metal3 riser would cross the Kelvin block's
        # metal3 FORCE/SENSE buses
        c.via("via2", ex, y_node)
        c.wire("metal2", ex, y_node, ex, ey)
        c.via("via1", ex, ey)
        bx = min(p[0] for p in lab["B"]) + xd0          # left base contact column
        cx = min(p[0] for p in lab["C"]) + xd0          # left collector contact column
        c.wire("metal1", cx, ey, bx, ey, M1HW)            # base ring -> collector ring
        cy_bot = min(p[1] for p in lab["C"]) + yq0
        c.wire("metal1", ex, cy_bot, ex, y_vss, M1HW)     # collector ring -> vss rail
        xnode = ex
        xso, yso = ex, cy_bot
    else:
        # poly resistor: bottom contact = node (on the node bus), top contact to vss on metal2
        pc = sorted(dv.rects(dev)["polycontact"], key=lambda b: b[1])
        yr0 = y_node - ctr(pc[0])[1]
        assert db[1] + yr0 >= y_vss + TAP_H + 100, "resistor runs into the tap strip"
        d = c.use(dev, xd0, yr0, "XR")
        (xb_, yb_), (xt_, yt_) = ctr(pc[0]), ctr(pc[1])
        xb_ += xd0; yb_ += yr0; xt_ += xd0; yt_ += yr0
        c.wire("metal3", xb_l, y_node, xb_, y_node)
        c.via("via2", xb_, yb_); c.via("via1", xb_, yb_)
        xr_out = d["bbox"][2] + 200
        c.via("via1", xt_, yt_); c.wire("metal2", xt_, yt_, xr_out, yt_)
        c.wire("metal2", xr_out, yt_, xr_out, y_vss); c.via("via1", xr_out, y_vss)
        xnode = xb_
        xso, yso = xr_out, y_vss
    # supplies
    x_end = max(d["bbox"][2], xso) + 200
    # vss tap strips only where the TG cells have none (their own strips already hold contacts)
    c.tap_row("psub", bl[2] + 120, bs[0] - 120, y_vss)
    c.tap_row("psub", bs[2] + 120, x_end - 60, y_vss)
    c.wire("metal1", bl[0], y_vss, x_end, y_vss, M1HW)
    y_vdd_l, y_vdd_s = pl["vdd"][2], ps["vdd"][2]
    xj = bl[2] + 150                                       # vdd jumper in the gap
    c.wire("metal1", pl["vdd"][1], y_vdd_l, xj, y_vdd_l, M1HW)
    c.wire("metal1", xj, y_vdd_l, xj, y_vdd_s, M1HW)
    c.wire("metal1", xj, y_vdd_s, ps["vdd"][1], y_vdd_s, M1HW)
    if kind == "n":
        c.wire("metal1", xso, yso, xso, y_vss, M1HW)       # source down to vss
    elif kind == "p":
        y_top = max(y_vdd_l, yso + 400)
        c.wire("metal1", xso, yso, xso, y_top, M1HW)       # source up to vdd
        c.wire("metal1", xj, y_vdd_l, xj, y_top, M1HW)
        c.wire("metal1", xj, y_top, xso, y_top, M1HW)
        xtap = xso + 300                                   # well tap, joined to the source
        c.tap("nsub", xtap, yso)
        c.wire("metal1", xso, yso, xtap, yso, M1HW)
        # well edge 0.75 um past the tap: within 0.43 um, Magic's GDS output gives only part of
        # the tap the wider "short tap" implant, leaving n+ slivers under 0.4 um (NP.1)
        c.rect("nwell", d["bbox"][0] - 80, d["bbox"][1] - 80, xtap + TAP_H + 150, d["bbox"][3] + 80)
    # en / en_b: both pairs of leads end at the switches' tops; join them on metal3 above
    # the cell, en first and en_b 1 um higher (metal3 crosses the other pair's metal2 leads)
    y_en = max(pl["en"][2], ps["en"][2]) + 120
    for k, y in (("en", y_en), ("en_b", y_en + 200)):
        (_, x1, y1), (_, x2, y2) = pl[k], ps[k]
        c.wire("metal2", x1, y1, x1, y); c.wire("metal2", x2, y2, x2, y)
        c.via("via2", x1, y); c.via("via2", x2, y)
        c.wire("metal3", x1, y, x2, y)
        c.port(k, "metal3", (x1 + x2) // 2, y)
    c.port("force", "metal2", pl["a"][1], pl["a"][2])
    c.port("sense", "metal2", ps["a"][1], ps["a"][2])
    c.port("node", "metal3", (xb_s + xnode) // 2, y_node)
    c.port("vss", "metal1", bl[0] + 30, y_vss, "ground")
    c.port("vdd", "metal1", xj, (y_vdd_l + y_vdd_s) // 2, "power")
    return c.save()


MOM_LAYERS = ("metal1", "metal2", "metal3", "metal4")
FING_W, FING_S = 56, 56     # 0.28 um fingers at 0.28 um spacing on every layer
BUS_W = 120                 # 0.6 um buses
TIP_GAP = 80                # 0.4 um from a finger tip to the opposite bus


def mom(name, nfing, length_um):
    """MOM capacitor: nfing interdigitated vertical fingers of length_um on metal1-metal4.

    Plate A (the signal plate): top bus and the fingers hanging from it, so it faces the
    switch row above; plate B (to vss): bottom bus and its fingers, including both outermost
    fingers, so neighbouring capacitors face each other with grounded fingers (no A-to-A
    coupling between separate units). Same pattern on all four layers; buses joined by via
    arrays. Ports: A and B on metal4 at the bus centres.
    """
    c = Cell(name)
    pitch = FING_W + FING_S
    width = nfing * pitch - FING_S
    L = int(length_um * 200)
    y_b0, y_b1 = 0, BUS_W                         # bottom bus (B)
    y_t0, y_t1 = BUS_W + L + TIP_GAP, 2 * BUS_W + L + TIP_GAP   # top bus (A)
    for layer in MOM_LAYERS:
        c.rect(layer, 0, y_b0, width, y_b1)
        c.rect(layer, 0, y_t0, width, y_t1)
        for i in range(nfing):
            x = i * pitch
            if i % 2 == 1:   # A finger, from the top bus down
                c.rect(layer, x, y_b1 + TIP_GAP, x + FING_W, y_t0)
            else:            # B (ground) finger, from the bottom bus up; B is outermost
                c.rect(layer, x, y_b1, x + FING_W, y_t0 - TIP_GAP)
    # via arrays joining the four bus layers, every 1.12 um along each bus
    for yc in ((y_b0 + y_b1) // 2, (y_t0 + y_t1) // 2):
        for x in range(60, width - 60, 224):
            for v, h in (("via1", 26), ("via2", 28), ("via3", 28)):
                c.rect(v, x - h, yc - h, x + h, yc + h)
    c.port("A", "metal4", width // 2, (y_t0 + y_t1) // 2)
    c.port("B", "metal4", width // 2, (y_b0 + y_b1) // 2)
    return c.save()


MOM_UNIT = ("mom_u", 27, 20.0)   # odd finger count: starts and ends with a B (ground) finger


def mom_array(name, n):
    """n unit capacitors side by side in parallel; buses joined on all four layers.

    Units face each other with B (ground) fingers, so joining adds no A-B coupling and the
    capacitance ratio between arrays is the unit count.
    """
    c = Cell(name)
    unit, nfing, L = MOM_UNIT
    pitch = FING_W + FING_S
    width = nfing * pitch - FING_S
    Lu = int(L * 200)
    y_t0, y_t1 = BUS_W + Lu + TIP_GAP, 2 * BUS_W + Lu + TIP_GAP
    step = width + FING_S
    for i in range(n):
        c.sub(unit, i * step, 0, f"XU{i}")
        if i:
            for layer in MOM_LAYERS:
                c.rect(layer, i * step - FING_S, 0, i * step, BUS_W)
                c.rect(layer, i * step - FING_S, y_t0, i * step, y_t1)
    total = n * step - FING_S
    c.port("A", "metal4", total // 2, (y_t0 + y_t1) // 2)
    c.port("B", "metal4", total // 2, BUS_W // 2)
    return c.save()


MOM_CELL = {1: "mom_u", 2: "mom_x2", 4: "mom_x4"}


def moscap(name, dev):
    """MOS capacitor with the MOM unit's interface: NMOS `dev` with its gate as the signal
    plate A on a metal3 bus along the cell's top edge, and source, drain and a p+ substrate
    tap row as B on a metal4 bus along the bottom edge (via stacks from the tap rail), so
    dlite() can use it in place of a MOM cell.
    """
    c = Cell(name)
    d = c.use(dev, 0, 0, "XM")
    db = d["bbox"]
    X0, X1 = db[0] - 90, db[2] + 90
    # A: gate contact -> via1/via2 -> metal3 top bus
    gx, gy = gate_via(c, d["gate"][0], d["sd"][0], +1)
    c.via("via2", gx, gy)
    c.rect("metal3", X0, gy - 60, X1, gy + 60)
    # B: tap row below the device (its p+ implant clear of the device's n+), S/D down to it
    y_tap = db[1] - 130
    c.tap_row("psub", X0 + 100, X1 - 100, y_tap)
    for sd in d["sd"]:
        xs, _ = ctr(sd)
        c.wire("metal1", xs, sd[1] + 20, xs, y_tap, M1HW)
    c.rect("metal4", X0, y_tap - 60, X1, y_tap + 60)
    for x in (X0 + 340, (X0 + X1) // 2, X1 - 340):
        for v in ("via1", "via2", "via3"):
            c.via(v, x, y_tap)
    c.port("A", "metal3", (X0 + X1) // 2, gy)
    c.port("B", "metal4", X0 + 200, y_tap)
    return c.save()


def inv_d(name, nd="n_1_028i", pd="p_2_028i"):
    """Detector inverter (sim inv_c; default NMOS 1/0.28, PMOS 2/0.28 um): one column like a
    roc stage. NMOS above the vss tap rail, PMOS under the vdd tap rail, gate contacts facing
    (0.49 um apart, whatever the device heights) and joined on metal1 with a jog left to the
    input via; drains joined on metal2.
    Ports: a (input: via1 / metal2 pad), y (output: metal2, PMOS drain), vdd, vss.
    """
    c = Cell(name)
    tn, tp = dv.terminals(nd), dv.terminals(pd)
    nb, pb = tn["bbox"], tp["bbox"]
    nbot = TAP_H + 200
    gny = nbot - nb[1] + ctr(tn["gate"][0])[1]
    ptop = gny + 490 + pb[3] - ctr(tp["gate"][0])[1]
    y_in = gny + 246
    y_vdd = ptop + 200 + TAP_H
    n = c.use(nd, 0, nbot - nb[1], "XN"); p = c.use(pd, 0, ptop - pb[3], "XP")
    (gnx, gny), (gpx, gpy) = ctr(n["gate"][0]), ctr(p["gate"][0])
    c.wire("metal1", 0, gny, 0, gpy, M1HW)
    c.wire("metal1", -120, y_in, 0, y_in, M1HW)
    c.via("via1", -120, y_in)
    xs_n, ys_n = ctr(n["sd"][0]); xd_n, yd_n = ctr(n["sd"][1])
    xs_p, ys_p = ctr(p["sd"][0]); xd_p, yd_p = ctr(p["sd"][1])
    c.wire("metal1", xs_n, ys_n, xs_n, 0, M1HW)
    c.wire("metal1", xs_p, ys_p, xs_p, y_vdd, M1HW)
    c.via("via1", xd_n, yd_n); c.via("via1", xd_p, yd_p)
    c.wire("metal2", xd_n, yd_n, xd_p, yd_p)
    x0, x1 = -300, 300
    c.tap_row("psub", x0, x1, 0)
    c.tap_row("nsub", x0, x1, y_vdd)
    c.rect("nwell", x0 - TAP_H - 150, ptop - (pb[3] - pb[1]) - 20, x1 + TAP_H + 150, y_vdd + TAP_H + 150)
    c.port("a", "metal2", -120, y_in)
    c.port("y", "metal2", xd_p, yd_p)
    c.port("vdd", "metal1", x0 + 60, y_vdd, "power")
    c.port("vss", "metal1", x0 + 60, 0, "ground")
    return c.save()


def isnk(name):
    """Constant-current sink (sim isnk): reference PMOS MP (0.3/10 um, gate run_b) into the
    diode M1 (2/4 um), mirrored by M2 (1/4 um, drain = out); MR (1/0.28 um, gate run_b)
    grounds the mirror gate b while off.

    NMOS row (MR, M1, M2) on a vss tap rail, MP above under a vdd tap rail in its n-well.
    Metal3 inside: b at y_b (MR and M1 drains, both mirror gates, MP drain), run_b at y_r
    (MR and MP gates). out and run_b leave on metal2 to the top edge.
    Ports: out, run_b (metal2, top), vdd, vss.
    """
    c = Cell(name)
    nbot = TAP_H + 200
    devs = [("MR", "n_1_028i"), ("M1", "n_2_4"), ("M2", "n_1_4")]
    x, D = 0, {}
    for i, (inst, dev) in enumerate(devs):
        b = dv.terminals(dev)["bbox"]
        if i:
            x += -b[0] + 400
        D[inst] = c.use(dev, x, nbot - b[1], "X" + inst)
        x += b[2]
    x_r = x
    y_b, y_r = 1150, 1450
    # sources down to the vss rail: MR's right S/D, M1's and M2's left
    for inst, i in (("MR", 1), ("M1", 0), ("M2", 0)):
        xs, ys = ctr(D[inst]["sd"][i])
        c.wire("metal1", xs, ys, xs, 0, M1HW)
    # b: MR drain (jog left on metal1), M1 drain, M1 and M2 gates -> metal2 up to y_b
    xd, yd = ctr(D["MR"]["sd"][0])
    x_mrd = xd - 220
    c.wire("metal1", xd, yd, x_mrd, yd, M1HW); c.via("via1", x_mrd, yd)
    c.wire("metal2", x_mrd, yd, x_mrd, y_b)
    xs_b = [x_mrd]
    xd, yd = ctr(D["M1"]["sd"][1]); c.via("via1", xd, yd); c.wire("metal2", xd, yd, xd, y_b); xs_b.append(xd)
    for inst in ("M1", "M2"):
        gx, gy = gate_via(c, D[inst]["gate"][0], D[inst]["sd"][0], +1)
        c.wire("metal2", gx, gy, gx, y_b); xs_b.append(gx)
    # MR gate -> metal2 up to y_r and on to the top edge (run_b)
    gx_r, gy_r = gate_via(c, D["MR"]["gate"][0], D["MR"]["sd"][0], +1)
    # MP: gate via 0.35 um above y_r, drain via above its contact (clear of the gate strip)
    tp = dv.terminals("p_03_10"); pb = tp["bbox"]
    x_p = 1150                     # its drain via clear of M2's gate via on the b line
    g0 = tp["gate"][0]; sd0 = tp["sd"][0]
    off = min(sd0[1] - GATE_CLEAR - PAD_HY, g0[3] - PAD_HY)      # gate_via y relative to the origin
    y_p = y_r + 350 - off
    P = c.use("p_03_10", x_p, y_p, "XMP")
    _, gyp = gate_via(c, P["gate"][0], P["sd"][0], -1)
    gxp = x_p
    c.wire("metal2", gxp, gyp, gxp, y_r); c.via("via2", gxp, y_r)
    xpd, ypd = ctr(P["sd"][1])
    c.wire("metal1", xpd, ypd, xpd, ypd + 160, M1HW); c.via("via1", xpd, ypd + 160)
    c.wire("metal2", xpd, ypd + 160, xpd, y_b); xs_b.append(xpd)
    for xb in xs_b:
        c.via("via2", xb, y_b)
    c.wire("metal3", min(xs_b), y_b, max(xs_b), y_b)
    # rails, taps, well
    x0, x1 = x_mrd - 100, x_r
    y_vdd = y_p + pb[3] + 200 + TAP_H
    xps, yps = ctr(P["sd"][0])
    c.wire("metal1", xps, yps, xps, y_vdd, M1HW)
    c.tap_row("psub", x0, x1, 0)
    c.tap_row("nsub", x0, x1, y_vdd)
    c.rect("nwell", x0 - TAP_H - 150, y_p + pb[1] - 150, x1 + TAP_H + 150, y_vdd + TAP_H + 150)
    y_top = y_vdd + 200
    c.via("via2", gx_r, y_r); c.wire("metal3", gx_r, y_r, gxp, y_r)
    c.wire("metal2", gx_r, gy_r, gx_r, y_top)
    xo, yo = ctr(D["M2"]["sd"][1]); c.via("via1", xo, yo); c.wire("metal2", xo, yo, xo, y_top)
    c.port("run_b", "metal2", gx_r, y_top - 20)
    c.port("out", "metal2", xo, y_top - 20)
    c.port("vdd", "metal1", x0 + 60, y_vdd, "power")
    c.port("vss", "metal1", x0 + 60, 0, "ground")
    return c.save()


def sa(name):
    """StrongARM comparator (sim sa_comp) as a mirror-symmetric two-row channel cell.

    NMOS row on the vss tap rail (gate contacts up), PMOS row under the vdd tap rail (gate
    contacts down), one metal3 track per net in the channel between them. The left half
    is mirrored about x = 0 for the right half, with nets renamed (dn <-> dp, outn <->
    outp, inp <-> inn, qn <-> qp) and gate jogs pointing outward; the tail is two 2 um
    halves with their drains facing the centre. Pairs share one track (left segment /
    right segment). The cross-coupled outputs use two adjacent tracks between vss shields,
    with clk below the lower shield, so the tail's clk stubs stop short of the crossover: track A holds each output's own side (outn left, outp right),
    track B its gate side (outp left, outn right), and the two swap at the centre between
    A and B only, outn on a metal4 jumper and outp on a metal2 one, so every stub of either
    output crosses the same tracks. clk runs the full, symmetric width. (A
    translated first version with outn and outp on separate full-width tracks had a
    systematic offset of 5-10 mV post-layout; with clk between the output tracks, 0.04 fF
    more clk coupling on the metal2 jumper's net still gave 1-2 mV.) Every terminal not on a rail reaches
    its track on its own metal2 stub; PMOS columns keep their stubs 0.7 um from every NMOS
    stub. (A translated, unmirrored first version had 1 fF more on outp than outn and an
    offset beyond 5 mV post-layout.)
    Ports: inp, inn (metal3, on their tracks), clk, qp, qn (metal3, track ends outside the
    rows), vdd, vss.
    """
    c = Cell(name)
    JOG, SEP = 240, 140      # SEP: two 0.38 um via pads on one track still 0.32 um apart
    MIR = {"dn": "dp", "dp": "dn", "outn": "outp", "outp": "outn", "inp": "inn", "inn": "inp",
           "qn": "qp", "qp": "qn"}
    mir = lambda n: MIR.get(n, n)
    # left half: (instance, device, x, left S/D net, right S/D net, gate net); right S/D faces x = 0
    NL = [("TL", "n_2_028i", -250, "vss", "tail", "clk"), ("IP", "n_4_05s", -750, "dn", "tail", "inp"),
          ("LN1", "n_2_028i", -1250, "outn", "dn", "outp"), ("BNn", "n_2_028i", -1750, "qn", "vss", "outn")]
    PL = [("LP1", "p_2_028i", "vdd", "outn", "outp"), ("R1", "p_1_028i", "vdd", "outn", "clk"),
          ("R3", "p_1_028i", "vdd", "dn", "clk"), ("BNp", "p_4_028i", "vdd", "qn", "outn")]
    # track rows, bottom to top; split nets share a row
    ROWS = [("tail",), ("inp", "inn"), ("dn", "dp"), ("clk",), ("sh1",), ("A",), ("B",), ("sh2",), ("qn", "qp")]
    CX = 100                                     # half-width of the outn / outp crossover
    nbot = TAP_H + 200
    stubs = []                                   # (net, x, y_terminal)
    devs = []

    def place(inst, dev, x, ln, rn, gn, side, y0):
        """Device at x; side -1 = left half (gate jog left), +1 = right half (jog right)."""
        d = c.use(dev, x, y0, "X" + inst)
        devs.append(d)
        for net, sd in ((ln, d["sd"][0]), (rn, d["sd"][1])):
            xs, ys = ctr(sd)
            if net in ("vss", "vdd"):
                stubs.append(("_" + net, xs, ys))
            else:
                c.via("via1", xs, ys); stubs.append((net, xs, ys))
        gx, gy = ctr(d["gate"][0])
        xj = gx + side * JOG
        c.wire("metal1", min(gx, xj), gy, max(gx, xj), gy, M1HW); c.via("via1", xj, gy)
        stubs.append((gn, xj, gy))
        return d

    # NMOS row, both halves
    nmos = []
    for inst, dev, x, ln, rn, gn in NL:
        y0 = nbot - dv.terminals(dev)["bbox"][1]
        nmos.append(place(inst + "l", dev, x, ln, rn, gn, -1, y0))
        nmos.append(place(inst + "r", dev, -x, mir(rn), mir(ln), mir(gn), +1, y0))
    n_top = max(max(ctr(d["gate"][0])[1] for d in nmos), max(d["bbox"][3] for d in nmos))
    y_tr0 = n_top + 200
    track = {}
    for k, row in enumerate(ROWS):
        for n in row:
            track[n] = y_tr0 + k * 136

    def trk(n, x):
        """Track row of net n at x: the outputs take A on their own side, B on the other."""
        if n in ("outn", "outp"):
            return "A" if (n == "outn") == (x < 0) else "B"
        return n
    y_pbot = y_tr0 + len(ROWS) * 136 + 60
    nst = [x for n, x, _ in stubs if not n.startswith("_")]
    # PMOS row: left half placed outward from the centre, then mirrored
    pmos, x = [], -250 + 500
    for inst, dev, ln, rn, gn in PL:
        x -= 500
        while True:
            cand = (x + 80, x - JOG, -x - 80, -x + JOG)     # its stubs and its mirror's
            if (all(abs(cx - nx) >= SEP for cx in cand for nx in nst)
                    and all(abs(cx) >= CX + SEP for cx in cand)):  # clear of the crossover
                break
            x -= 10
        y0 = y_pbot - dv.terminals(dev)["bbox"][1]
        pmos.append(place(inst + "l", dev, x, ln, rn, gn, -1, y0))
        pmos.append(place(inst + "r", dev, -x, mir(rn), mir(ln), mir(gn), +1, y0))
    p_top = max(d["bbox"][3] for d in pmos)
    y_vdd = p_top + 200 + TAP_H
    # rails: sources straight to their rail on metal1
    for n, xs, ys in stubs:
        if n == "_vss":
            c.wire("metal1", xs, ys, xs, 0, M1HW)
        elif n == "_vdd":
            c.wire("metal1", xs, ys, xs, y_vdd, M1HW)
    sig = [(n, xs, ys) for n, xs, ys in stubs if not n.startswith("_")]
    span = {}
    for n, xs, ys in sig:
        key = (n, trk(n, xs))
        y = track[key[1]]
        c.wire("metal2", xs, ys, xs, y); c.via("via2", xs, y)
        lo, hi = span.get(key, (xs, xs)); span[key] = (min(lo, xs), max(hi, xs))
    # output segments reach the crossover; outn swaps A -> B on metal4, outp on metal2
    for key, xe in ((("outn", "A"), -CX), (("outn", "B"), CX), (("outp", "A"), CX), (("outp", "B"), -CX)):
        lo, hi = span[key]; span[key] = (min(lo, xe), max(hi, xe))
    yA, yB = track["A"], track["B"]
    c.via("via3", -CX, yA); c.wire("metal4", -CX, yA, -CX, yB); c.wire("metal4", -CX, yB, CX, yB); c.via("via3", CX, yB)
    c.via("via2", CX, yA); c.wire("metal2", CX, yA, CX, yB); c.wire("metal2", CX, yB, -CX, yB); c.via("via2", -CX, yB)
    xm = max(max(abs(d["bbox"][0]), abs(d["bbox"][2])) for d in nmos + pmos)
    X_SH, X_Q, X_CLK = xm + 300, xm + 600, xm + 900
    # shields: full width, tied down to the vss tap rail at both ends
    for sh in ("sh1", "sh2"):
        c.wire("metal3", -X_SH, track[sh], X_SH, track[sh])
        for xe in (-X_SH, X_SH):
            c.via("via2", xe, track[sh]); c.wire("metal2", xe, 0, xe, track[sh]); c.via("via1", xe, 0)
    ext = {"qn": -X_Q, "qp": X_Q, "clk": X_CLK}
    for (n, row), (lo, hi) in span.items():
        if n in ext:
            lo, hi = min(lo, ext[n]), max(hi, ext[n])
        if n == "clk":                           # symmetric: as far left as the port is right
            lo, hi = -X_CLK, X_CLK
        c.wire("metal3", lo, track[row], hi, track[row])
    x0, x1 = -X_CLK - 200, X_CLK + 200
    c.tap_row("psub", x0, x1, 0)
    c.tap_row("nsub", x0, x1, y_vdd)
    c.rect("nwell", x0 - TAP_H - 150, y_pbot - 20, x1 + TAP_H + 150, y_vdd + TAP_H + 150)
    gate_x = {n: xs for n, xs, ys in sig if n in ("inp", "inn")}
    c.port("inp", "metal3", gate_x["inp"], track["inp"])
    c.port("inn", "metal3", gate_x["inn"], track["inn"])
    for n, xp in ext.items():
        c.port(n, "metal3", xp, track[n])
    c.port("vdd", "metal1", x0 + 60, y_vdd, "power")
    c.port("vss", "metal1", x0 + 60, 0, "ground")
    return c.save()


def roc(name):
    """Custom-transistor ring oscillator (sim ro_c): NAND2 enable stage, 30 inverters and a
    two-inverter output buffer, one 2 um column per gate in a single row.

    Each column: NMOS at the bottom (source down to the vss rail), PMOS at the top (source
    up to the vdd rail); the gate contacts face each other and are joined on metal1, with a
    metal1 jog left to the column's input via at y_mid; the drains are joined on metal2
    (the column's output). Stage outputs run right on metal2 at y_mid to the next input; a
    metal3 line at y_mid closes the ring (s30 back to the NAND). The NAND is two columns,
    B (enable) then A (ring input), NMOS in series (B to vss), PMOS in parallel.
    Ports: en (metal2, column B's input), out (metal2, buffer output), vdd, vss.
    """
    c = Cell(name)
    P = 400                                     # column pitch (2 um)
    cols = ([("B", "n_1_028i", "p_2_028i"), ("A", "n_1_028i", "p_2_028i")]
            + [("I", "n_1_028i", "p_2_028i")] * 31 + [("I", "n_2_028i", "p_4_028i")])
    nbot = TAP_H + 200                          # NMOS bbox bottoms, 1 um above the tap strip
    ptop = nbot + 1900                          # PMOS bbox tops
    y_mid = nbot + 720                          # between the tallest NMOS and PMOS gate contacts
    y_vdd = ptop + 200 + TAP_H
    xs = [i * P for i in range(len(cols))]
    n_, p_ = [], []
    for i, ((kind, nd, pd), x) in enumerate(zip(cols, xs)):
        nb, pb = dv.terminals(nd)["bbox"], dv.terminals(pd)["bbox"]
        n = c.use(nd, x, nbot - nb[1], f"XN{i}"); p = c.use(pd, x, ptop - pb[3], f"XP{i}")
        n_.append(n); p_.append(p)
        (gnx, gny), (gpx, gpy) = ctr(n["gate"][0]), ctr(p["gate"][0])
        c.wire("metal1", x, gny, x, gpy, M1HW)            # gates joined
        c.wire("metal1", x - 120, y_mid, x, y_mid, M1HW)  # jog to the input via
        c.via("via1", x - 120, y_mid)
        xs_n, ys_n = ctr(n["sd"][0]); xd_n, yd_n = ctr(n["sd"][1])
        xs_p, ys_p = ctr(p["sd"][0]); xd_p, yd_p = ctr(p["sd"][1])
        c.wire("metal1", xs_p, ys_p, xs_p, y_vdd, M1HW)   # PMOS source -> vdd
        c.via("via1", xd_p, yd_p)
        if kind != "A":
            c.wire("metal1", xs_n, ys_n, xs_n, 0, M1HW)   # NMOS source -> vss
        if kind != "B":
            c.via("via1", xd_n, yd_n)
            c.wire("metal2", xd_n, yd_n, xd_p, yd_p)      # drains joined: the output
    # NAND: B's NMOS drain -> A's NMOS source (series node); B's PMOS drain -> A's output
    xbd, ybd = ctr(n_[0]["sd"][1]); xas, yas = ctr(n_[1]["sd"][0])
    c.wire("metal1", xbd, ybd, xas, ybd, M1HW)
    xbp, ybp = ctr(p_[0]["sd"][1]); xap = ctr(p_[1]["sd"][1])[0]
    c.wire("metal2", xbp, ybp, xap, ybp)
    # chain: column i's output (drain column) -> column i+1's input, from A onwards
    for i in range(1, len(cols) - 1):
        xo = ctr(n_[i]["sd"][1])[0]
        c.wire("metal2", xo, y_mid, xs[i + 1] - 120, y_mid)
    # ring closure: s30 (output of the 30th inverter, column 31) back to A's input on metal3
    x30 = ctr(n_[31]["sd"][1])[0]
    c.via("via2", x30, y_mid); c.via("via2", xs[1] - 120, y_mid)
    c.wire("metal3", xs[1] - 120, y_mid, x30, y_mid)
    # rails and taps
    x0, x1 = xs[0] - 200, xs[-1] + 200
    c.tap_row("psub", x0, x1, 0)
    c.tap_row("nsub", x0, x1, y_vdd)
    c.rect("nwell", x0 - TAP_H - 150, ptop - 1108, x1 + TAP_H + 150, y_vdd + TAP_H + 150)
    xo = ctr(p_[-1]["sd"][1])
    c.port("en", "metal2", xs[0] - 120, y_mid)
    c.port("out", "metal2", xo[0], xo[1])
    c.port("vdd", "metal1", x0 + 60, y_vdd, "power")
    c.port("vss", "metal1", x0 + 60, 0, "ground")
    return c.save()


def dlite(name, n1, n2, cap=None):
    """D-lite variant: sample switch TS (vin->x), share switch TH (x->y), C1 = n1 units on x,
    C2 = n2 units on y (or C1 = C2 = cell `cap`, e.g. a MOS capacitor), PMOS follower SF on
    y driving `sense`.

    Top row: TS, TH, SF on one vss rail, with every control lead ending at the row's top so
    the cell is driven from above. Below: C1 under TS/TH and C2 under SF, signal plates (A)
    on their top buses; x and y run straight down into them on metal3. The vss plates
    (bottom buses) are bridged on metal4 and brought up the left side to the vss rail.
    Ports: vin, sense, sample, sample_b, share, share_b, en, vdd, vss.
    """
    c = Cell(name)
    bts = cell_bbox("tg_s")
    psf0 = ports("sf"); bsf0 = cell_bbox("sf")
    GAP = 300
    ts, bts_ = c.sub("tg_s", 0, 0, "XTS")
    th, bth = c.sub("tg_s", bts[2] - bts[0] + GAP, 0, "XTH")
    y_vss = ts["vss"][2]
    ysf = y_vss - psf0["vss"][2]                            # SF on the same vss rail
    # x: TS.b <-> TH.a on metal3, then down at x_x into C1's top (A) bus
    y_x = ts["b"][2] - 126
    for k, cl in (("b", ts), ("a", th)):
        c.via("via2", cl[k][1], y_x)
    c.wire("metal3", ts["b"][1], y_x, th["a"][1], y_x)
    x_x = (bts_[2] + bth[0]) // 2
    c1, c2 = (cap, cap) if cap else (MOM_CELL[n1], MOM_CELL[n2])
    bc1, bc2 = cell_bbox(c1), cell_bbox(c2)
    y_cap_top = min(bts_[1], bth[1], bsf0[1] + ysf) - 400   # caps clear the lowest cell
    xc1 = min(bts_[0], x_x - 200) - bc1[0]
    C1p, C1b = c.sub(c1, xc1, y_cap_top - bc1[3], "XC1")
    c.wire("metal3", x_x, y_x, x_x, C1b[3] - 60)
    # SF right of TH and far enough right that C2 (starting 1.5 um left of SF, so the y
    # route can drop into it) clears C1
    xsf = max(bth[2] + GAP, C1b[2] + 1300) - bsf0[0]
    sf_, bsf = c.sub("sf", xsf, ysf, "XSF")
    C2p, C2b = c.sub(c2, bsf[0] - 300 - bc2[0], y_cap_top - bc2[3], "XC2")
    # y: TH.b -> metal3 east -> x_y (left of SF, over C2) -> down into C2's bus, and up to
    # SF.in on the follower's gate strap
    y_y = th["b"][2] + 126
    c.via("via2", th["b"][1], y_y)
    x_y = C2b[0] + 60
    assert x_y < bsf[0] - 100, "y route would run into the follower"
    _, xin, yin = sf_["in"]
    c.wire("metal3", th["b"][1], y_y, x_y, y_y)
    c.wire("metal3", x_y, C2b[3] - 60, x_y, yin)
    c.via("via2", xin, yin)
    c.wire("metal3", x_y, yin, xin, yin)
    # vss: bottom (B) buses bridged on metal4, up the left side to the vss rail
    y_b = C1b[1] + 60
    x_vs = C1b[0] - 300
    c.wire("metal4", x_vs, y_b, C2b[2] - 100, y_b)
    c.wire("metal4", x_vs, y_b, x_vs, y_vss)
    for v in ("via3", "via2", "via1"):
        c.via(v, x_vs, y_vss)
    c.wire("metal1", x_vs, y_vss, bsf[2], y_vss, M1HW)
    c.wire("metal1", ts["vdd"][1], ts["vdd"][2], th["vdd"][1] + 100, th["vdd"][2], M1HW)
    c.port("vin", "metal2", ts["a"][1], ts["a"][2])
    c.port("sense", "metal3", sf_["out"][1], sf_["out"][2])
    for p_, cl, k in (("sample", ts, "en"), ("sample_b", ts, "en_b"), ("share", th, "en"),
                      ("share_b", th, "en_b"), ("en", sf_, "en")):
        c.port(p_, "metal2", cl[k][1], cl[k][2])
    c.port("vdd", "metal1", ts["vdd"][1], ts["vdd"][2], "power")
    c.port("vss", "metal1", x_vs + 200, y_vss, "ground")
    return c.save()


def kblock(name, cells=("dut_n_s", "dut_n_l", "dut_p_s", "dut_p_l"), loopback=True):
    """Kelvin block: optional loopback switch (tg_l) and Kelvin test devices in a row on one
    vss rail.

    FORCE and SENSE are metal3 buses across the row, at heights clear of the cells' own
    metal3 (tg_l straps at mid +/- 100, dut node bus at mid - 100, and >= 0.28 um from via
    pads on the same lines): FORCE meets every force line (and the loopback's a side),
    SENSE every sense line (and the loopback's b side). vdd rises from each cell on metal1
    through the gaps to a rail above the row.
    Ports: force, sense, [lb, lb_b,] n0.., en0.., en0_b.., vdd, vss.
    """
    c = Cell(name)
    GAP = 400
    first = None
    x = 0
    if loopback:
        lb, blb = c.sub("tg_l", 0, 0, "XLB")
        first, x = (lb, blb), blb[2] + GAP
        mid = lb["a"][2]                     # tg_l column midpoint
    duts = []
    for i, cell in enumerate(cells):
        b0 = cell_bbox(cell)
        p_, b_ = c.sub(cell, x - b0[0], 0, f"XD{i}")
        duts.append((p_, b_))
        x = b_[2] + GAP
    if not loopback:
        first = duts[0]
        mid = first[0]["force"][2]           # the dut's force line = its tg_l column midpoint
    y_vss = first[0]["vss"][2]
    y_F = mid + 322                      # between the a-strap (mid+100) and the PMOS pads
    y_S = mid - 288                      # below the b-strap/node bus (mid-100), on the sense lines,
                                         # >= 0.28 um above the NMOS S/D via pads (no notch)
    x_end = x - GAP
    if loopback:
        c.via("via2", lb["a"][1], y_F); c.via("via2", lb["b"][1], y_S)
    for p_, _ in duts:
        c.via("via2", p_["force"][1], y_F)
        c.via("via2", p_["sense"][1], y_S)
    x0 = first[1][0] - 200
    c.wire("metal3", x0, y_F, x_end, y_F)
    c.wire("metal3", x0, y_S, x_end, y_S)
    c.wire("metal1", first[1][0], y_vss, x_end, y_vss, M1HW)
    y_top = max(b[3] for _, b in duts + [first]) + 300
    feeds = ([first[0]["vdd"]] if loopback else []) + [p_["vdd"] for p_, _ in duts]
    for _, xv, yv in feeds:
        c.wire("metal1", xv, yv, xv, y_top, M1HW)
    c.wire("metal1", feeds[0][1], y_top, feeds[-1][1], y_top, M1HW)
    # force and sense ports at different x: a block above them rises on metal4 from each
    c.port("force", "metal3", x0 + 60, y_F)
    c.port("sense", "metal3", x0 + 260, y_S)
    if loopback:
        c.port("lb", "metal2", lb["en"][1], lb["en"][2])
        c.port("lb_b", "metal2", lb["en_b"][1], lb["en_b"][2])
    for i, (p_, _) in enumerate(duts):
        c.port(f"n{i}", "metal3", p_["node"][1], p_["node"][2])
        c.port(f"en{i}", "metal3", p_["en"][1], p_["en"][2])
        c.port(f"en{i}_b", "metal3", p_["en_b"][1], p_["en_b"][2])
    c.port("vdd", "metal1", feeds[0][1], y_top, "power")
    c.port("vss", "metal1", first[1][0] + 30, y_vss, "ground")
    return c.save()


def cim4(name):
    """4-input dot product: four separate MOM units, each with its sample switch F_i
    (vin -> c_i) and share switch H_i (c_i -> y) above it, and a PMOS follower on y.

    Switch row on top (controls on the top edge), units below with their signal plates on
    the top bus. Metal3 inside the switch row: c_i at y_c (F_i.b, H_i.a, then down into
    unit i), y bus at y_y (all H_i.b, then to the follower), vin bus at y_v (all F_i.a).
    The four share switches are driven together: their en / en_b leads are joined on
    metal3 above the cell. Ports: vin, sense, f0..f3, f0_b..f3_b, sh, sh_b, en, vdd, vss.
    """
    c = Cell(name)
    bts = cell_bbox("tg_s"); pts0 = ports("tg_s")
    psf0 = ports("sf"); bsf0 = cell_bbox("sf")
    bu = cell_bbox("mom_u")
    UGAP, TGAP = 200, 300
    upitch = bu[2] - bu[0] + UGAP
    y_c, y_y, y_v = 170, 330, 490          # via2 heights on the TG lines, >= 0.28 um from the S/D via pads
    F, H, units = [], [], []
    for i in range(4):
        ux = i * upitch
        fx = ux + 400 - bts[0]
        f, bf = c.sub("tg_s", fx, 0, f"XF{i}")
        h, bh = c.sub("tg_s", bf[2] + TGAP - bts[0], 0, f"XH{i}")
        F.append((f, bf)); H.append((h, bh))
    y_vss = F[0][0]["vss"][2]
    ysf = y_vss - psf0["vss"][2]
    y_cap_top = min(F[0][1][1], bsf0[1] + ysf) - 400
    for i in range(4):
        (f, bf), (h, bh) = F[i], H[i]
        u, ub = c.sub("mom_u", i * upitch - bu[0], y_cap_top - bu[3], f"XU{i}")
        units.append(ub)
        # c_i: F_i.b and H_i.a on metal3, then down into unit i's top (A) bus
        c.via("via2", f["b"][1], y_c); c.via("via2", h["a"][1], y_c)
        c.wire("metal3", f["b"][1], y_c, h["a"][1], y_c)
        xc = (bf[2] + bh[0]) // 2
        c.wire("metal3", xc, y_c, xc, ub[3] - 60)
        c.via("via2", h["b"][1], y_y)
        c.via("via2", f["a"][1], y_v)
    # follower right of the last unit
    xsf = max(units[-1][2], H[-1][1][2]) + 600 - bsf0[0]
    sf_, bsf = c.sub("sf", xsf, ysf, "XSF")
    x_y = bsf[0] - 240
    _, xin, yin = sf_["in"]
    c.wire("metal3", H[0][0]["b"][1], y_y, x_y, y_y)
    c.wire("metal3", x_y, y_y, x_y, yin)
    c.via("via2", xin, yin)
    c.wire("metal3", x_y, yin, xin, yin)
    c.wire("metal3", F[0][0]["a"][1], y_v, F[-1][0]["a"][1], y_v)
    # shared share-switch controls: join the four en / en_b leads on metal3 above the cell
    y_top = max(h["en"][2] for h, _ in H)
    y_sh, y_shb = y_top + 120, y_top + 320
    for k, y in (("en", y_sh), ("en_b", y_shb)):
        xs = []
        for h, _ in H:
            _, xl, yl = h[k]
            c.wire("metal2", xl, yl, xl, y); c.via("via2", xl, y); xs.append(xl)
        c.wire("metal3", xs[0], y, xs[-1], y)
    # supplies: TG rails joined; vss rail on to the follower; vss plates (bottom buses)
    # bridged on metal4 and brought up the left side
    x0 = F[0][1][0] - 300
    c.wire("metal1", x0, y_vss, bsf[2], y_vss, M1HW)
    y_vdd = F[0][0]["vdd"][2]
    c.wire("metal1", F[0][0]["vdd"][1], y_vdd, H[-1][0]["vdd"][1] + 100, y_vdd, M1HW)
    y_b = units[0][1] + 60
    x_vs = min(units[0][0], x0) - 300
    c.wire("metal4", x_vs, y_b, units[-1][2] - 100, y_b)
    c.wire("metal4", x_vs, y_b, x_vs, y_vss)
    for v in ("via3", "via2", "via1"):
        c.via(v, x_vs, y_vss)
    c.wire("metal1", x_vs, y_vss, x0, y_vss, M1HW)
    # ports
    c.port("vin", "metal3", F[0][0]["a"][1], y_v)
    c.port("sense", "metal3", sf_["out"][1], sf_["out"][2])
    for i, (f, _) in enumerate(F):
        c.port(f"f{i}", "metal2", f["en"][1], f["en"][2])
        c.port(f"f{i}_b", "metal2", f["en_b"][1], f["en_b"][2])
    c.port("sh", "metal3", H[1][0]["en"][1], y_sh)
    c.port("sh_b", "metal3", H[1][0]["en_b"][1], y_shb)
    c.port("en", "metal2", sf_["en"][1], sf_["en"][2])
    c.port("vdd", "metal1", F[0][0]["vdd"][1], y_vdd, "power")
    c.port("vss", "metal1", x_vs + 200, y_vss, "ground")
    return c.save()


def mma8(name):
    """MOM mismatch array: eight units u_k, each shared with node y through its own switch
    H_k above it, and a reference unit on y under the single sample switch S (vin -> y);
    a PMOS follower on y, right of the reference.

    Every column (unit, switch, metal3 riser from the switch's a side down into the unit's
    top bus) is drawn identically, so the units see the same wiring parasitics. A dummy unit
    (signal plate to vss, no switch) sits left of u_0 and another between u_7 and the
    reference, so every u_k has unit neighbours on both sides (without them, post-layout,
    u_0 and u_7 were off by +150 / -290 ppm of the share ratio). Metal3 in the switch row:
    u_k at y_c (H_k.a, then down), y bus at y_y (every H_k.b and S.b), vin at y_v (S.a).
    Ports: vin, sense, sa, sa_b, h0, h0_b .. h7, h7_b, en, vdd, vss.
    """
    c = Cell(name)
    bts = cell_bbox("tg_s")
    psf0 = ports("sf"); bsf0 = cell_bbox("sf")
    bu = cell_bbox("mom_u")
    UGAP, TGAP = 200, 300
    upitch = bu[2] - bu[0] + UGAP
    y_c, y_y, y_v = 170, 330, 490          # via2 heights on the TG lines (as in cim4)
    N = 8
    COLS = ["D"] + list(range(N)) + ["D", "R"]   # dummy, u_0 .. u_7, dummy, reference
    SW, col_x = [], []                      # H_0 .. H_7, then S over the reference unit
    for j, kind in enumerate(COLS):
        col_x.append(j * upitch)
        if kind != "D":
            hx = j * upitch + 400 + (bts[2] - bts[0]) + TGAP - bts[0]
            SW.append(c.sub("tg_s", hx, 0, f"XH{kind}" if kind != "R" else "XS"))
    y_vss = SW[0][0]["vss"][2]
    ysf = y_vss - psf0["vss"][2]
    y_cap_top = min(SW[0][1][1], bsf0[1] + ysf) - 400
    units, sw = [], iter(SW)
    xc_off = 400 + (bts[2] - bts[0]) + TGAP - TGAP // 2   # riser x from the column's left edge
    for j, kind in enumerate(COLS):
        u, ub = c.sub("mom_u", col_x[j] - bu[0], y_cap_top - bu[3],
                      {"D": f"XD{j}", "R": "XUR"}.get(kind, f"XU{kind}"))
        units.append(ub)
        xc = col_x[j] + xc_off
        if kind == "D":
            # dummy: signal plate up to the vss rail
            c.wire("metal3", xc, y_vss, xc, ub[3] - 60)
            c.via("via2", xc, y_vss); c.via("via1", xc, y_vss)
            continue
        h, bh = next(sw)
        # unit node: switch a side (b side for the reference: y) on metal3, down into the unit
        side = "a" if kind != "R" else "b"
        c.via("via2", h[side][1], y_c)
        c.wire("metal3", xc, y_c, h[side][1], y_c)
        c.wire("metal3", xc, y_c, xc, ub[3] - 60)
        c.via("via2", h["b"][1], y_y)
    S, bS = SW[-1]
    c.via("via2", S["a"][1], y_v)
    # follower right of the reference unit
    xsf = max(units[-1][2], bS[2]) + 600 - bsf0[0]
    sf_, bsf = c.sub("sf", xsf, ysf, "XSF")
    x_y = bsf[0] - 240
    _, xin, yin = sf_["in"]
    # the y bus starts one column left of H_0 (over the dummy) so u_0's lead runs beside it
    # just as every other unit's does
    c.wire("metal3", SW[0][0]["b"][1] - upitch, y_y, x_y, y_y)
    c.wire("metal3", x_y, y_y, x_y, yin)
    c.via("via2", xin, yin)
    c.wire("metal3", x_y, yin, xin, yin)
    # supplies: TG rails joined; vss rail on to the follower; vss plates bridged on metal4
    # and brought up the left side
    x0 = units[0][0] + xc_off - 300
    c.wire("metal1", x0, y_vss, bsf[2], y_vss, M1HW)
    y_vdd = SW[0][0]["vdd"][2]
    c.wire("metal1", SW[0][0]["vdd"][1], y_vdd, S["vdd"][1] + 100, y_vdd, M1HW)
    y_b = units[0][1] + 60
    x_vs = min(units[0][0], x0) - 300
    c.wire("metal4", x_vs, y_b, units[-1][2] - 100, y_b)
    c.wire("metal4", x_vs, y_b, x_vs, y_vss)
    for v in ("via3", "via2", "via1"):
        c.via(v, x_vs, y_vss)
    c.wire("metal1", x_vs, y_vss, x0, y_vss, M1HW)
    # ports
    c.port("vin", "metal3", S["a"][1], y_v)
    c.port("sense", "metal3", sf_["out"][1], sf_["out"][2])
    c.port("sa", "metal2", S["en"][1], S["en"][2])
    c.port("sa_b", "metal2", S["en_b"][1], S["en_b"][2])
    for i, (h, _) in enumerate(SW[:N]):
        c.port(f"h{i}", "metal2", h["en"][1], h["en"][2])
        c.port(f"h{i}_b", "metal2", h["en_b"][1], h["en_b"][2])
    c.port("en", "metal2", sf_["en"][1], sf_["en"][2])
    c.port("vdd", "metal1", SW[0][0]["vdd"][1], y_vdd, "power")
    c.port("vss", "metal1", x_vs + 200, y_vss, "ground")
    return c.save()


def ret4(name):
    """Retention variants: four columns, each a sample switch (min-L TG, long-L TG, two
    stacked TGs, NMOS-only) from vin to a hold node h_k on one MOM unit, read by its own
    PMOS follower onto `sense`.

    Per column: switch(es) and follower in the top row, the unit below with its signal
    plate on the top bus. h_k rises on metal3 between switch and follower (into the unit
    and over to the follower's gate). vin and sense are metal4 buses across the row, so
    they cross the metal3 hold nodes without touching them. Column vdd rails are joined
    by metal2 stubs to a metal3 line above the cell; the stacked pair's controls are
    joined above the cell too. Ports: vin, sense, s0, s0_b, s1, s1_b, s2, s2_b, s3,
    e0..e3, vdd, vss.
    """
    c = Cell(name)
    psf0 = ports("sf"); bsf0 = cell_bbox("sf")
    bu = cell_bbox("mom_u")
    TGAP, SFGAP = 300, 600
    y_h, y_m, y_v = 170, 330, 490           # via2 heights on the switch lines
    cols, col_x = [], []
    x_col = 0                                # columns sized to their content (>= one unit)
    for k, cells in enumerate((["tg_s"], ["tg_sl"], ["tg_s", "tg_s"], ["nsw"])):
        col_x.append(x_col)
        x = x_col + 400
        sw = []
        for j, cell in enumerate(cells):
            b0 = cell_bbox(cell)
            p_, b_ = c.sub(cell, x - b0[0], 0, f"XS{k}{j}")
            sw.append((p_, b_)); x = b_[2] + TGAP
        cols.append(sw)
        content = x - TGAP + SFGAP + (bsf0[2] - bsf0[0]) - x_col + 200
        x_col += max(bu[2] - bu[0], content) + 200
    y_vss = cols[0][0][0]["vss"][2]
    ysf = y_vss - psf0["vss"][2]
    y_cap_top = min(min(b[1] for p_, b in col) for col in cols)
    y_cap_top = min(y_cap_top, bsf0[1] + ysf) - 400
    sfs, units = [], []
    for k, sw in enumerate(cols):
        xsf = sw[-1][1][2] + SFGAP - bsf0[0]
        sf_, bsf = c.sub("sf", xsf, ysf, f"XF{k}")
        u, ub = c.sub("mom_u", col_x[k] - bu[0], y_cap_top - bu[3], f"XU{k}")
        sfs.append((sf_, bsf)); units.append(ub)
        # stacked pair: middle node on metal3
        if len(sw) == 2:
            (pa, _), (pb, _) = sw
            c.via("via2", pa["b"][1], y_m); c.via("via2", pb["a"][1], y_m)
            c.wire("metal3", pa["b"][1], y_m, pb["a"][1], y_m)
        # hold node: last switch b -> x_h -> down into the unit, up to the follower gate
        pl = sw[-1][0]
        x_h = bsf[0] - 240
        _, xin, yin = sf_["in"]
        c.via("via2", pl["b"][1], y_h)
        c.wire("metal3", pl["b"][1], y_h, x_h, y_h)
        c.wire("metal3", x_h, ub[3] - 60, x_h, yin)
        c.via("via2", xin, yin); c.wire("metal3", x_h, yin, xin, yin)
        # vin: first switch a -> via2 + via3 onto the metal4 vin bus
        pa0 = sw[0][0]
        c.via("via2", pa0["a"][1], y_v); c.via("via3", pa0["a"][1], y_v)
        # sense: follower out -> via3 onto the metal4 sense bus
        c.via("via3", sf_["out"][1], sf_["out"][2])
    x_vin0 = cols[0][0][0]["a"][1] - 400
    c.wire("metal4", x_vin0, y_v, cols[-1][0][0]["a"][1], y_v)
    y_s = sfs[0][0]["out"][2]
    x_s1 = sfs[-1][1][2] + 300
    c.wire("metal4", sfs[0][0]["out"][1], y_s, x_s1, y_s)
    # controls: the stacked pair's two en and two en_b leads joined above the cell
    y_top = max(p_["en"][2] for col in cols for p_, _ in col)
    y_j1, y_j2 = y_top + 120, y_top + 320
    y_vj = max(sf_["in"][2] for sf_, _ in sfs) + 300   # above the hold nodes' metal3 into the followers
    pa, pb = cols[2][0][0], cols[2][1][0]
    for k_, y in (("en", y_j1), ("en_b", y_j2)):
        for p_ in (pa, pb):
            c.wire("metal2", p_[k_][1], p_[k_][2], p_[k_][1], y); c.via("via2", p_[k_][1], y)
        c.wire("metal3", pa[k_][1], y, pb[k_][1], y)
    # vdd: each TG column's rail extended right, a metal2 stub up to a metal3 join line
    y_vdd = cols[0][0][0]["vdd"][2]
    xvs = []
    for sw in cols[:3]:
        xl = sw[0][0]["vdd"][1]; xr = sw[-1][1][2] + 150
        c.wire("metal1", xl, y_vdd, xr, y_vdd, M1HW)
        c.via("via1", xr, y_vdd); c.wire("metal2", xr, y_vdd, xr, y_vj); c.via("via2", xr, y_vj)
        xvs.append(xr)
    c.wire("metal3", xvs[0], y_vj, xvs[-1], y_vj)
    # vss: one rail; vss plates (bottom buses) bridged on metal4, up the left side
    x0 = cols[0][0][1][0] - 300
    c.wire("metal1", x0, y_vss, sfs[-1][1][2], y_vss, M1HW)
    y_b = units[0][1] + 60
    x_vs = min(units[0][0], x0) - 300
    c.wire("metal4", x_vs, y_b, units[-1][2] - 100, y_b)
    c.wire("metal4", x_vs, y_b, x_vs, y_vss)
    for v in ("via3", "via2", "via1"):
        c.via(v, x_vs, y_vss)
    c.wire("metal1", x_vs, y_vss, x0, y_vss, M1HW)
    # ports
    c.port("vin", "metal4", x_vin0 + 60, y_v)
    c.port("sense", "metal4", x_s1 - 60, y_s)
    for k, sw in enumerate(cols):
        p_ = sw[0][0]
        c.port(f"s{k}" if k < 3 else "s3", "metal2", p_["en"][1], p_["en"][2])
        if k < 3:
            c.port(f"s{k}_b", "metal2", p_["en_b"][1], p_["en_b"][2])
        c.port(f"e{k}", "metal2", sfs[k][0]["en"][1], sfs[k][0]["en"][2])
    c.port("vdd", "metal1", cols[0][0][0]["vdd"][1], y_vdd, "power")
    c.port("vss", "metal1", x_vs + 200, y_vss, "ground")
    return c.save()


def lt4(name):
    """Leakage timers (1x1 tile): ret4's four switch columns (min-L TG, long-L TG, two
    stacked TGs, NMOS-only) from the drive node f to a hold node h_k on one MOM unit, each
    read by a detector inverter (inv_d) instead of a follower.

    As ret4: switch(es) and detector in the top row, the unit below; h_k rises on metal3
    between them into the unit and the inverter's input; f is a metal4 bus across the row.
    All switches share one enable pair: every en and en_b lead is joined on metal3 above
    the cell. TG and inverter vdd rails go up on metal2 stubs to a metal3 join line.
    Ports: f (metal4, bus left end), s, s_b (metal3 join lines), q0..q3 (metal2, inverter
    outputs), vdd, vss.
    """
    c = Cell(name)
    pin0 = ports("inv_d"); bin0 = cell_bbox("inv_d")
    bu = cell_bbox("mom_u")
    TGAP, DGAP = 300, 600
    y_h, y_m, y_v = 170, 330, 490           # via2 heights on the switch lines
    cols, col_x = [], []
    x_col = 0
    for k, cells in enumerate((["tg_s"], ["tg_sl"], ["tg_s", "tg_s"], ["nsw"])):
        col_x.append(x_col)
        x = x_col + 400
        sw = []
        for j, cell in enumerate(cells):
            b0 = cell_bbox(cell)
            p_, b_ = c.sub(cell, x - b0[0], 0, f"XS{k}{j}")
            sw.append((p_, b_)); x = b_[2] + TGAP
        cols.append(sw)
        content = x - TGAP + DGAP + (bin0[2] - bin0[0]) - x_col + 600
        x_col += max(bu[2] - bu[0], content) + 200
    y_vss = cols[0][0][0]["vss"][2]
    yd = y_vss - pin0["vss"][2]                       # detector on the same vss rail
    y_cap_top = min(min(b[1] for p_, b in col) for col in cols)
    y_cap_top = min(y_cap_top, bin0[1] + yd) - 400
    dets, units = [], []
    for k, sw in enumerate(cols):
        xd = sw[-1][1][2] + DGAP - bin0[0]
        d_, bd = c.sub("inv_d", xd, yd, f"XD{k}")
        u, ub = c.sub("mom_u", col_x[k] - bu[0], y_cap_top - bu[3], f"XU{k}")
        dets.append((d_, bd)); units.append(ub)
        if len(sw) == 2:                              # stacked pair: middle node on metal3
            (pa, _), (pb, _) = sw
            c.via("via2", pa["b"][1], y_m); c.via("via2", pb["a"][1], y_m)
            c.wire("metal3", pa["b"][1], y_m, pb["a"][1], y_m)
        # hold node: last switch b -> x_h -> down into the unit, up to the detector input
        pl = sw[-1][0]
        x_h = bd[0] - 240
        _, xin, yin = d_["a"]
        c.via("via2", pl["b"][1], y_h)
        c.wire("metal3", pl["b"][1], y_h, x_h, y_h)
        c.wire("metal3", x_h, ub[3] - 60, x_h, yin)
        c.via("via2", xin, yin); c.wire("metal3", x_h, yin, xin, yin)
        # f: first switch a -> via2 + via3 onto the metal4 f bus
        pa0 = sw[0][0]
        c.via("via2", pa0["a"][1], y_v); c.via("via3", pa0["a"][1], y_v)
    x_f0 = cols[0][0][0]["a"][1] - 400
    c.wire("metal4", x_f0, y_v, cols[-1][0][0]["a"][1], y_v)
    # enables: every en lead joined at y_j1, every en_b lead at y_j2, above the cell
    y_top = max(p_["en"][2] for col in cols for p_, _ in col)
    y_vj = max(d_["a"][2] for d_, _ in dets) + 300   # above the hold nodes' metal3 into the detectors
    y_j1 = max(y_top + 120, y_vj + 200); y_j2 = y_j1 + 200
    for k_, y in (("en", y_j1), ("en_b", y_j2)):
        xs = []
        for col in cols:
            for p_, _ in col:
                if k_ in p_:
                    c.wire("metal2", p_[k_][1], p_[k_][2], p_[k_][1], y); c.via("via2", p_[k_][1], y)
                    xs.append(p_[k_][1])
        c.wire("metal3", min(xs), y, max(xs), y)
    # vdd: TG column rails and detector rails up / down on metal2 stubs to a metal3 join line
    y_vdd = cols[0][0][0]["vdd"][2]
    xvs = []
    for sw in cols[:3]:
        xl = sw[0][0]["vdd"][1]; xr = sw[-1][1][2] + 150
        c.wire("metal1", xl, y_vdd, xr, y_vdd, M1HW)
        c.via("via1", xr, y_vdd); c.wire("metal2", xr, y_vdd, xr, y_vj); c.via("via2", xr, y_vj)
        xvs.append(xr)
    for d_, bd in dets:
        _, xv, yv = d_["vdd"]
        xr = bd[2] + 150
        c.wire("metal1", xv, yv, xr, yv, M1HW)
        c.via("via1", xr, yv); c.wire("metal2", xr, yv, xr, y_vj); c.via("via2", xr, y_vj)
        xvs.append(xr)
    c.wire("metal3", min(xvs), y_vj, max(xvs), y_vj)
    # vss: one rail through switches and detectors; unit vss plates bridged on metal4
    x0 = cols[0][0][1][0] - 300
    c.wire("metal1", x0, y_vss, dets[-1][1][2], y_vss, M1HW)
    y_b = units[0][1] + 60
    x_vs = min(units[0][0], x0) - 300
    c.wire("metal4", x_vs, y_b, units[-1][2] - 100, y_b)
    c.wire("metal4", x_vs, y_b, x_vs, y_vss)
    for v in ("via3", "via2", "via1"):
        c.via(v, x_vs, y_vss)
    c.wire("metal1", x_vs, y_vss, x0, y_vss, M1HW)
    # ports
    c.port("f", "metal4", x_f0 + 60, y_v)
    c.port("s", "metal3", cols[0][0][0]["en"][1], y_j1)
    c.port("s_b", "metal3", cols[0][0][0]["en_b"][1], y_j2)
    for k, (d_, _) in enumerate(dets):
        c.port(f"q{k}", "metal2", d_["y"][1], d_["y"][2])
    c.port("vdd", "metal1", cols[0][0][0]["vdd"][1], y_vdd, "power")
    c.port("vss", "metal1", x_vs + 200, y_vss, "ground")
    return c.save()


def cap8(name):
    """Capacitor array read by time (sim cap8): eight MOM units u_k, each with a sample switch
    F_k (vin -> u_k) and a share switch H_k (u_k -> y) above it, as in cim4; a dummy unit
    column at each end (signal plate shorted to vss on metal4, no switches), so every u_k
    has unit neighbours on both sides; and the core over and right of the right dummy:
    precharge switch PC (vdd -> y), detector inv_k (y -> q) and current sink isnk (y).

    Metal3 in the switch row: u_k at y_c (F_k.b, H_k.a, then down into the unit), y bus at
    y_y (every H_k.b, PC.b, on under the detector and the sink to its output), vin bus at y_v
    (every F_k.a; it rises on metal2 to the top edge over the left dummy). F_4..F_7 (the
    offset units) share one enable pair, joined on metal3 above the cell. The vdd rails of
    the switch row, the detector and the sink join on a metal3 line above the core.
    Ports: vin, f0..f3, f0_b..f3_b, fo, fo_b, h0..h7, h0_b..h7_b, pre, pre_b, run_b, q, vdd,
    vss.
    """
    c = Cell(name)
    bts = cell_bbox("tg_s")
    pin0 = ports("inv_k"); bin0 = cell_bbox("inv_k")
    pis0 = ports("isnk"); bis0 = cell_bbox("isnk")
    bu = cell_bbox("mom_u")
    UGAP, TGAP, DGAP = 200, 300, 600
    upitch = bu[2] - bu[0] + UGAP
    y_c, y_y, y_v = 170, 330, 490
    N = 8
    col_x = [j * upitch for j in range(N + 2)]          # dummy, u_0 .. u_7, dummy
    F, H = [], []
    for k in range(N):
        x0 = col_x[k + 1]
        f, bf = c.sub("tg_s", x0 + 400 - bts[0], 0, f"XF{k}")
        h, bh = c.sub("tg_s", bf[2] + TGAP - bts[0], 0, f"XH{k}")
        F.append((f, bf)); H.append((h, bh))
    y_vss = F[0][0]["vss"][2]
    # core: precharge switch over the right dummy, then detector and sink on the same vss rail
    pc, bpc = c.sub("tg_s", col_x[N + 1] + 400 - bts[0], 0, "XPC")
    x_vr = bpc[2] + 300
    xd = x_vr + DGAP - bin0[0]
    d_, bd = c.sub("inv_k", xd, y_vss - pin0["vss"][2], "XD")
    xi = bd[2] + DGAP - bis0[0]
    i_, bi = c.sub("isnk", xi, y_vss - pis0["vss"][2], "XI")
    y_cap_top = min(F[0][1][1], bd[1], bi[1]) - 400
    units = []
    for j in range(N + 2):
        ux, uy = col_x[j] - bu[0], y_cap_top - bu[3]
        u, ub = c.sub("mom_u", ux, uy, f"XU{j - 1}" if 0 < j <= N else f"XDU{j}")
        units.append(ub)
        if j in (0, N + 1):
            # dummy: join the outermost (vss) finger to the signal bus on metal4
            y_t0 = uy + BUS_W + int(MOM_UNIT[2] * 200) + TIP_GAP
            c.rect("metal4", ux, y_t0 - TIP_GAP, ux + FING_W, y_t0)
            continue
        (f, bf), (h, bh) = F[j - 1], H[j - 1]
        c.via("via2", f["b"][1], y_c); c.via("via2", h["a"][1], y_c)
        c.wire("metal3", f["b"][1], y_c, h["a"][1], y_c)
        xc = (bf[2] + bh[0]) // 2
        c.wire("metal3", xc, y_c, xc, ub[3] - 60)
        c.via("via2", h["b"][1], y_y)
        c.via("via2", f["a"][1], y_v)
    # vin bus, rising to the top edge over the left dummy column
    x_vl = col_x[0] + 1000
    c.wire("metal3", x_vl, y_v, F[-1][0]["a"][1], y_v)
    c.via("via2", x_vl, y_v)
    # y bus: from one column left of H_0 (u_0's lead then runs beside it like every other
    # unit's) to PC.b, the detector input and the sink output
    _, xin, yin = d_["a"]
    x_y = bd[0] - 240
    _, xo, _ = i_["out"]
    c.wire("metal3", H[0][0]["b"][1] - upitch, y_y, xo, y_y)
    c.via("via2", pc["b"][1], y_y)
    c.wire("metal3", x_y, y_y, x_y, yin)
    c.via("via2", xin, yin); c.wire("metal3", x_y, yin, xin, yin)
    c.via("via2", xo, y_y)
    # precharge source: PC.a -> metal3 -> metal2 up to the switch row's vdd rail
    y_vdd = F[0][0]["vdd"][2]
    c.via("via2", pc["a"][1], y_v)
    c.wire("metal3", pc["a"][1], y_v, x_vr, y_v); c.via("via2", x_vr, y_v)
    c.wire("metal2", x_vr, y_v, x_vr, y_vdd); c.via("via1", x_vr, y_vdd)
    c.wire("metal1", F[0][0]["vdd"][1], y_vdd, x_vr, y_vdd, M1HW)
    # offset units' sample switches: en / en_b leads joined on metal3 above the cell
    y_top = max(p_["en"][2] for p_, _ in F + H)
    y_fo, y_fob = y_top + 120, y_top + 320
    for k_, y in (("en", y_fo), ("en_b", y_fob)):
        xs = []
        for f, _ in F[4:]:
            _, xl, yl = f[k_]
            c.wire("metal2", xl, yl, xl, y); c.via("via2", xl, y); xs.append(xl)
        c.wire("metal3", xs[0], y, xs[-1], y)
    y_vtop = max(y_fob + 300, i_["out"][2])
    c.wire("metal2", x_vl, y_v, x_vl, y_vtop)
    # vdd: the switch-row rail (at x_vr), the detector's and the sink's rails up on metal2
    # stubs to a metal3 line above the core
    y_vj = max(bd[3], bi[3]) + 300
    xvs = [x_vr]
    c.wire("metal2", x_vr, y_vdd, x_vr, y_vj)
    for p_, b_ in ((d_, bd), (i_, bi)):
        _, xv, yv = p_["vdd"]
        xr = b_[2] + 150
        c.wire("metal1", xv, yv, xr, yv, M1HW)
        c.via("via1", xr, yv); c.wire("metal2", xr, yv, xr, y_vj)
        xvs.append(xr)
    for x in xvs:
        c.via("via2", x, y_vj)
    c.wire("metal3", min(xvs), y_vj, max(xvs), y_vj)
    # vss: one rail through switches, detector and sink; unit vss plates bridged on metal4
    x0 = units[0][0] + 300
    c.wire("metal1", x0, y_vss, bi[2], y_vss, M1HW)
    y_b = units[0][1] + 60
    x_vs = units[0][0] - 300
    c.wire("metal4", x_vs, y_b, units[-1][2] - 100, y_b)
    c.wire("metal4", x_vs, y_b, x_vs, y_vss)
    for v in ("via3", "via2", "via1"):
        c.via(v, x_vs, y_vss)
    c.wire("metal1", x_vs, y_vss, x0, y_vss, M1HW)
    # ports
    c.port("vin", "metal2", x_vl, y_vtop - 20)
    for k, (f, _) in enumerate(F[:4]):
        c.port(f"f{k}", "metal2", f["en"][1], f["en"][2])
        c.port(f"f{k}_b", "metal2", f["en_b"][1], f["en_b"][2])
    c.port("fo", "metal3", F[4][0]["en"][1], y_fo)
    c.port("fo_b", "metal3", F[4][0]["en_b"][1], y_fob)
    for k, (h, _) in enumerate(H):
        c.port(f"h{k}", "metal2", h["en"][1], h["en"][2])
        c.port(f"h{k}_b", "metal2", h["en_b"][1], h["en_b"][2])
    c.port("pre", "metal2", pc["en"][1], pc["en"][2])
    c.port("pre_b", "metal2", pc["en_b"][1], pc["en_b"][2])
    c.port("run_b", "metal2", i_["run_b"][1], i_["run_b"][2])
    c.port("q", "metal2", d_["y"][1], d_["y"][2])
    c.port("vdd", "metal1", F[0][0]["vdd"][1], y_vdd, "power")
    c.port("vss", "metal1", x_vs + 200, y_vss, "ground")
    return c.save()


CELLDEFS = {
    "tg_s": (lambda: tg("tg_s", "n_1_028", "p_2_028"), "tg", {"wn": "1u", "wp": "2u"}),
    "tg_l": (lambda: tg("tg_l", "n_10_028", "p_20_028"), "tg", {"wn": "10u", "wp": "20u"}),
    "sf": (lambda: sf("sf"), "sf_p", {}),
    "tg_sl": (lambda: tg("tg_sl", "n_1_1t", "p_2_1t"), "tg", {"wn": "1u", "wp": "2u", "l": "1u"}),
    "nsw": (lambda: nsw("nsw"), None, {}),
    "mom_u": (lambda: mom(*MOM_UNIT), None, {}),
    "mom_x2": (lambda: mom_array("mom_x2", 2), None, {}),
    "mom_x4": (lambda: mom_array("mom_x4", 4), None, {}),
    "kblock": (lambda: kblock("kblock"), "kelvin", {}),
    "kblock2": (lambda: kblock("kblock2", ("dut_n_m", "dut_n_m", "dut_p_m", "dut_p_m", "dut_q", "dut_r"),
                               loopback=False), "devarray2", {}),
    "cim4": (lambda: cim4("cim4"), "cim4", {}),
    "ret4": (lambda: ret4("ret4"), "ret4", {}),
    "mma8": (lambda: mma8("mma8"), "mma8", {}),
    "dl0": (lambda: dlite("dl0", 1, 1), "dlite_sf", {}),
    "dl1": (lambda: dlite("dl1", 2, 1), "dlite_sf", {}),
    "dl2": (lambda: dlite("dl2", 1, 2), "dlite_sf", {}),
    "dl3": (lambda: dlite("dl3", 1, 4), "dlite_sf", {}),
    "mos_c8": (lambda: moscap("mos_c8", "n_8_8c"), None, {}),
    "dl4": (lambda: dlite("dl4", 1, 1, cap="mos_c8"), "dlite_mos", {}),
    "roc": (lambda: roc("roc"), "ro_c", {}),
    "sa": (lambda: sa("sa"), "sa_comp", {}),
    "inv_d": (lambda: inv_d("inv_d"), "inv_c", {}),
    "inv_k": (lambda: inv_d("inv_k", "n_4_028s", "p_1_028i"), "inv_c", {"wn": "4u", "wp": "1u"}),
    "isnk": (lambda: isnk("isnk"), "isnk", {}),
    "cap8": (lambda: cap8("cap8"), "cap8", {}),
    "lt4": (lambda: lt4("lt4"), "lt4", {}),
    "dut_n_s": (lambda: dut("dut_n_s", "n_1_028d", "n"), "dut_n", {"w": "1u", "l": "0.28u"}),
    "dut_n_l": (lambda: dut("dut_n_l", "n_10_1", "n"), "dut_n", {"w": "10u", "l": "1u"}),
    "dut_p_s": (lambda: dut("dut_p_s", "p_1_028", "p"), "dut_p", {"w": "1u", "l": "0.28u"}),
    "dut_p_l": (lambda: dut("dut_p_l", "p_10_1", "p"), "dut_p", {"w": "10u", "l": "1u"}),
    "dut_n_m": (lambda: dut("dut_n_m", "n_2_1d", "n"), "dut_n", {"w": "2u", "l": "1u"}),
    "dut_p_m": (lambda: dut("dut_p_m", "p_2_1d", "p"), "dut_p", {"w": "2u", "l": "1u"}),
    "dut_q": (lambda: dut("dut_q", "q_pnp10", "q"), "dut_q", {}),
    "dut_r": (lambda: dut("dut_r", "r_pp20", "r"), "dut_r", {"rl": "20u"}),
}


def run_magic(tcl_lines, log):
    rc = Path(os.environ["PDK_ROOT"]) / "gf180mcuD/libs.tech/magic/gf180mcuD.magicrc"
    f = CELLS / f"{log}.tcl"
    f.write_text("\n".join(tcl_lines + ["quit -noprompt"]) + "\n")
    p = subprocess.run(["magic", "-dnull", "-noconsole", "-rcfile", str(rc), str(f)],
                       cwd=HERE / "gen", capture_output=True, text=True)
    (CELLS / f"{log}.log").write_text(p.stdout + p.stderr)
    return p.stdout + p.stderr


# Magic DRC messages that are known artifacts of PDK fixed cells, accepted only in the cells
# listed. The GF180 vertical PNP (pnp_10p00x10p00_0) draws its base well on the `nbase`
# layer, which Magic's DRC does not count as n-well but its GDS output writes as NWELL; the
# foundry KLayout deck in TT's precheck is the authority for this.
DRC_ALLOW = {"P-diffusion and N-ohmic must be over N-well or deep N-well": ("dut_q", "kblock2")}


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
    # whys alternate: message, then its error boxes. Drop allow-listed messages (with their
    # boxes) for the cells they apply to, and count the remaining error boxes.
    kept, n_kept, n_allowed = [], 0, 0
    for msg, boxes in zip(whys[0::2], whys[1::2]):
        n = len(re.findall(r"\{", boxes))
        if msg in DRC_ALLOW and name in DRC_ALLOW[msg]:
            n_allowed += n
        else:
            kept += [msg, boxes]; n_kept += n
    if n_allowed:
        drc = [f"{n_kept} ({n_allowed} allow-listed PDK-cell artifact boxes ignored)"]
    return drc, kept


def pex(name):
    """Extract cells/<name>.mag with parasitic capacitances to cells/<name>_pex.spice.

    `ext2spice scale off` writes real units. With the default `.option scale=5n` the S/D
    areas and perimeters came out ~1e12 / 1e6 too small once ngspice applied the scale
    (checked: ad=33.744n -> 8.4e-25 m^2), i.e. no junction capacitance or leakage, and the
    option also rescaled every other device in the testbench.
    """
    run_magic([f"addpath {dv.GEN}", f"addpath {CELLS}", f"load {name}", "select top cell",
               "extract do capacitance", "extract do coupling", "extract all",
               "ext2spice scale off",
               "ext2spice cthresh 0.01", "ext2spice rthresh 0", "ext2spice hierarchy off",
               "ext2spice subcircuit top on",
               f"ext2spice -o {CELLS}/{name}_pex.spice {name}"], f"{name}_pex")
    return CELLS / f"{name}_pex.spice"


def capacitance(name):
    """Extracted A-B and plate-to-substrate capacitance of a MOM cell, in fF."""
    run_magic([f"addpath {CELLS}", f"load {name}", "select top cell", "extract do coupling",
               "extract all", "ext2spice cthresh 0", "ext2spice rthresh 0",
               f"ext2spice -o {CELLS}/{name}_cap.spice {name}"], f"{name}_cap")
    out = {}
    for l in (CELLS / f"{name}_cap.spice").read_text().splitlines():
        t = l.split()
        if t and t[0].startswith("C") and len(t) >= 4:
            v = t[3]; f = {"p": 1e3, "f": 1.0}[v[-1]]
            k = "-".join(sorted(t[1:3]))
            out[k] = out.get(k, 0) + float(v[:-1]) * f
    return {k: round(v, 1) for k, v in out.items()}


def fix_pnp_name(path):
    """Magic's extraction names every GF180 vertical PNP pnp_10p00x00p42 (its device rules
    don't tell the emitter sizes apart). The only PNP drawn in this design is the 10 x 10 um
    fixed cell, so the extracted netlist is renamed before LVS; counts and nets still match."""
    p = Path(path)
    p.write_text(p.read_text().replace("pnp_10p00x00p42", "pnp_10p00x10p00"))


def lvs(name, subckt, params):
    """netgen LVS of cells/<name>_ext.spice against sim subckt `subckt` with `params`.

    The schematic is the simulated subckt, flattened to PDK devices: devices.spice wrappers
    are replaced by the PDK models with W/L only (areas come from layout).
    """
    sch = CELLS / f"{name}_sch.spice"
    sch.write_text(schematic(subckt, params, name))
    setup = Path(os.environ["PDK_ROOT"]) / "gf180mcuD/libs.tech/netgen/gf180mcuD_setup.tcl"
    tcl = CELLS / f"{name}_lvs.tcl"
    fix_pnp_name(CELLS / f"{name}_ext.spice")
    tcl.write_text(f'lvs "{CELLS}/{name}_ext.spice {name}" "{sch} {name}" {setup} {CELLS}/{name}_lvs.out\nquit\n')
    p = subprocess.run(["netgen", "-batch", "source", str(tcl)], capture_output=True, text=True)
    res = re.findall(r"Final result: (.*)", (CELLS / f"{name}_lvs.out").read_text())
    return res[-1] if res else "no result"


def schematic(subckt, params, name):
    """Flatten a sim/cells subckt to nfet_03v3/pfet_03v3 instances, as a subckt named `name`."""
    import itertools
    text = "\n".join(f.read_text() for f in sorted(SIM.glob("*.spice")))   # every sim cell netlist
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
            elif cell in ("pnp_10p00x10p00", "ppolyf_u"):
                params = " ".join(f"{k}={ev(v, e)}" for k, v in kv.items())
                out.append(f"X{prefix}{t[0]} {' '.join(nets)} {cell} {params}".rstrip())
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
    # start from an empty cell: `load` would otherwise read the previous .mag and the new
    # geometry would be painted on top of the old
    for f in CELLS.glob(f"{name}.*"):
        f.unlink()
    run_magic([f"addpath {dv.GEN}", f"addpath {CELLS}"] + build(), f"{name}_build")
    drc, whys = check(name)
    if name.startswith("mom"):
        print("C:", capacitance(name))
    print("DRC:", drc)
    for w in whys[:20]: print("  ", w[:200])
    _, subckt, params = CELLDEFS[name]
    if subckt:
        print("LVS:", lvs(name, subckt, params))
