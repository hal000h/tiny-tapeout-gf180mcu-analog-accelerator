"""Post-processing for run.py: one function per testbench, writing CSV + PNG to results/."""
import csv, re
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def _label(corner, temp):
    return f"{corner} {temp}C"


def ron(outs, results: Path):
    """TG on-resistance vs common-mode voltage; CSV of per-corner max/min Ron and a plot."""
    rows, fig = [], plt.figure(figsize=(7, 4))
    for corner, temp, d, _ in outs:
        v, r = np.loadtxt(d / "out_ron.txt", unpack=True)
        plt.plot(v, r / 1e3, label=_label(corner, temp), lw=1)
        rows.append(dict(corner=corner, temp=temp, ron_max_ohm=r.max(), v_at_max=v[r.argmax()],
                         ron_min_ohm=r.min()))
    plt.xlabel("common-mode voltage (V)"); plt.ylabel("Ron (kΩ)")
    plt.title("Transmission gate Ron (wn=1u wp=2u l=0.28u)"); plt.grid(alpha=.3)
    plt.legend(fontsize=6, ncol=3); fig.tight_layout(); fig.savefig(results / "tg_ron.png", dpi=130)
    _write(results / "tg_ron.csv", rows)
    return rows


def dlite(outs, results: Path):
    """Parse RESULT lines; derive injection, transfer gain/offset/INL and hold droop."""
    pat = re.compile(r"(\w+)=([-+0-9.eE]+)")
    summary, per_point = [], []
    fig, ax = plt.subplots(1, 3, figsize=(13, 4))
    for corner, temp, d, stdout in outs:
        pts = [{k: float(v) for k, v in pat.findall(l)} for l in stdout.splitlines() if l.startswith("RESULT")]
        vin = np.array([p["vin"] for p in pts])
        vy = np.array([p["vy_post"] for p in pts])
        inj = np.array([p["inj_x"] for p in pts])
        droop = np.array([p["droop_y"] for p in pts])  # V per 1 ms; differenced in ngspice for resolution
        k, off = np.polyfit(vin, vy, 1)
        inl = vy - (k * vin + off)
        for p, i, dr, e in zip(pts, inj, droop, inl):
            per_point.append(dict(corner=corner, temp=temp, vin=p["vin"], vx_post=p["vx_post"],
                                  vy_post=p["vy_post"], inj_mV=i * 1e3, droop_mV_per_ms=dr * 1e3,
                                  inl_mV=e * 1e3, vy_rst_mV=p["vy_rst"] * 1e3))
        summary.append(dict(corner=corner, temp=temp, gain=k, offset_mV=off * 1e3,
                            inl_max_mV=np.abs(inl).max() * 1e3,
                            inj_min_mV=inj.min() * 1e3, inj_max_mV=inj.max() * 1e3,
                            droop_absmax_mV_per_ms=np.abs(droop).max() * 1e3))
        lab = _label(corner, temp)
        ax[0].plot(vin, inl * 1e3, ".-", lw=1, label=lab)
        ax[1].plot(vin, inj * 1e3, ".-", lw=1, label=lab)
        ax[2].semilogy(vin, np.maximum(np.abs(droop) * 1e3, 1e-6), ".-", lw=1, label=lab)
    for a, t, y in zip(ax, ["Share transfer INL (vs linear fit)", "Sample switch injection on C1",
                            "C2 hold droop over 1 ms"], ["mV", "mV", "|mV| per ms"]):
        a.set_title(t, fontsize=10); a.set_xlabel("vin (V)"); a.set_ylabel(y); a.grid(alpha=.3)
    ax[0].legend(fontsize=6, ncol=2); fig.tight_layout(); fig.savefig(results / "dlite.png", dpi=130)
    _write(results / "dlite_points.csv", per_point)
    _write(results / "dlite_summary.csv", summary)
    return summary


def _write(path: Path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        for r in rows:
            w.writerow({k: (f"{v:.6g}" if isinstance(v, float) else v) for k, v in r.items()})
