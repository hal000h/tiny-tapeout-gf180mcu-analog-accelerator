#!/usr/bin/env python3
"""Post-layout simulation of the StrongARM comparator (sa).

Runs tb_sa.spice with layout/analog/cells/sa_pex.spice (Magic extraction with parasitic
C; S/D areas per device, see pexfix.py) in place of sa_comp; the instance is built by port name. Writes results/sa_pex.csv.
Usage: python pex_sa.py [--corners=typical,ff] [--temps=27,85]
"""
import argparse, itertools, os, re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import run, analyse, pexfix

HERE = Path(__file__).resolve().parent
CELLS = HERE.parent / "layout" / "analog" / "cells"
NETS = {"inp": "inp", "inn": "inn", "clk": "clk", "qp": "qp", "qn": "qn", "vdd": "vdd", "vss": "0"}   # sa port -> testbench net


def netlist():
    t = (CELLS / "sa_pex.spice").read_text().replace(" **FLOATING", "")
    t = pexfix.own_junctions(t)   # Magic's lumped S/D areas are wrong here (see pexfix)
    return re.sub(r"\S*/\S*", lambda m: m.group(0).replace("/", "_"), t)


def tb_text(ports):
    s = (HERE / "tb" / "tb_sa.spice").read_text()
    s = s.replace(".include header.spice", ".include header.spice\n.include sa_pex.spice")
    return s.replace("XC inp inn clk qp qn vdd 0 sa_comp\n", "XC " + " ".join(NETS[p] for p in ports) + " sa\n")


def job(corner, temp):
    d = run.WORK / f"pex_sa_{corner}_{temp}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "sa_pex.spice").write_text(netlist())
    return run.run("pex_sa", corner, temp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corners", default="typical")
    ap.add_argument("--temps", default="27")
    a = ap.parse_args()
    combos = list(itertools.product(a.corners.split(","), [int(t) for t in a.temps.split(",")]))
    text = netlist().replace("\n+", " ")
    ports = [p for p in re.search(r"^\.subckt sa (.*)$", text, re.M).group(1).split() if "=" not in p]
    tb = HERE / "tb" / "tb_pex_sa.spice"
    tb.write_text(tb_text(ports))
    try:
        with ThreadPoolExecutor(max_workers=os.cpu_count()) as ex:
            outs = list(ex.map(lambda ct: job(*ct), combos))
    finally:
        tb.unlink(missing_ok=True)
    run.RESULTS.mkdir(exist_ok=True)
    analyse.sa(outs, run.RESULTS)
    (run.RESULTS / "sa.csv").rename(run.RESULTS / "sa_pex.csv")


if __name__ == "__main__":
    main()
