#!/usr/bin/env python3
"""Regenerate the per-sensor example-curve figures (s0) with the SQC column
sum EXCLUDING the two edge pads of the column (inner 13 pads, r=1..13).

Curves per sensor (per-pad current scale, raw measured values):
  - SQC pad 113 (single, center pad)
  - SQC inner-13 pads sum / 13        (edge pads r=0,14 excluded)
  - CQC channel of column 8 / 15      (15 pads in parallel)
Pairing and quality flags follow the serial-matched diagnostic conventions.

Output overwrites: shift_diagnostics/serial_matched/plots/s0_example_curves_*.png
"""

import math
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import mplhep
import numpy as np

mplhep.style.use("ATLAS")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from sqc_cqc_shift_diagnostics import (  # noqa: E402
    BATCHES, N_COLS, THR_PAD_UA, is_hard_short, load_cqc_channels, load_plan,
    load_sqc_pads, vbd_cross,
)

OUT_PLOTS = HERE / "shift_diagnostics" / "serial_matched" / "plots"
BATCH_COLORS = {"1st": "#2a78d6", "2nd": "#d55d00", "3rd": "#008859"}
C113 = (113 - 1) % N_COLS + 1            # column of pad 113 (= 8)


def atlas_tag(ax, extra=None, x=0.04, y=0.95, dx=0.155):
    ax.text(x, y, "ATLAS", transform=ax.transAxes, fontsize=12,
            fontweight="bold", fontstyle="italic", va="top")
    ax.text(x + dx, y, "work in progress", transform=ax.transAxes,
            fontsize=9, va="top")
    if extra:
        ax.text(x, y - 0.09, extra, transform=ax.transAxes, fontsize=9,
                va="top")


def resolve_sqc_dir(sqc_root, lot, wafer, pos):
    lots = {lot, f"B{int(lot.lstrip('Bb'))}"} if lot[1:].isdigit() else {lot}
    for lot_name in lots:
        for name in {f"{wafer}_P{pos}", f"W{int(wafer.lstrip('Ww'))}_P{pos}"}:
            cand = sqc_root / lot_name / name
            if cand.is_dir():
                return cand
    return None


def make_figure(meta, tag, pads):
    fig, ax = plt.subplots(figsize=(7, 5.5))

    # single center pad
    if 113 in pads:
        v, i = pads[113]
        ax.semilogy(v, i * 1e6, color="0.35", lw=1.2,
                    label="SQC pad 113 (single)")

    # inner-13 pads sum / 13 (edge pads of the column excluded)
    inner = [C113 + 15 * r for r in range(1, 14)]  # col 8, rows r=1..13 (edge r=0,14 excluded)
    good = [p for p in inner if p in pads]
    hard = 0
    for p in list(good):
        val, _ = vbd_cross(pads[p][0], pads[p][1], THR_PAD_UA * 1e-6)
        if not math.isfinite(val) or val < 100.0 or is_hard_short(*pads[p]):
            good.remove(p)
            hard += 1
    if good:
        v0 = min(pads[p][0][-1] for p in good)
        grids, totals, cur = None, None, None
        for p in good:
            v, i = pads[p]
            if grids is None:
                grids = np.round(v, 4)
            else:
                grids = np.intersect1d(grids, np.round(v, 4))
        grids = grids[grids > 0]
        if grids.size >= 10:
            totals = np.zeros(grids.size)
            for p in good:
                vv, ii = pads[p]
                totals += np.interp(grids, vv, ii, left=0.0, right=0.0)
            keep = grids <= v0 + 1e-6
            if keep.sum() >= 10:
                ax.semilogy(grids[keep], totals[keep] / len(good) * 1e6,
                            color=BATCH_COLORS[tag], lw=1.6,
                            label=f"SQC inner-{len(good)} pads sum / {len(good)}"
                                  f" (edge excl.)")

    return fig, ax, good, hard


def main():
    made = 0
    for tag in ["1st", "2nd", "3rd"]:
        cfg = BATCHES[tag]
        for meta in load_plan(cfg["plan"]):
            sqc_dir = resolve_sqc_dir(cfg["sqc"], meta["lot"],
                                      meta["wafer"], meta["pos"])
            if sqc_dir is None:
                print(f"  [missing SQC ] {meta['label']}")
                continue
            pads = load_sqc_pads(sqc_dir)
            chans = load_cqc_channels(cfg["cqc"] / meta["cqc_loc"],
                                      meta["cqc_serial"])
            if not pads or C113 not in chans:
                print(f"  [missing data ] {meta['label']}")
                continue

            fig, ax, good, hard = make_figure(meta, tag, pads)

            cv, ci = chans[C113]
            ax.semilogy(cv, ci / N_COLS * 1e6, color="crimson", lw=1.6,
                        ls="--", label=f"CQC ch {C113} / 15")
            ax.axhline(THR_PAD_UA, color="0.6", lw=0.7, ls=":")
            ax.text(148, THR_PAD_UA * 1.3,
                    "0.5 $\\mu$A/pad ($\\equiv$7.5 $\\mu$A/col)",
                    fontsize=8, color="0.4")
            ax.set_xlabel("|Bias| [V]")
            ax.set_ylabel("current per pad [$\\mu$A]")
            ax.set_ylim(2e-4, 12)
            atlas_tag(ax, extra=f"{tag} batch, {meta['label']}, "
                                f"Tp={meta['tp']}$\\degree$C")
            ax.legend(fontsize=8, loc=3)
            fig.tight_layout()
            out = OUT_PLOTS / f"s0_example_curves_{tag}_{meta['label']}.png"
            fig.savefig(out, dpi=150)
            plt.close(fig)
            made += 1
            if made % 10 == 0:
                print(f"  ... {made} figures")
    print(f"done: {made} figures")


if __name__ == "__main__":
    main()
