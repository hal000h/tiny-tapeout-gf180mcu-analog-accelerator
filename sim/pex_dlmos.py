#!/usr/bin/env python3
"""Post-layout simulation of the MOS-capacitor D-lite (dl4) from its extracted layout.

Runs tb_dlmos.spice with layout/analog/cells/dl4_pex.spice (Magic extraction with
parasitic C) in place of dlite_mos_core + sf_p; the instance is built by port name.
Writes results/dlmos_pex.csv.
Usage: python pex_dlmos.py [--corners=typical,ff] [--temps=27,85]
"""
import argparse, itertools, os, re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import run, analyse, pexfix

HERE = Path(__file__).resolve().parent
CELLS = HERE.parent / "layout" / "analog" / "cells"
# dl4 port -> testbench net
NETS = {"vin": "pad", "sense": "sf_out", "sample": "sample", "sample_b": "sample_b", "share": "share",
        "share_b": "share_b", "en": "vdd", "vdd": "vdd", "vss": "0"}


def netlist():
    """Extracted dl4 with x / y named (Magic names them after the switch pins)."""
    t = (CELLS / "dl4_pex.spice").read_text()
    t = pexfix.own_junctions(t)   # Magic double-counts some S/D areas (see pexfix)
    t = t.replace("XTS/b", "x").replace("XTH/b", "y").replace(" **FLOATING", "")
    return re.sub(r"\S*/\S*", lambda m: m.group(0).replace("/", "_"), t)


def tb_text(ports):
    s = (HERE / "tb" / "tb_dlmos.spice").read_text()
    s = s.replace(".include header.spice", ".include header.spice\n.include dl4_pex.spice")
    s = s.replace("XD pad x y sample sample_b share share_b vdd 0 dlite_mos_core\n", "")
    s = s.replace("XSF y sf_out vdd 0 sf_p\n", "XDL " + " ".join(NETS[p] for p in ports) + " dl4\n")
    return s.replace("v(x)", "v(xdl.x)").replace("v(y)", "v(xdl.y)")


def job(corner, temp):
    d = run.WORK / f"pex_dlmos_{corner}_{temp}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "dl4_pex.spice").write_text(netlist())
    return run.run("pex_dlmos", corner, temp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corners", default="typical")
    ap.add_argument("--temps", default="27")
    a = ap.parse_args()
    combos = list(itertools.product(a.corners.split(","), [int(t) for t in a.temps.split(",")]))
    text = netlist().replace("\n+", " ")
    ports = [p for p in re.search(r"^\.subckt dl4 (.*)$", text, re.M).group(1).split() if "=" not in p]
    tb = HERE / "tb" / "tb_pex_dlmos.spice"
    tb.write_text(tb_text(ports))
    try:
        with ThreadPoolExecutor(max_workers=os.cpu_count()) as ex:
            outs = list(ex.map(lambda ct: job(*ct), combos))
    finally:
        tb.unlink(missing_ok=True)
    run.RESULTS.mkdir(exist_ok=True)
    analyse.dlmos(outs, run.RESULTS)
    (run.RESULTS / "dlmos.csv").rename(run.RESULTS / "dlmos_pex.csv")


if __name__ == "__main__":
    main()
