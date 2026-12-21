#!/usr/bin/env python3
"""Cross-check: overlay the dV(I) scan crossing points on the example IV curves.

For each example sensor, draws the same curves as s0 (pad 113, inner-13 sum
/13, CQC channel /15) and marks, at every scan current, the voltages where
each side reaches that per-pad current (V_SQC filled circle, V_CQC open
square, thin gray connector = that point's dV). If markers do not sit on the
curves, or a connector is huge where the curves look close, the scan has a
problem. Raw curves, no temperature correction.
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
    BATCH_COLORS, BATCHES, N_COLS, THR_PAD_UA, common_grid, column_sum,
    is_hard_short, load_cqc_channels, load_plan, load_sqc_pads, v_at_i,
)
from sqc_s2a_inner_sum import ISO, atlas_tag  # noqa: E402

OUT_PLOTS = HERE / "shift_diagnostics" / "serial_matched" / "plots"
C113 = (113 - 1) % N_COLS + 1
EXAMPLES = {"1st": "1st-B15-W11-P2", "2nd": "2nd-B31-W15-P1",
            "3rd": "3rd-B10-W10-P1"}


def resolve_sqc_dir(sqc_root, lot, wafer, pos):
    lots = {lot, f"B{int(lot.lstrip('Bb'))}"} if lot[1:].isdigit() else {lot}
    for lot_name in lots:
        for name in {f"{wafer}_P{pos}", f"W{int(wafer.lstrip('Ww'))}_P{pos}"}:
            cand = sqc_root / lot_name / name
            if cand.is_dir():
                return cand
    return None


def main():
    for tag, want in EXAMPLES.items():
        cfg = BATCHES[tag]
        meta = next(m for m in load_plan(cfg["plan"])
                    if m["label"] == want)
        sqc_dir = resolve_sqc_dir(cfg["sqc"], meta["lot"], meta["wafer"],
                                  meta["pos"])
        pads = load_sqc_pads(sqc_dir)
        chans = load_cqc_channels(cfg["cqc"] / meta["cqc_loc"],
                                  meta["cqc_serial"])

        # inner-13 pads (r=1..13), hard pads excluded (same cuts as analysis)
        inner = [C113 + 15 * r for r in range(1, 14)]
        good = []
        for p in inner:
            if p not in pads:
                continue
            val, _ = vbd_cross(pads[p][0], pads[p][1], THR_PAD_UA * 1e-6)
            if math.isfinite(val) and val >= 100.0 \
                    and not is_hard_short(*pads[p]):
                good.append(p)
        grid = common_grid(pads, good)
        isum = column_sum(pads, good, grid) / len(good)   # per-pad average
        ok = np.isfinite(isum)
        vsq = grid[ok], isum[ok]

        cv, ci = chans[C113]
        vcqc = cv, ci / N_COLS

        fig, ax = plt.subplots(figsize=(8.5, 6))
        ax.semilogy(*[np.asarray(v113i) for v113i in
                      [pads[113][0], pads[113][1] * 1e6]],
                    color="0.35", lw=1.1, label="SQC pad 113")
        ax.semilogy(vsq[0], vsq[1] * 1e6, color=BATCH_COLORS[tag], lw=1.6,
                    label=f"SQC inner-13 sum / {len(good)}")
        ax.semilogy(vcqc[0], vcqc[1] * 1e6, color="crimson", lw=1.6, ls="--",
                    label=f"CQC ch {C113} / 15")

        print(f"\n[{meta['label']}]  (raw, no T-corr)")
        print(f"{'I(uA)':>7s} {'V_SQC':>8s} {'V_CQC':>8s} {'dV':>8s}")
        for f in ISO:
            thr_s = f * 1e-6
            thr_c = f * N_COLS * 1e-6
            v_sq = v_at_i(vsq[0], vsq[1], thr_s)
            v_cq = v_at_i(vcqc[0], vcqc[1], thr_c)
            if math.isfinite(v_sq) and math.isfinite(v_cq):
                ax.plot([v_sq], [f * 1e6], "o", ms=7, color=BATCH_COLORS[tag],
                        mec="k", mew=0.6, zorder=5)
                ax.plot([v_cq], [f * 1e6], "s", ms=7, color="none",
                        mec=BATCH_COLORS[tag], mew=1.6, zorder=5)
                ax.plot([v_sq, v_cq], [f * 1e6, f * 1e6], color="0.6",
                        lw=0.8, ls=":", zorder=4)
            print(f"{f:>7g} {v_sq:>8.1f} {v_cq:>8.1f} "
                  f"{(v_sq - v_cq) if math.isfinite(v_sq) and math.isfinite(v_cq) else float('nan'):>8.1f}")

        ax.axhline(THR_PAD_UA, color="0.6", lw=0.7, ls=":")
        ax.set_xlabel("|Bias| [V]")
        ax.set_ylabel("current per pad [$\\mu$A]")
        ax.set_ylim(5e-4, 12)
        atlas_tag(ax, extra=f"{meta['label']}, raw curves + scan points\n"
                            "circle=SQC crossing, square=CQC crossing")
        ax.legend(fontsize=8, loc=3)
        fig.tight_layout()
        out = OUT_PLOTS / f"s2a_crosscheck_{tag}_{want}.png"
        fig.savefig(out, dpi=150)
        plt.close(fig)
        print(f"saved {out}")


if __name__ == "__main__":
    main()
