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


VARIANTS = {0: (250e-15, 250e-15), 1: (500e-15, 250e-15), 2: (250e-15, 500e-15), 3: (250e-15, 1000e-15)}


def dlite(outs, results: Path):
    """Parse RESULT lines per variant; derive injection, transfer gain/offset/INL and hold droop.

    gain_ideal = C1/(C1+C2) ignores switch and follower parasitics.
    """
    pat = re.compile(r"(\w+)=([-+0-9.eE]+)")
    summary, per_point = [], []
    fig, ax = plt.subplots(1, 3, figsize=(13, 4))
    for corner, temp, d, stdout in outs:
        allpts = [{k: float(v) for k, v in pat.findall(l)} for l in stdout.splitlines() if l.startswith("RESULT")]
        for var, (c1, c2) in VARIANTS.items():
            pts = [p for p in allpts if int(p.get("var", 0)) == var]
            if not pts:
                continue
            vin = np.array([p["vin"] for p in pts])
            vy = np.array([p["vy_post"] for p in pts])
            inj = np.array([p["inj_x"] for p in pts])
            droop = np.array([p["droop_y"] for p in pts])  # V per 1 ms; differenced in ngspice for resolution
            k, off = np.polyfit(vin, vy, 1)
            inl = vy - (k * vin + off)
            vs = np.array([p["vs_post"] for p in pts])  # at the SENSE pad, through the follower
            ks, offs = np.polyfit(vin, vs, 1)
            inls = vs - (ks * vin + offs)
            for p, i, dr, e in zip(pts, inj, droop, inl):
                per_point.append(dict(corner=corner, temp=temp, var=var, vin=p["vin"], vx_post=p["vx_post"],
                                      vy_post=p["vy_post"], inj_mV=i * 1e3, droop_mV_per_ms=dr * 1e3,
                                      inl_mV=e * 1e3, vy_rst_mV=p["vy_rst"] * 1e3))
            summary.append(dict(corner=corner, temp=temp, var=var, ratio=f"{c1/250e-15:g}:{c2/250e-15:g}",
                                gain_ideal=c1 / (c1 + c2), gain=k, offset_mV=off * 1e3,
                                inl_max_mV=np.abs(inl).max() * 1e3,
                                inj_min_mV=inj.min() * 1e3, inj_max_mV=inj.max() * 1e3,
                                droop_absmax_mV_per_ms=np.abs(droop).max() * 1e3,
                                sense_gain=ks, sense_offset_V=offs, sense_inl_max_mV=np.abs(inls).max() * 1e3))
            if corner == "typical" and temp == 27:
                lab = f"var {var} ({c1/250e-15:g}:{c2/250e-15:g})"
                ax[0].plot(vin, inl * 1e3, ".-", lw=1, label=lab)
                ax[1].plot(vin, inj * 1e3, ".-", lw=1, label=lab)
                ax[2].semilogy(vin, np.maximum(np.abs(droop) * 1e3, 1e-6), ".-", lw=1, label=lab)
    for a, t, y in zip(ax, ["Share transfer INL (typical 27C)", "Sample switch injection on C1",
                            "C2 hold droop over 1 ms"], ["mV", "mV", "|mV| per ms"]):
        a.set_title(t, fontsize=10); a.set_xlabel("vin (V)"); a.set_ylabel(y); a.grid(alpha=.3)
    ax[0].legend(fontsize=7); fig.tight_layout(); fig.savefig(results / "dlite.png", dpi=130)
    _write(results / "dlite_points.csv", per_point)
    _write(results / "dlite_summary.csv", summary)
    return summary


def sf(outs, results: Path):
    """Source follower DC transfer: gain/offset/INL over the C2 range (0-1.6 V) per pull-up."""
    rows = []
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    for corner, temp, d, _ in outs:
        for f in sorted(d.glob("out_sf_*")):
            rpu = f.name.split("_sf_")[1]
            vg, vo = np.loadtxt(f, unpack=True)
            m = vg <= 1.6
            k, off = np.polyfit(vg[m], vo[m], 1)
            inl = vo[m] - (k * vg[m] + off)
            rows.append(dict(corner=corner, temp=temp, rpu=rpu, gain=k, offset_V=off,
                             inl_max_mV=np.abs(inl).max() * 1e3, vout_at_0=vo[0], vout_at_1p6=vo[m][-1]))
            lab = f"{corner} {temp}C {rpu}"
            ax[0].plot(vg, vo, lw=1, label=lab)
            ax[1].plot(vg[m], inl * 1e3, lw=1, label=lab)
    ax[0].set_title("Follower out at pad vs gate", fontsize=10); ax[0].set_xlabel("V(C2) (V)"); ax[0].set_ylabel("V(pad) (V)")
    ax[1].set_title("INL over 0-1.6 V", fontsize=10); ax[1].set_xlabel("V(C2) (V)"); ax[1].set_ylabel("mV")
    for a in ax: a.grid(alpha=.3)
    ax[1].legend(fontsize=5, ncol=2); fig.tight_layout(); fig.savefig(results / "sf.png", dpi=130)
    _write(results / "sf.csv", rows)
    return rows


def ro(outs, results: Path):
    """Ring oscillator: frequency, divider check (ratio should be 4) and supply current vs VDD."""
    pat = re.compile(r"(\w+)=([-+0-9.eE]+)")
    rows = []
    for corner, temp, d, stdout in outs:
        for l in stdout.splitlines():
            if l.startswith("RESULT"):
                p = {k: float(v) for k, v in pat.findall(l)}
                rows.append(dict(corner=corner, temp=temp, vdd=p["vdd"], f_ro_MHz=p["f_ro"] / 1e6,
                                 div_ratio=p["ratio"], i_avg_uA=-p["iavg"] * 1e6))
    for r in rows:  # supply sensitivity per corner/temp, from the 3.0 and 3.6 V points
        pts = {x["vdd"]: x["f_ro_MHz"] for x in rows if x["corner"] == r["corner"] and x["temp"] == r["temp"]}
        r["df_dvdd_pct_per_V"] = (pts[3.6] - pts[3.0]) / 0.6 / pts[3.3] * 100
    _write(results / "ro.csv", rows)
    return rows


def roc(outs, results: Path):
    """Custom-transistor ring oscillator: as ro(), written to roc.csv."""
    rows = ro(outs, results)
    (results / "ro.csv").rename(results / "roc.csv")
    return rows


def top(outs, results: Path, name="top"):
    """Top-level mode checks: one row per RESULT line, plus pass/fail against simple expectations.

    Writes results/<name>.csv (tb_top_ro uses name="top_ro").
    """
    pat = re.compile(r"(\w+)=([-+0-9.eE]+)")
    rows = []
    for corner, temp, d, stdout in outs:
        for l in stdout.splitlines():
            if l.startswith("RESULT"):
                p = {k: float(v) for k, v in pat.findall(l)}
                c = int(p.pop("case"))
                checks = {1: lambda p: 0 < p["r_loop"] < 3000,
                      2: lambda p: 0.2 < p["v_sense"] < 3.1,
                      3: lambda p: abs(p[f"vy{int(p['var'])}"] - 1.0) < 0.01 and 1.5 < p["v_sense"] < 2.3,
                      4: lambda p: abs(p["v_y"] - 1.0) < 0.01 and 1.5 < p["v_sense"] < 2.3,
                      6: lambda p: abs(p["v_sense"]) < 0.05,
                      7: lambda p: abs(p["v_h"] - 1.0) < 0.01 and 1.5 < p["v_sense"] < 2.3,
                      8: lambda p: 0.5 < p["v_sense"] < 0.85,
                      9: lambda p: abs(p["v_y"] - 1.0) < 0.01 and 1.5 < p["v_sense"] < 2.3,
                      12: lambda p: p["uo2_fgt"] > 3.0 and p["uo2_flt"] < 0.3,
                      13: lambda p: p["o4_sampled"] < 0.3 and all(1e-4 < p[f"t{k}"] < 30 for k in range(4, 8)),
                      10: lambda p: abs(p["v_y4"] - 1.0) < 0.01 and p["v_g0"] < 0.1 and p["v_g4"] > 3.2
                                    and 1.5 < p["v_sense"] < 2.3,
                      5: lambda p: 0.4e6 < p["f_uo0"] < 1.5e6,
                      11: lambda p: 0.6e6 < p["f_uo3"] < 2.5e6 and p["uo0_swing"] < 0.1,
                      14: lambda p: 2e-6 < p["per10"] < 20e-6,
                      15: lambda p: p["o2_share"] < 0.3 and 0.5e-6 < p["t"] < 6e-6}
                try:
                    ok = checks[c](p)
                except KeyError:  # a measurement that ngspice could not make counts as a fail
                    ok = False
                rows.append(dict(corner=corner, temp=temp, case=c, ok=ok,
                                 values=" ".join(f"{k}={v:.4g}" for k, v in p.items())))
    _write(results / f"{name}.csv", rows)
    return rows


def cim(outs, results: Path, vin=1.0):
    """Dot product: V(y) and V(sense) per S, read with SHARE still on (and, for comparison,
    after SHARE opens); a linear fit vs S gives the step and INL."""
    pat = re.compile(r"(\w+)=([-+0-9.eE]+)")
    rows, summary = [], []
    for corner, temp, d, stdout in outs:
        pts = [{k: float(v) for k, v in pat.findall(l)} for l in stdout.splitlines() if l.startswith("RESULT")]
        S = np.array([p["s"] for p in pts]); vy = np.array([p["vy"] for p in pts]); vs = np.array([p["vs"] for p in pts])
        k, off = np.polyfit(S, vy, 1); ks, offs = np.polyfit(S, vs, 1)
        vyo = np.array([p["vy_off"] for p in pts]); ko, offo = np.polyfit(S, vyo, 1)
        for p, e in zip(pts, vy - (k * S + off)):
            rows.append(dict(corner=corner, temp=temp, s=int(p["s"]), vy=p["vy"], vs=p["vs"], inl_mV=e * 1e3,
                             vy_after_share_off=p["vy_off"]))
        summary.append(dict(corner=corner, temp=temp, step_mV=k * 1e3, ideal_step_mV=vin / 4 * 1e3,
                            offset_mV=off * 1e3, inl_max_mV=np.abs(vy - (k * S + off)).max() * 1e3,
                            sense_step_mV=ks * 1e3, sense_inl_max_mV=np.abs(vs - (ks * S + offs)).max() * 1e3,
                            inl_after_share_off_mV=np.abs(vyo - (ko * S + offo)).max() * 1e3))
    _write(results / "cim_points.csv", rows)
    _write(results / "cim_summary.csv", summary)
    return summary


def ret(outs, results: Path):
    """Retention variants: held voltage after sampling and its change over 1 ms (mV/ms),
    per variant and FORCE parking voltage."""
    pat = re.compile(r"(\w+)=([-+0-9.eE]+)")
    rows = []
    for corner, temp, d, stdout in outs:
        for l in stdout.splitlines():
            if l.startswith("RESULT"):
                p = {k: float(v) for k, v in pat.findall(l)}
                for k in range(4):
                    rows.append(dict(corner=corner, temp=temp, vpark=p["vpark"], var=k, v_held=p[f"h{k}"],
                                     drift_mV_per_ms=p[f"d{k}"]))
    _write(results / "ret.csv", rows)
    return rows


def dlmos(outs, results: Path):
    """MOS-capacitor D-lite: share ratio V(y)/V_in at each V_in (a MOM 1:1 cell gives ~0.5)."""
    pat = re.compile(r"(\w+)=([-+0-9.eE]+)")
    rows = []
    for corner, temp, d, stdout in outs:
        for l in stdout.splitlines():
            if l.startswith("RESULT"):
                p = {k: float(v) for k, v in pat.findall(l)}
                rows.append(dict(corner=corner, temp=temp, vin=p["vin"], vx_pre=p["vx_pre"],
                                 vy_share=p["vy_share"], ratio=p["vy_share"] / p["vin"],
                                 v_sense=p["vs_share"]))
    _write(results / "dlmos.csv", rows)
    return rows


def sa(outs, results: Path):
    """StrongARM comparator: decision correct (qn high for dv > 0, qp for dv < 0), clock-to-
    output delay and kickback onto inn, per common mode and input difference."""
    pat = re.compile(r"(\w+)=([-+0-9.eE]+)")
    rows = []
    for corner, temp, d, stdout in outs:
        for l in stdout.splitlines():
            if l.startswith("RESULT"):
                p = {k: float(v) for k, v in pat.findall(l)}
                hi, lo = (p["qn"], p["qp"]) if p["dv"] > 0 else (p["qp"], p["qn"])
                rows.append(dict(corner=corner, temp=temp, vcm=p["vcm"], dv_mV=p["dv"] * 1e3,
                                 correct=hi > 3.0 and lo < 0.3, delay_ns=p.get("tdel", float("nan")) * 1e9,
                                 kick_mV=p["kick_mv"]))
    _write(results / "sa.csv", rows)
    return rows


def lt(outs, results: Path):
    """Leakage timers: time from release to each detector edge, per direction (falling: sampled
    VDD then f = 0; rising: sampled 0 then f = VDD). Missing = beyond 1000 s."""
    pat = re.compile(r"(\w+)=([-+0-9.eE]*)")
    rows = []
    for corner, temp, d, stdout in outs:
        for l in stdout.splitlines():
            if l.startswith("RESULT"):
                p = dict(pat.findall(l))
                f = lambda k: float(p[k]) if p.get(k) else float("nan")
                def t(k):                     # the fine (30 s) run's value when it reached it
                    fine = f(f"f{k}")
                    return fine if fine == fine else f(f"t{k}")
                rows.append(dict(corner=corner, temp=temp, direction="rising" if p["dir"] == "1" else "falling",
                                 h0_sampled=f("h0i"), h3_sampled=f("h3i"),
                                 **{f"t{k}_s": t(k) for k in range(4)}))
    _write(results / "lt.csv", rows)
    return rows


def mma(outs, results: Path):
    """Mismatch array: V(y) after sharing unit k with the reference (ideal C/(2C+Cp))."""
    pat = re.compile(r"(\w+)=([-+0-9.eE]+)")
    rows = []
    for corner, temp, d, stdout in outs:
        for l in stdout.splitlines():
            if l.startswith("RESULT"):
                p = {k: float(v) for k, v in pat.findall(l)}
                rows.append(dict(corner=corner, temp=temp, unit=int(p["k"]), v_charged=p["vy_chg"],
                                 v_shared=p["vy"], ratio=p["vy"] / p["vy_chg"], v_sense=p["vs"]))
    _write(results / "mma.csv", rows)
    return rows


DEVS = {0: ("n", 1.0, 0.28), 1: ("n", 10.0, 1.0), 2: ("p", 1.0, 0.28), 3: ("p", 10.0, 1.0)}


def devs(outs, results: Path, vdd=3.3, rscope=10e6):
    """Diode-connected devices: I from the rext drop, V from SENSE; constant-current Vth and Kelvin error.

    Device current is corrected for both scope inputs (rscope on each pin), as the bench analysis
    must do: without it the SENSE probe current swamps the subthreshold region.
    """
    rows = []
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    for corner, temp, d, _ in outs:
        for k, (typ, w, l) in DEVS.items():
            for tag, r, rext in (("lo", "10k", 1e4), ("hi", "1meg", 1e6)):
                cols = np.loadtxt(d / f"out_{tag}dev{k}", unpack=True)  # wrdata: x,y pairs per vector
                awg, fpin, spin, node = cols[0], cols[1], cols[3], cols[5 + 2 * k]
                i_chip = (awg - fpin) / rext - fpin / rscope   # into the FORCE pin
                i_probe = spin / rscope                        # leaves the node via SENSE + scope
                vgs = spin if typ == "n" else vdd - spin
                ia = i_chip - i_probe if typ == "n" else -i_chip + i_probe
                kel = np.abs(spin - node)
                on = ia > 1e-9
                rows.append(dict(corner=corner, temp=temp, dev=f"{typ} {w:g}/{l:g}", rext=r,
                                 i_max_uA=ia.max() * 1e6, vth_cc_V=_vth_cc(vgs, ia, w, l),
                                 kelvin_err_max_mV=kel[on].max() * 1e3 if on.any() else np.nan,
                                 force_drop_max_mV=np.abs(fpin - node)[on].max() * 1e3 if on.any() else np.nan))
                if corner == "typical" and temp == 27:
                    m = ia > 0
                    ax[0].semilogy(vgs[m], ia[m], lw=1, label=f"{typ} {w:g}/{l:g} rext={r}")
                    ax[1].plot(ia[m] * 1e6, kel[m] * 1e3, lw=1, label=f"{typ} {w:g}/{l:g} rext={r}")
    ax[0].set_title("Measured |Id| vs |Vgs| (typical 27C)", fontsize=10); ax[0].set_xlabel("|Vgs| from SENSE (V)"); ax[0].set_ylabel("|Id| (A)")
    ax[1].set_title("Kelvin error |V(sense pin) - V(node)|", fontsize=10); ax[1].set_xlabel("|Id| (uA)"); ax[1].set_ylabel("mV")
    for a in ax: a.grid(alpha=.3); a.legend(fontsize=6)
    fig.tight_layout(); fig.savefig(results / "devs.png", dpi=130)
    _write(results / "devs.csv", rows)
    return rows


DEVS2 = {0: ("n", 2.0, 1.0), 1: ("n", 2.0, 1.0), 2: ("p", 2.0, 1.0), 3: ("p", 2.0, 1.0), 4: ("q", 0, 0), 5: ("r", 0, 0)}


def devs2(outs, results: Path, vdd=3.3, rscope=10e6):
    """MODE 5 array: pairs -> constant-current Vth; PNP -> V_EB at 1 uA and 10 uA; resistor ->
    R from the slope of V vs I. Currents corrected for both probes, as in devs()."""
    rows = []
    for corner, temp, d, _ in outs:
        for k, (typ, w, l) in DEVS2.items():
            cols = np.loadtxt(d / f"out_lodev{k}", unpack=True)
            awg, fpin, spin, node = cols[0], cols[1], cols[3], cols[5 + 2 * k]
            i = (awg - fpin) / 1e4 - fpin / rscope - spin / rscope      # into the device node
            row = dict(corner=corner, temp=temp, slot=k, kind=typ)
            if typ in "np":
                vgs = spin if typ == "n" else vdd - spin
                row["vth_cc_V"] = _vth_cc(vgs, i if typ == "n" else -i, w, l)
            elif typ == "q":
                m = i > 0
                row["veb_1uA_V"] = float(np.interp(np.log(1e-6), np.log(i[m]), spin[m]))
                row["veb_10uA_V"] = float(np.interp(np.log(1e-5), np.log(i[m]), spin[m]))
            else:
                m = (i > 1e-6) & (spin < 2.5)
                row["r_kohm"] = float(np.polyfit(i[m], spin[m], 1)[0] / 1e3)
            row["kelvin_err_max_mV"] = float(np.abs(spin - node)[i > 1e-9].max() * 1e3) if (i > 1e-9).any() else float("nan")
            rows.append(row)
    keys = sorted({k for r in rows for k in r}, key=lambda k: ["corner", "temp", "slot", "kind"].index(k) if k in ("corner", "temp", "slot", "kind") else 9)
    for r in rows:
        for k in keys: r.setdefault(k, "")
    _write(results / "devs2.csv", [{k: r[k] for k in keys} for r in rows])
    return rows


def _vth_cc(vgs, i, w, l, i0=100e-9):
    """Constant-current threshold: |Vgs| where |Id| = i0 * W/L (NaN if not crossed)."""
    target = i0 * w / l
    m = np.isfinite(i) & (i > 0)
    vg, ii = vgs[m], i[m]
    order = np.argsort(ii)
    vg, ii = vg[order], ii[order]
    if ii.size < 2 or not (ii[0] < target < ii[-1]):
        return np.nan
    return float(np.interp(np.log(target), np.log(ii), vg))


def _write(path: Path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        for r in rows:
            w.writerow({k: (f"{v:.6g}" if isinstance(v, float) else v) for k, v in r.items()})


def cap(outs, results: Path):
    """Capacitor array, one row per corner/temp.
    Mismatch oscillator: period (8 periods) per unit code (e0..e7, e8 = no unit); d_k = per_k - per_none
    is proportional to C_k, and the 'e0p' case (every unit's MOM capacitance 1 % larger) gives
    the measured sensitivity (ideally ~0.0098: the 5 fF unit parasitic doesn't scale). Dot product: time t_S from share to the detector edge, its
    step per S, and the worst deviation from a straight-line fit, in steps."""
    pat = re.compile(r"(\w+)=([-+0-9.eE]+)")
    by = {}
    for corner, temp, d, stdout in outs:
        case = d.name.split("_")[1]
        for l in stdout.splitlines():
            if l.startswith("RESULT"):
                by.setdefault((corner, temp), {})[case] = {k: float(v) for k, v in pat.findall(l)}
    rows = []
    for (corner, temp), r in by.items():
        g = lambda c, k: r.get(c, {}).get(k, float("nan"))
        none = g("e8", "per")
        dk = [g(f"e{k}", "per") - none for k in range(8)]
        ts = np.array([g(f"s{n}", "t") for n in range(5)])
        fit = np.polyfit(range(5), ts, 1) if np.all(np.isfinite(ts)) else (float("nan"), float("nan"))
        resid = ts - np.polyval(fit, range(5)) if np.all(np.isfinite(ts)) else ts * float("nan")
        rows.append(dict(corner=corner, temp=temp, per_none_s=none, per_u0_s=g("e0", "per"),
                         f_u0_hz=1 / g("e0", "per"), d_spread=(max(dk) - min(dk)) / np.mean(dk),
                         sens_1pct=(g("e0p", "per") - none) / dk[0] - 1, pre_w_s=g("e0", "prew"),
                         vtop=g("e0", "vtop"),
                         **{f"t_s{n}": ts[n] for n in range(5)}, step_s=fit[0],
                         inl_steps=float(np.max(np.abs(resid)) / fit[0]),
                         **{f"vy_s{n}": g(f"s{n}", "vy") for n in range(5)}))
    _write(results / "cap.csv", rows)
    return rows
