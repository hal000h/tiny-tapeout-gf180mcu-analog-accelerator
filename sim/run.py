#!/usr/bin/env python3
"""Run sim/tb testbenches across gf180mcuD corners and temperatures.

Usage: python run.py {ron,dlite,sf,devs,ro,top,top_ro,cim,ret,devs2,mma,dlmos,roc,sa,lt,top_lt,cap,top_cap} [--quick] [--corners ff,ss] [--temps 27,85] [--no-run]
Writes raw ngspice logs to sim/work/ and CSV/PNG results to sim/results/.
--quick runs only the typical corner at 27 C; --corners/--temps pick a subset;
--no-run re-analyses the logs already in work/ without simulating.
"""
import argparse, csv, itertools, os, re, subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
PDK_NGSPICE = Path(os.environ.get("PDK_ROOT", Path.home() / "eda/pdk")) / "gf180mcuD/libs.tech/ngspice"
NGSPICE = os.environ.get("NGSPICE", str(Path.home() / "eda/env/bin/ngspice"))
CORNERS = ["typical", "ff", "ss", "fs", "sf"]
TEMPS = [-40, 27, 85]
WORK, RESULTS = HERE / "work", HERE / "results"


# Testbenches run once per case: the case's lines replace @@CASE@@ (tb name "<tb>:<case>").
CASES = {"cap": {**{f"e{k}": f".param cen=1 fmode=0 cu=238f " + " ".join(f"x{j}={(k >> j) & 1}" for j in range(4))
                    + " w0=0 w1=0 w2=0 w3=0" for k in range(9)},
                 "e0p": ".param cen=1 fmode=0 cu=240.38f x0=0 x1=0 x2=0 x3=0 w0=0 w1=0 w2=0 w3=0",
                 **{f"s{n}": ".param cen=0 fmode=1 cu=238f x0=1 x1=1 x2=1 x3=1 "
                    + " ".join(f"w{j}={int(j < n)}" for j in range(4)) for n in range(5)}},
         "top_cap": {"e3": ".param ecase=1", "s2": ".param ecase=0"}}


def render(tb: str, corner: str, temp: int) -> Path:
    """Write header + testbench with placeholders filled into work/<tb>_<corner>_<temp>/."""
    tb, _, case = tb.partition(":")
    d = WORK / f"{tb}{'_' + case if case else ''}_{corner}_{temp}"
    d.mkdir(parents=True, exist_ok=True)
    out = d / "out"
    # BJT and resistor models only have typical/ff/ss sections
    corner_br = corner if corner in ("typical", "ff", "ss") else "typical"
    subs = {"@@PDK_NGSPICE@@": str(PDK_NGSPICE), "@@CORNER@@": corner, "@@CORNER_BR@@": corner_br,
            "@@TEMP@@": str(temp), "@@OUT@@": str(out), "@@CASE@@": CASES.get(tb, {}).get(case, "")}
    for name in ("header.spice", f"tb_{tb}.spice"):
        s = (HERE / "tb" / name).read_text()
        for k, v in subs.items():
            s = s.replace(k, v)
        s = s.replace("../cells/", str(HERE / "cells") + "/")
        (d / name).write_text(s)
    return d


def run(tb: str, corner: str, temp: int) -> tuple[str, int, Path, str]:
    """Run one testbench in its work dir; return (corner, temp, dir, stdout)."""
    d = render(tb, corner, temp)
    tb = tb.partition(":")[0]
    log = d / "ngspice.log"
    # One thread per ngspice: runs go in parallel, and ngspice's OpenMP threads busy-wait,
    # so several multi-threaded runs on a full machine slow each other down many times over.
    # ngspice defaults to 2 threads and ignores OMP_NUM_THREADS; it reads .spiceinit from cwd.
    (d / ".spiceinit").write_text("set num_threads=1\n")
    env = dict(os.environ, OMP_NUM_THREADS="1")
    with open(log, "w") as f:  # written as it runs, so progress is visible in work/
        p = subprocess.run([NGSPICE, "-b", f"tb_{tb}.spice"], cwd=d, stdout=f, stderr=subprocess.STDOUT, env=env)
    if p.returncode != 0:   # reported, not raised: one failed run mustn't stop a batch
        print(f"ngspice failed for {tb} {corner} {temp}C, see {log}")
    return corner, temp, d, log.read_text()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tb", choices=["ron", "dlite", "sf", "devs", "ro", "top", "top_ro", "cim", "ret", "devs2", "mma", "dlmos", "roc", "sa", "lt", "top_lt", "cap", "top_cap"])
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--corners", default=",".join(CORNERS))
    ap.add_argument("--temps", default=",".join(map(str, TEMPS)))
    ap.add_argument("--no-run", action="store_true")
    a = ap.parse_args()
    corners, temps = a.corners.split(","), [int(t) for t in a.temps.split(",")]
    combos = [("typical", 27)] if a.quick else list(itertools.product(corners, temps))
    tbs = [f"{a.tb}:{c}" for c in CASES[a.tb]] if a.tb in CASES else [a.tb]
    RESULTS.mkdir(exist_ok=True)
    if a.no_run:
        outs = []
        for tb in tbs:
            for c, t in combos:
                d = WORK / f"{tb.replace(':', '_')}_{c}_{t}"
                outs.append((c, t, d, (d / "ngspice.log").read_text()))
    else:
        with ThreadPoolExecutor(max_workers=os.cpu_count()) as ex:
            outs = list(ex.map(lambda x: run(x[0], *x[1]), itertools.product(tbs, combos)))
    import analyse
    if a.tb in ("top_ro", "top_lt", "top_cap"):
        analyse.top(outs, RESULTS, name=a.tb)
    else:
        getattr(analyse, a.tb)(outs, RESULTS)


if __name__ == "__main__":
    main()
