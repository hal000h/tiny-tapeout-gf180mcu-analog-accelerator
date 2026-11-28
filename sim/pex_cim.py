#!/usr/bin/env python3
"""Post-layout simulation of the dot product (cim4) from its extracted layout.

Uses layout/analog/cells/cim4_pex.spice (Magic extraction with parasitic C) in place of the
ideal cim4 in tb_cim.spice. Writes results/cim_pex_summary.csv.
Usage: python pex_cim.py [--corners=typical,ff] [--temps=27,85]
"""
import argparse, itertools, os, re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import run, analyse, pexfix

HERE = Path(__file__).resolve().parent
CELLS = HERE.parent / "layout" / "analog" / "cells"


def netlist():
    """Extracted cim4 renamed to cim4_pex, with probe-able names for y and the unit nodes."""
    t = (CELLS / "cim4_pex.spice").read_text().replace(" **FLOATING", "")
    t = pexfix.own_junctions(t)   # Magic double-counts some S/D areas (see pexfix)
    t = t.replace("XH3/b", "y")
    t = re.sub(r"XU(\d)/A", r"c\1", t)
    t = re.sub(r"\S*/\S*", lambda m: m.group(0).replace("/", "_"), t)
    return t.replace(".subckt cim4 ", ".subckt cim4_pex ").replace(".ends cim4", ".ends cim4_pex")


def tb_text():
    s = (HERE / "tb" / "tb_cim.spice").read_text()
    s = s.replace(".include header.spice", ".include header.spice\n.include cim4_pex.spice")
    return s.replace(" vdd vdd 0 cim4\n", " vdd vdd 0 cim4_pex\n")


def job(corner, temp):
    d = run.WORK / f"pex_cim_{corner}_{temp}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "cim4_pex.spice").write_text(netlist())
    return run.run("pex_cim", corner, temp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corners", default="typical")
    ap.add_argument("--temps", default="27")
    a = ap.parse_args()
    combos = list(itertools.product(a.corners.split(","), [int(t) for t in a.temps.split(",")]))
    tb = HERE / "tb" / "tb_pex_cim.spice"
    tb.write_text(tb_text())
    try:
        with ThreadPoolExecutor(max_workers=os.cpu_count()) as ex:
            outs = list(ex.map(lambda ct: job(*ct), combos))
    finally:
        tb.unlink(missing_ok=True)
    run.RESULTS.mkdir(exist_ok=True)
    summary = analyse.cim(outs, run.RESULTS)
    for f in ("cim_summary.csv", "cim_points.csv"):
        (run.RESULTS / f).rename(run.RESULTS / f.replace("cim", "cim_pex"))
    for r in summary:
        print(f"{r['corner']:8s} {r['temp']:4d} step {r['step_mV']:.1f} mV offset {r['offset_mV']:.2f} mV "
              f"inl {r['inl_max_mV']:.2f} mV sense step {r['sense_step_mV']:.1f} mV sense inl {r['sense_inl_max_mV']:.2f} mV")


if __name__ == "__main__":
    main()
