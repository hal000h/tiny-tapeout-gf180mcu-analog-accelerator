"""Junction areas for extracted cells built from separate single-finger transistors.

Magic's ext2spice lumps each node's S/D area and perimeter onto one transistor, and on
some nodes counts one transistor's diffusion twice: every D-lite x node, the cim4 and
mma8 share nodes, the comparator's dp and tail. In the comparator that was 1.7 um^2
(about 2 fF) on one side only and a 40 mV offset; in the MOS-capacitor cell it competes
with the collapsed MOS capacitance at low V_in.

Every transistor in these cells is its own gencell, so each S/D region belongs to one
transistor and gets its own geometry back: ad = as = 0.4205 um * W + 0.0026 um^2 and pd =
ps = 2 * (W + 0.44 um), exactly what Magic extracts for an isolated device here. The one
exception is the follower PMOS (4 fingers sharing diffusion, the only pfet with l = 0.5
um): it keeps Magic's values.
"""
import re

UNIT = {"": 1, "u": 1e-6, "n": 1e-9, "p": 1e-12, "m": 1e-3}


def _val(s):
    m = re.fullmatch(r"([0-9.eE+-]+)([unpm]?)", s)
    return float(m.group(1)) * UNIT[m.group(2)]


def area(w):
    return 0.4205e-6 * w + 0.0026e-12


def perim(w):
    return 2 * (w + 0.44e-6)


def shared(line):
    """True for the follower PMOS fingers, whose S/D really is shared."""
    return "pfet_03v3" in line and abs(_val(re.search(r"\bl=(\S+)", line).group(1)) - 0.5e-6) < 1e-9


def own_junctions(text):
    """Rewrite ad/as/pd/ps of every single-finger nfet_03v3 / pfet_03v3 line from its own W."""
    out = []
    for l in text.splitlines():
        if l.startswith("X") and ("nfet_03v3" in l or "pfet_03v3" in l) and not shared(l):
            w = _val(re.search(r"\bw=(\S+)", l).group(1))
            for k, v in (("ad", area(w)), ("as", area(w)), ("pd", perim(w)), ("ps", perim(w))):
                l = re.sub(rf"\b{k}=\S+", f"{k}={v:.6g}", l)
        out.append(l)
    return "\n".join(out) + "\n"
