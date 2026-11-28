#!/usr/bin/env python3
"""Post-layout simulation of the D-lite variants from their extracted layouts.

Takes layout/analog/cells/dl<k>_pex.spice (Magic extraction with parasitic C), renames the
internal x/y nets so ngspice can probe them, and runs tb_dlite.spice with the extracted
cell in place of the ideal dlite_core + sf_p. Writes results/dlite_pex_summary.csv.
Usage: python pex.py [--corners typical,ff] [--temps 27,85]
"""
import argparse, itertools, os, re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import run, analyse, pexfix

HERE = Path(__file__).resolve().parent
CELLS = HERE.parent / "layout" / "analog" / "cells"
VARS = {0: "dl0", 1: "dl1", 2: "dl2", 3: "dl3"}


def netlist(cell):
    """Extracted subckt with x/y renamed (Magic names them after the switch pins)."""
    t = (CELLS / f"{cell}_pex.spice").read_text()
    t = pexfix.own_junctions(t)   # Magic double-counts some S/D areas (see pexfix)
    t = t.replace("XTS/b", "x").replace("XTH/b", "y").replace(" **FLOATING", "")  # Magic annotation ngspice rejects
    t = re.sub(r"[^\s]*/[^\s]*", lambda m: m.group(0).replace("/", "_"), t)   # other hierarchical names
    return t


def tb_text(var, cell):
    """tb_dlite with the extracted cell instead of dlite_core + sf_p, fixed to one variant."""
    s = (HERE / "tb" / "tb_dlite.spice").read_text()
    s = s.replace(".include header.spice", f".include header.spice\n.include {cell}_pex.spice")
    s = s.replace("XD pad x y sample sample_b share share_b vdd 0 dlite_core c1={c1v} c2={c2v}\n", "")
    s = s.replace("XSF y sf_out vdd 0 sf_p\n",
                  f"XDL pad sf_out sample sample_b share share_b vdd vdd 0 {cell}\n")
    s = s.replace("v(x)", "v(xdl.x)").replace("v(y)", "v(xdl.y)")
    # one variant: replace the variant loop header with a fixed k
    s = re.sub(r"foreach k 0 1 2 3\n(.*?)foreach v \$vins", f"set k = {var}\nforeach v $vins", s, flags=re.S)
    s = s.replace("end\nend\n.endc", "end\n.endc")
    return s


def job(var, corner, temp):
    """Run one variant at one corner/temperature: the extracted netlist goes next to the
    rendered testbench in its work directory."""
    cell = VARS[var]
    d = run.WORK / f"pex_{cell}_{corner}_{temp}"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{cell}_pex.spice").write_text(netlist(cell))
    return run.run(f"pex_{cell}", corner, temp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corners", default="typical")
    ap.add_argument("--temps", default="27")
    a = ap.parse_args()
    combos = list(itertools.product(a.corners.split(","), [int(t) for t in a.temps.split(",")]))
    jobs = [(v, c, t) for v in VARS for c, t in combos]
    for v in VARS:   # write all testbench files first so parallel renders find them
        (HERE / "tb" / f"tb_pex_{VARS[v]}.spice").write_text(tb_text(v, VARS[v]))
    try:
        with ThreadPoolExecutor(max_workers=os.cpu_count()) as ex:
            outs = list(ex.map(lambda j: job(*j), jobs))
    finally:
        for v in VARS:
            (HERE / "tb" / f"tb_pex_{VARS[v]}.spice").unlink(missing_ok=True)
    # merge per-variant outputs into one result set per corner/temp for analyse.dlite
    merged = {}
    for (corner, temp, d, stdout) in outs:
        merged.setdefault((corner, temp), []).append(stdout)
    res = [(c, t, run.WORK, "\n".join(v)) for (c, t), v in merged.items()]
    run.RESULTS.mkdir(exist_ok=True)
    summary = analyse.dlite(res, run.RESULTS)
    for f in ("dlite_summary.csv", "dlite_points.csv", "dlite.png"):
        (run.RESULTS / f).rename(run.RESULTS / f.replace("dlite", "dlite_pex"))
    for r in summary:
        print(f"{r['corner']:8s} {r['temp']:4d} var {r['var']} gain {r['gain']:.4f} (ideal {r['gain_ideal']:.4f}) "
              f"offset {r['offset_mV']:.2f} mV inl {r['inl_max_mV']:.2f} mV droop {r['droop_absmax_mV_per_ms']:.2f} mV/ms "
              f"sense gain {r['sense_gain']:.4f}")


if __name__ == "__main__":
    main()
