#!/usr/bin/env python3
"""Post-layout simulation of the leakage timers (lt4) from the extracted layout.

Runs tb_lt.spice with layout/analog/cells/lt4_pex.spice (Magic extraction with parasitic
C; S/D areas per device, see pexfix.py) in place of lt4; the hold nodes (XU<k>/A) are
renamed h<k> and the instance is built by port name. Writes results/lt_pex.csv.
Usage: python pex_lt.py [--corners=typical,ff] [--temps=27,85]
"""
import argparse, itertools, os, re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import run, analyse, pexfix

HERE = Path(__file__).resolve().parent
CELLS = HERE.parent / "layout" / "analog" / "cells"
NETS = {"f": "f", "s": "s", "s_b": "s_b", **{f"q{k}": f"q{k}" for k in range(4)}, "vdd": "vdd", "vss": "0"}


def netlist():
    t = (CELLS / "lt4_pex.spice").read_text().replace(" **FLOATING", "")
    t = pexfix.own_junctions(t)   # Magic double-counts some S/D areas (see pexfix)
    t = re.sub(r"XU(\d)/A", r"h\1", t)
    t = re.sub(r"\S*/\S*", lambda m: m.group(0).replace("/", "_"), t)
    return t.replace(".subckt lt4 ", ".subckt lt4_pex ").replace(".ends lt4", ".ends lt4_pex")


def tb_text(ports):
    s = (HERE / "tb" / "tb_lt.spice").read_text()
    s = s.replace(".include header.spice", ".include header.spice\n.include lt4_pex.spice")
    return s.replace("XT f s s_b q0 q1 q2 q3 vdd 0 lt4\n", "XT " + " ".join(NETS[p] for p in ports) + " lt4_pex\n")


def job(corner, temp):
    d = run.WORK / f"pex_lt_{corner}_{temp}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "lt4_pex.spice").write_text(netlist())
    return run.run("pex_lt", corner, temp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corners", default="typical")
    ap.add_argument("--temps", default="27")
    a = ap.parse_args()
    combos = list(itertools.product(a.corners.split(","), [int(t) for t in a.temps.split(",")]))
    text = netlist().replace("\n+", " ")
    ports = [p for p in re.search(r"^\.subckt lt4_pex (.*)$", text, re.M).group(1).split() if "=" not in p]
    tb = HERE / "tb" / "tb_pex_lt.spice"
    tb.write_text(tb_text(ports))
    try:
        with ThreadPoolExecutor(max_workers=os.cpu_count()) as ex:
            outs = list(ex.map(lambda ct: job(*ct), combos))
    finally:
        tb.unlink(missing_ok=True)
    run.RESULTS.mkdir(exist_ok=True)
    keep = (run.RESULTS / "lt.csv").read_bytes() if (run.RESULTS / "lt.csv").exists() else None
    analyse.lt(outs, run.RESULTS)
    (run.RESULTS / "lt.csv").rename(run.RESULTS / "lt_pex.csv")
    if keep is not None:
        (run.RESULTS / "lt.csv").write_bytes(keep)   # leave the pre-layout results in place


if __name__ == "__main__":
    main()
