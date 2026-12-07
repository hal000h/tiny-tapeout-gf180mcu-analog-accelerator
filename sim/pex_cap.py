#!/usr/bin/env python3
"""Post-layout simulation of the capacitor array (cap8) from the extracted layout.

Runs every tb_cap.spice case except e0p (which scales the schematic's unit capacitance)
with layout/analog/cells/cap8_pex.spice (Magic extraction with parasitic C; S/D areas per
device, see pexfix.py) in place of cap8; the units' signal plates (XU<k>/A) are renamed
u<k> and the shared node (XD/a) y, and the instance is built by port name. Writes
results/cap_pex.csv, keeping the pre-layout cap.csv.
Usage: python pex_cap.py [--corners=typical,ff] [--temps=27,85]
"""
import argparse, itertools, os, re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import run, analyse, pexfix

HERE = Path(__file__).resolve().parent
CELLS = HERE.parent / "layout" / "analog" / "cells"


def netlist():
    t = (CELLS / "cap8_pex.spice").read_text().replace(" **FLOATING", "")
    t = pexfix.own_junctions(t)   # Magic double-counts some S/D areas (see pexfix)
    t = re.sub(r"XU(\d)/A\b", r"u\1", t)
    t = re.sub(r"XD/a\b", "y", t)
    t = re.sub(r"\S*/\S*", lambda m: m.group(0).replace("/", "_"), t)
    return t.replace(".subckt cap8 ", ".subckt cap8_pex ").replace(".ends cap8", ".ends cap8_pex")


def tb_text(ports):
    s = (HERE / "tb" / "tb_cap.spice").read_text()
    s = s.replace(".include header.spice", ".include header.spice\n.include cap8_pex.spice")
    old = re.search(r"^XA .* cap8 cu=\{cu\}$", s, re.M).group(0)
    return s.replace(old, "XA " + " ".join("0" if p == "vss" else p for p in ports) + " cap8_pex")


def job(case, corner, temp):
    d = run.WORK / f"pex_cap_{case}_{corner}_{temp}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "cap8_pex.spice").write_text(netlist())
    return run.run(f"pex_cap:{case}", corner, temp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corners", default="typical")
    ap.add_argument("--temps", default="27")
    a = ap.parse_args()
    combos = list(itertools.product(a.corners.split(","), [int(t) for t in a.temps.split(",")]))
    cases = [c for c in run.CASES["cap"] if c != "e0p"]
    run.CASES["pex_cap"] = run.CASES["cap"]
    text = netlist().replace("\n+", " ")
    ports = [p for p in re.search(r"^\.subckt cap8_pex (.*)$", text, re.M).group(1).split() if "=" not in p]
    tb = HERE / "tb" / "tb_pex_cap.spice"
    tb.write_text(tb_text(ports))
    try:
        with ThreadPoolExecutor(max_workers=os.cpu_count()) as ex:
            outs = list(ex.map(lambda x: job(x[0], *x[1]), itertools.product(cases, combos)))
    finally:
        tb.unlink(missing_ok=True)
    # analyse.cap reads the case from the work directory name (cap_<case>_...)
    outs = [(c, t, d.with_name(d.name.replace("pex_cap_", "cap_")), log) for c, t, d, log in outs]
    keep = (run.RESULTS / "cap.csv").read_bytes() if (run.RESULTS / "cap.csv").exists() else None
    analyse.cap(outs, run.RESULTS)
    (run.RESULTS / "cap.csv").rename(run.RESULTS / "cap_pex.csv")
    if keep is not None:
        (run.RESULTS / "cap.csv").write_bytes(keep)


if __name__ == "__main__":
    main()
