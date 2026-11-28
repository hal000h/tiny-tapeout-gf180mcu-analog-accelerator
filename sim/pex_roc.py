#!/usr/bin/env python3
"""Post-layout simulation of the custom-transistor ring oscillator (roc).

Runs tb_roc.spice with layout/analog/cells/roc_pex.spice (Magic extraction with parasitic
C; S/D areas per device, see pexfix.py) in place of ro_c; the instance is built by port name. Writes results/roc_pex.csv.
Usage: python pex_roc.py [--corners=typical,ff] [--temps=27,85]
"""
import argparse, itertools, os, re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import run, analyse, pexfix

HERE = Path(__file__).resolve().parent
CELLS = HERE.parent / "layout" / "analog" / "cells"
NETS = {"en": "en", "out": "out", "vdd": "vdd", "vss": "0"}   # roc port -> testbench net


def netlist():
    t = (CELLS / "roc_pex.spice").read_text().replace(" **FLOATING", "")
    t = pexfix.own_junctions(t)   # Magic's lumped S/D areas are wrong here (see pexfix)
    return re.sub(r"\S*/\S*", lambda m: m.group(0).replace("/", "_"), t)


def tb_text(ports):
    s = (HERE / "tb" / "tb_roc.spice").read_text()
    s = s.replace(".include header.spice", ".include header.spice\n.include roc_pex.spice")
    return s.replace("XRO en out vdd 0 ro_c\n", "XRO " + " ".join(NETS[p] for p in ports) + " roc\n")


def job(corner, temp):
    d = run.WORK / f"pex_roc_{corner}_{temp}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "roc_pex.spice").write_text(netlist())
    return run.run("pex_roc", corner, temp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corners", default="typical")
    ap.add_argument("--temps", default="27")
    a = ap.parse_args()
    combos = list(itertools.product(a.corners.split(","), [int(t) for t in a.temps.split(",")]))
    text = netlist().replace("\n+", " ")
    ports = [p for p in re.search(r"^\.subckt roc (.*)$", text, re.M).group(1).split() if "=" not in p]
    tb = HERE / "tb" / "tb_pex_roc.spice"
    tb.write_text(tb_text(ports))
    try:
        with ThreadPoolExecutor(max_workers=os.cpu_count()) as ex:
            outs = list(ex.map(lambda ct: job(*ct), combos))
    finally:
        tb.unlink(missing_ok=True)
    run.RESULTS.mkdir(exist_ok=True)
    analyse.roc(outs, run.RESULTS)
    (run.RESULTS / "roc.csv").rename(run.RESULTS / "roc_pex.csv")


if __name__ == "__main__":
    main()
