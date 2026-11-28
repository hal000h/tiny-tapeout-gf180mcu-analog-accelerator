#!/usr/bin/env python3
"""Post-layout simulation of the retention variants (ret4) from their extracted layout.

The extracted subckt lists its ports in a different order from sim/cells/ret.spice, so the
testbench instance is rebuilt by port name. Writes results/ret_pex.csv.
Usage: python pex_ret.py [--corners=typical,ff] [--temps=27,85]
"""
import argparse, itertools, os, re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import run, analyse, pexfix

HERE = Path(__file__).resolve().parent
CELLS = HERE.parent / "layout" / "analog" / "cells"
SCH_PORTS = "vin sense s0 s0_b s1 s1_b s2 s2_b s3 e0 e1 e2 e3 vdd vss".split()


def netlist():
    t = (CELLS / "ret4_pex.spice").read_text().replace(" **FLOATING", "")
    t = pexfix.own_junctions(t)   # Magic double-counts some S/D areas (see pexfix)
    t = re.sub(r"XU(\d)/A", r"h\1", t)
    t = re.sub(r"\S*/\S*", lambda m: m.group(0).replace("/", "_"), t)
    ports = re.search(r"^\.subckt ret4 (.*)$", t, re.M).group(1).split()
    return t.replace(".subckt ret4 ", ".subckt ret4_pex ").replace(".ends ret4", ".ends ret4_pex"), ports


def tb_text(pex_ports):
    s = (HERE / "tb" / "tb_ret.spice").read_text()
    line = re.search(r"^XR (.*) ret4$", s, re.M)
    conn = dict(zip(SCH_PORTS, line.group(1).split()))
    s = s.replace(line.group(0), "XR " + " ".join(conn[p] for p in pex_ports) + " ret4_pex")
    return s.replace(".include header.spice", ".include header.spice\n.include ret4_pex.spice")


def job(corner, temp, text):
    d = run.WORK / f"pex_ret_{corner}_{temp}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "ret4_pex.spice").write_text(text)
    return run.run("pex_ret", corner, temp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corners", default="typical")
    ap.add_argument("--temps", default="27")
    a = ap.parse_args()
    text, ports = netlist()
    tb = HERE / "tb" / "tb_pex_ret.spice"
    tb.write_text(tb_text(ports))
    combos = list(itertools.product(a.corners.split(","), [int(t) for t in a.temps.split(",")]))
    try:
        with ThreadPoolExecutor(max_workers=os.cpu_count()) as ex:
            outs = list(ex.map(lambda ct: job(*ct, text), combos))
    finally:
        tb.unlink(missing_ok=True)
    run.RESULTS.mkdir(exist_ok=True)
    analyse.ret(outs, run.RESULTS)
    (run.RESULTS / "ret.csv").rename(run.RESULTS / "ret_pex.csv")


if __name__ == "__main__":
    main()
