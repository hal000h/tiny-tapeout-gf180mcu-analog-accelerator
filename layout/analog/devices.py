#!/usr/bin/env python3
"""Generate the PDK transistor cells used by the analog blocks, and read their terminals.

`python devices.py` runs Magic's gf180mcu device generator once per device below and saves
each as gen/<name>.mag. `terminals(name)` parses a saved cell and returns its contact
rectangles in Magic internal units (5 nm): source/drain columns left to right, gate
contacts, and the guard-ring (body) metal.
"""
import re, subprocess, os
from pathlib import Path

HERE = Path(__file__).resolve().parent
GEN = HERE / "gen"
# name: (generator, parameters). W/L in um. nf = fingers (W is per finger in the generator).
DEVICES = {
    "n_1_028":   ("nfet_03v3", "w 1.0 l 0.28 nf 1 guard 0 diffcov 70 topc 0 botc 1"),     # TG small NMOS
    "n_1_028d":  ("nfet_03v3", "w 1.0 l 0.28 nf 1 guard 0 diffcov 70 topc 1 botc 0"),  # DUT n small
    "p_2_028":   ("pfet_03v3", "w 2.0 l 0.28 nf 1 guard 0 diffcov 70 topc 1 botc 0"),     # TG small PMOS
    "p_1_028":   ("pfet_03v3", "w 1.0 l 0.28 nf 1 guard 0 diffcov 70 topc 0 botc 1"),     # DUT p small
    "n_10_1":    ("nfet_03v3", "w 10.0 l 1.0 nf 1 guard 0 diffcov 70 topc 1 botc 0"),     # DUT n large
    "p_10_1":    ("pfet_03v3", "w 10.0 l 1.0 nf 1 guard 0 diffcov 70 topc 0 botc 1"),     # DUT p large
    "n_10_028":  ("nfet_03v3", "w 2.5 l 0.28 nf 4 guard 0 diffcov 70 topc 0 botc 1"),     # TG large NMOS (4 x 2.5 = 10 um)
    "p_20_028":  ("pfet_03v3", "w 5.0 l 0.28 nf 4 guard 0 diffcov 70 topc 1 botc 0"),     # TG large PMOS (4 x 5 = 20 um)
    "n_1_1t":    ("nfet_03v3", "w 1.0 l 1.0 nf 1 guard 0 diffcov 70 topc 0 botc 1"),  # long-L TG NMOS
    "p_2_1t":    ("pfet_03v3", "w 2.0 l 1.0 nf 1 guard 0 diffcov 70 topc 1 botc 0"),  # long-L TG PMOS
    "n_2_1d":    ("nfet_03v3", "w 2.0 l 1.0 nf 1 guard 0 diffcov 70 topc 1 botc 0"),  # MODE 5 NMOS pair
    "p_2_1d":    ("pfet_03v3", "w 2.0 l 1.0 nf 1 guard 0 diffcov 70 topc 0 botc 1"),  # MODE 5 PMOS pair
    "q_pnp10":   ("pnp_10p00x10p00", ""),                                         # MODE 5 vertical PNP
    "r_pp20":    ("ppolyf_u", "w 1.0 l 20.0 guard 0"),   # MODE 5 poly resistor; the PDK guard ring's p+ sits 0.27 um from the body's (PP.2 needs 0.4)
    "n_8_8c":    ("nfet_03v3", "w 8.0 l 8.0 nf 1 guard 0 diffcov 70 topc 1 botc 0"),  # MOS capacitor (dl4)
    "n_1_028i":  ("nfet_03v3", "w 1.0 l 0.28 nf 1 guard 0 diffcov 70 topc 1 botc 0"),  # custom RO inverter NMOS (gate contact up)
    "p_2_028i":  ("pfet_03v3", "w 2.0 l 0.28 nf 1 guard 0 diffcov 70 topc 0 botc 1"),  # custom RO inverter PMOS (gate contact down)
    "n_2_028i":  ("nfet_03v3", "w 2.0 l 0.28 nf 1 guard 0 diffcov 70 topc 1 botc 0"),  # custom RO buffer NMOS
    "p_4_028i":  ("pfet_03v3", "w 4.0 l 0.28 nf 1 guard 0 diffcov 70 topc 0 botc 1"),  # custom RO buffer PMOS
    "n_4_05s":   ("nfet_03v3", "w 4.0 l 0.5 nf 1 guard 0 diffcov 70 topc 1 botc 0"),   # comparator input pair
    "n_4_028s":  ("nfet_03v3", "w 4.0 l 0.28 nf 1 guard 0 diffcov 70 topc 1 botc 0"),  # comparator tail
    "p_1_028i":  ("pfet_03v3", "w 1.0 l 0.28 nf 1 guard 0 diffcov 70 topc 0 botc 1"),  # comparator reset PMOS
    "p_16_05":   ("pfet_03v3", "w 4.0 l 0.5 nf 4 guard 0 diffcov 70 botc 0"),      # follower PMOS (4 x 4 = 16 um)
    "n_2_028":   ("nfet_03v3", "w 2.0 l 0.28 nf 1 guard 0 diffcov 70 topc 0"),     # follower drain switch
    "p_03_10":   ("pfet_03v3", "w 0.3 l 10.0 nf 1 guard 0 diffcov 70 topc 0 botc 1"),  # current-sink reference PMOS (cap8)
    "n_2_4":     ("nfet_03v3", "w 2.0 l 4.0 nf 1 guard 0 diffcov 70 topc 1 botc 0"),    # current-sink mirror diode (cap8)
    "n_1_4":     ("nfet_03v3", "w 1.0 l 4.0 nf 1 guard 0 diffcov 70 topc 1 botc 0"),    # current-sink mirror output (cap8)
}


def generate():
    """Run Magic headless to create every cell in DEVICES under gen/."""
    GEN.mkdir(exist_ok=True)
    lines = ["load scratch", "box 0 0 0 0"]
    for name, (gen, params) in DEVICES.items():
        lines += [f"magic::gencell gf180mcu::{gen} i_{name} {params}",
                  f"set c [instance list celldef i_{name}]", "load $c", f"cellname rename $c {name}",
                  f"save {GEN}/{name}.mag", "load scratch"]
    lines.append("quit -noprompt")
    tcl = GEN / "generate.tcl"
    tcl.write_text("\n".join(lines) + "\n")
    rc = Path(os.environ["PDK_ROOT"]) / "gf180mcuD/libs.tech/magic/gf180mcuD.magicrc"
    subprocess.run(["magic", "-dnull", "-noconsole", "-rcfile", str(rc), str(tcl)],
                   cwd=GEN, check=True, capture_output=True)


def rects(name):
    """{layer: [(x1, y1, x2, y2), ...]} from gen/<name>.mag, in internal units."""
    return read_rects(GEN / f"{name}.mag")


def mag_scale(text):
    """Factor from a .mag file's coordinates to internal units (5 nm).

    Magic writes `magscale 1 N`; with N < 10 it saved on a coarser grid (e.g. 10 nm for N=5).
    """
    for l in text.splitlines():
        if l.startswith("magscale"):
            a, b = l.split()[1:3]
            return 10 * int(a) // int(b)
    return 1


def read_rects(path):
    """{layer: [(x1, y1, x2, y2), ...]} from a .mag file, in internal units."""
    text = Path(path).read_text()
    k = mag_scale(text)
    out, layer = {}, None
    for l in text.splitlines():
        if l.startswith("<< "):
            layer = l[3:-3]
        elif l.startswith("rect ") and layer:
            out.setdefault(layer, []).append(tuple(int(v) * k for v in l.split()[1:5]))
    return out


def labels(name):
    """{label: [(x, y), ...]} from gen/<name>.mag (internal units)."""
    text = (GEN / f"{name}.mag").read_text(); k = mag_scale(text)
    out = {}
    for l in text.splitlines():
        if l.startswith("flabel"):
            t = l.split()
            out.setdefault(t[-1], []).append((k * (int(t[2]) + int(t[4])) // 2, k * (int(t[3]) + int(t[5])) // 2))
    return out


def terminals(name):
    """Terminal contact rectangles: sd (left to right), gate, body ring metal, bbox."""
    r = rects(name)
    sdc = sorted(r.get("ndiffc", []) + r.get("pdiffc", []))
    gate = sorted(r.get("polycontact", []), key=lambda b: b[1])
    body = r.get("psubdiffcont", []) + r.get("nsubdiffcont", [])
    allr = [b for k, v in r.items() if k != "checkpaint" for b in v]  # checkpaint is DRC bookkeeping
    bbox = (min(b[0] for b in allr), min(b[1] for b in allr), max(b[2] for b in allr), max(b[3] for b in allr))
    return {"sd": sdc, "gate": gate, "body": body, "bbox": bbox, "m1": r.get("metal1", [])}


if __name__ == "__main__":
    generate()
    for n in DEVICES:
        t = terminals(n)
        bx = t["bbox"]
        print(f"{n:10s} bbox {(bx[2]-bx[0])*0.005:.2f}x{(bx[3]-bx[1])*0.005:.2f} um  sd={len(t['sd'])} gate={len(t['gate'])} body={len(t['body'])}")
