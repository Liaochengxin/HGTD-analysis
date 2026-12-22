#!/usr/bin/env python3
"""S2a dV(I) with temperature-correction reference overlay.

Reads serial_matched/tables/{s1_column_table.csv,s2_pad113_table.csv},
computes per-row T-corrected iso-current offsets
    dvI_corr = dvI + 1.1 V/C x (Tp - Tn)      (Tn = 20 C for all rows)
and plots raw vs corrected medians (16-84% bands) per batch.

Output: serial_matched/plots/s2a_dV_vs_I_tempref.png
        serial_matched/tables/s2a_dv_vs_i_tempref.csv
The audit-linked s2a_dV_vs_I.png is left untouched.
"""

import csv
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import to_rgba
import mplhep
import numpy as np

mplhep.style.use("ATLAS")

HERE = Path(__file__).resolve().parent
TDIR = HERE / "shift_diagnostics" / "serial_matched" / "tables"
PDIR = HERE / "shift_diagnostics" / "serial_matched" / "plots"
ISO = [0.03, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0]
BATCH_COLORS = {"1st": "#2a78d6", "2nd": "#d55d00", "3rd": "#008859"}


def atlas_tag(ax, extra=None, x=0.04, y=0.95, dx=0.155):
    ax.text(x, y, "ATLAS", transform=ax.transAxes, fontsize=12,
            fontweight="bold", fontstyle="italic", va="top")
    ax.text(x + dx, y, "work in progress", transform=ax.transAxes,
            fontsize=9, va="top")
    if extra:
        ax.text(x, y - 0.09, extra, transform=ax.transAxes, fontsize=9, va="top")


def num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return math.nan
    return v


def load(path, variant):
    """-> per batch: {I: (raw[], corr[], term[])}"""
    out = {}
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            b = r["batch"]
            term = 1.1 * (num(r["Tp"]) - num(r["Tn"]))
            if not math.isfinite(term):
                continue
            for f in ISO:
                v = num(r.get(f"dvI_{f:g}", ""))
                if math.isfinite(v):
                    out.setdefault(b, {}).setdefault(f, ([], [], []))
                    out[b][f][0].append(v)
                    out[b][f][1].append(v + term)
                    out[b][f][2].append(term)
    return out


def med(x):
    return float(np.median(x)) if x else math.nan


def main():
    col = load(TDIR / "s1_column_table.csv", "sum15")
    p113 = load(TDIR / "s2_pad113_table.csv", "pad113")

    fig, axes = plt.subplots(1, 2, figsize=(12.5, 5.2))
    rows_out = []
    terms_all = []
    for ax, data, lab in [(axes[0], col, "SQC sum15 vs CQC"),
                          (axes[1], p113, "SQC pad 113 vs CQC/15")]:
        for tag in ["1st", "2nd", "3rd"]:
            d = data.get(tag, {})
            xs, m_raw, m_corr, lo_c, hi_c = [], [], [], [], []
            for f in ISO:
                if f not in d or len(d[f][0]) < 5:
                    continue
                raw, corr, term = d[f]
                xs.append(f)
                m_raw.append(med(raw))
                m_corr.append(med(corr))
                lo_c.append(float(np.percentile(corr, 16)))
                hi_c.append(float(np.percentile(corr, 84)))
                rows_out.append({"variant": lab.split()[1], "batch": tag,
                                 "Ipad_uA": f, "n": len(raw),
                                 "median_raw_V": f"{med(raw):.3f}",
                                 "median_corr_V": f"{med(corr):.3f}",
                                 "q16_corr_V": f"{lo_c[-1]:.3f}",
                                 "q84_corr_V": f"{hi_c[-1]:.3f}"})
            if not xs:
                continue
            c = BATCH_COLORS[tag]
            terms = [t for f in xs for t in d[f][2]]
            terms_all += terms
            ax.fill_between(xs, lo_c, hi_c, color=c, alpha=0.15)
            ax.plot(xs, m_corr, "o-", color=c, lw=1.8,
                    label=f"{tag}" if ax is axes[0] else None)
        ax.axhline(0, color="0.5", lw=0.8, ls=":")
        ax.set_xscale("log")
        ax.set_xticks([0.03, 0.1, 0.2, 0.5, 1.0, 2.0])
        ax.set_xticklabels(["0.03", "0.1", "0.2", "0.5", "1", "2"], fontsize=8)
        ax.set_xlabel("equivalent per-pad current [$\\mu$A]")
        ax.set_ylabel("$\\Delta V(I)$ [V]")
        ax.set_title(lab, fontsize=10, loc="right")

    axes[0].legend(fontsize=9, title="batch", title_fontsize=8)
    tmed, tmin, tmax = med(terms_all), min(terms_all), max(terms_all)
    axes[0].text(0.98, 0.04,
                 "T-corrected to 20$\\degree$C:\n"
                 "CQC $-$ 1.1 V/$\\degree$C $\\times$ (Tp$-$20), "
                 f"median +{tmed:.2f} V\n(range +{tmin:.2f} to +{tmax:.2f} V); "
                 "SQC at 20$\\degree$C",
                 transform=axes[0].transAxes, fontsize=8, ha="right", va="bottom",
                 bbox=dict(fc="white", ec="0.7", alpha=0.85, pad=2.5))
    atlas_tag(axes[0], extra="median, 16-84% band")
    fig.suptitle("S2a: iso-current offset (temperature-corrected to 20$\\degree$C)",
                 y=0.98, fontsize=12)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    out_png = PDIR / "s2a_dV_vs_I_tempref.png"
    fig.savefig(out_png, dpi=150)
    print(f"saved {out_png}")

    out_csv = TDIR / "s2a_dv_vs_i_tempref.csv"
    with open(out_csv, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows_out[0].keys()))
        w.writeheader()
        w.writerows(rows_out)
    print(f"saved {out_csv}")
    print(f"T-term: median +{tmed:.2f} V, range +{tmin:.2f} .. +{tmax:.2f} V")
    for tag in ["1st", "2nd", "3rd"]:
        d = col.get(tag, {})
        f = 0.5
        if f in d:
            print(f"  {tag} sum15 @0.5uA: raw {med(d[f][0]):+.2f} -> corr {med(d[f][1]):+.2f} V")


if __name__ == "__main__":
    main()
