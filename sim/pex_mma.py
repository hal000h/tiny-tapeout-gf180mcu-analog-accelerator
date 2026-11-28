#!/usr/bin/env python3
"""Post-layout simulation of the MOM mismatch array (mma8) from its extracted layout.

Uses layout/analog/cells/mma8_pex.spice (Magic extraction with parasitic C) in place of the
ideal mma8 in tb_mma.spice; the shared node (XS/b) is renamed y. Writes results/mma_pex.csv.
Usage: python pex_mma.py [--corners=typical,ff] [--temps=27,85]
"""
import argparse, itertools, os, re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import run, analyse, pexfix

HERE = Path(__file__).resolve().parent
CELLS = HERE.parent / "layout" / "analog" / "cells"


def netlist():
    """Extracted mma8 renamed to mma8_pex, with the shared node named y."""
    t = (CELLS / "mma8_pex.spice").read_text().replace(" **FLOATING", "")
    t = pexfix.own_junctions(t)   # Magic double-counts some S/D areas (see pexfix)
    t = t.replace("XS/b", "y")
    t = re.sub(r"\S*/\S*", lambda m: m.group(0).replace("/", "_"), t)
    return t.replace(".subckt mma8 ", ".subckt mma8_pex ").replace(".ends mma8", ".ends mma8_pex")


def tb_text():
    s = (HERE / "tb" / "tb_mma.spice").read_text()
    s = s.replace(".include header.spice", ".include header.spice\n.include mma8_pex.spice")
    return s.replace(" vdd vdd 0 mma8\n", " vdd vdd 0 mma8_pex\n")


def job(corner, temp):
    d = run.WORK / f"pex_mma_{corner}_{temp}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "mma8_pex.spice").write_text(netlist())
    return run.run("pex_mma", corner, temp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corners", default="typical")
    ap.add_argument("--temps", default="27")
    a = ap.parse_args()
    combos = list(itertools.product(a.corners.split(","), [int(t) for t in a.temps.split(",")]))
    tb = HERE / "tb" / "tb_pex_mma.spice"
    tb.write_text(tb_text())
    try:
        with ThreadPoolExecutor(max_workers=os.cpu_count()) as ex:
            outs = list(ex.map(lambda ct: job(*ct), combos))
    finally:
        tb.unlink(missing_ok=True)
    run.RESULTS.mkdir(exist_ok=True)
    analyse.mma(outs, run.RESULTS)
    (run.RESULTS / "mma.csv").rename(run.RESULTS / "mma_pex.csv")


if __name__ == "__main__":
    main()
