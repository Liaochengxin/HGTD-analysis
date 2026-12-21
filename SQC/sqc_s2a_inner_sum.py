#!/usr/bin/env python3
"""S2a dV(I) with edge pads excluded from the SQC column sum.

Variants (pad list per column c, 15 pads = r=0..14):
  sum13 : drop r=0 and r=14  (the 1st and 15th pad of the column) -> x15/13
  sum11 : drop r=0,1,13,14 (inner two rows on each side)          -> x15/11

The column sum is rescaled to full-column equivalent current (x15/n), so the
same per-pad thresholds as the full sum15 / CQC comparison apply.

Pairing, quality cuts and crossing conventions follow
sqc_cqc_shift_diagnostics.py (serial-matched version). Results are
temperature-corrected: dv = V_SQC - (V_CQC - 1.1*(Tp-Tn)), Tn = 20 C.

Output: shift_diagnostics/serial_matched/plots/s2a_dV_vs_I_inner_sum.png
        shift_diagnostics/serial_matched/tables/s2a_dv_vs_i_inner_sums.csv
"""

import csv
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
    BATCHES, N_COLS, THR_COL_UA, THR_PAD_UA, TEMP_COEF,
    common_grid, column_sum, is_hard_short, load_cqc_channels, load_plan,
    load_sqc_pads, v_at_i, vbd_cross,
)

OUT_PLOTS = HERE / "shift_diagnostics" / "serial_matched" / "plots"
OUT_TABLES = HERE / "shift_diagnostics" / "serial_matched" / "tables"
ISO = [0.01, 0.02, 0.03, 0.05, 0.1, 0.2, 0.3, 0.5, 1.0]
BATCH_COLORS = {"1st": "#2a78d6", "2nd": "#d55d00", "3rd": "#008859"}
VARIANTS = {
    "sum13": lambda c: [c + N_COLS * r for r in range(1, 13 + 1)],  # drop r=0,14
    "sum11": lambda c: [c + N_COLS * r for r in range(2, 12 + 1)],  # drop r=0,1,13,14
}


def atlas_tag(ax, extra=None, x=0.04, y=0.95, dx=0.155):
    ax.text(x, y, "ATLAS", transform=ax.transAxes, fontsize=12,
            fontweight="bold", fontstyle="italic", va="top")
    ax.text(x + dx, y, "work in progress", transform=ax.transAxes,
            fontsize=9, va="top")
    if extra:
        ax.text(x, y - 0.09, extra, transform=ax.transAxes, fontsize=9, va="top")


def resolve_sqc_dir(sqc_root, lot, wafer, pos):
    lots = {lot, f"B{int(lot.lstrip('Bb'))}"} if lot[1:].isdigit() else {lot}
    for lot_name in lots:
        for name in {f"{wafer}_P{pos}", f"W{int(wafer.lstrip('Ww'))}_P{pos}"}:
            cand = sqc_root / lot_name / name
            if cand.is_dir():
                return cand
    return None


def sensor_dvI(meta, tag, cfg, rows):
    """Append per-(variant, column, current) rows for one sensor."""
    sqc_dir = resolve_sqc_dir(cfg["sqc"], meta["lot"], meta["wafer"], meta["pos"])
    if sqc_dir is None:
        print(f"  [missing SQC ] {meta['label']}")
        return
    pads = load_sqc_pads(sqc_dir)
    chans = load_cqc_channels(cfg["cqc"] / meta["cqc_loc"], meta["cqc_serial"])
    if len(chans) < N_COLS:
        print(f"  [CQC channels ] {meta['label']}: {len(chans)}/15")
        if not chans:
            return

    # quality flags (same cuts as the serial-matched diagnostic)
    pad_hard = {}
    for idx, (v, i) in pads.items():
        val, _ = vbd_cross(v, i, THR_PAD_UA * 1e-6)
        pad_hard[idx] = (not math.isfinite(val) or val < 100.0
                         or is_hard_short(v, i))
    ch_ok, ch_vat = {}, {}
    for c, (v, i) in chans.items():
        val, _ = vbd_cross(v, i, THR_COL_UA * 1e-6)
        hard = (not math.isfinite(val) or val < 100.0
                or is_hard_short(v, i, THR_COL_UA * 1e-6))
        ch_ok[c] = not hard
        ch_vat[c] = {f: v_at_i(v, i, f * N_COLS * 1e-6) for f in ISO}

    term = TEMP_COEF * (meta["tp"] - meta["tn"])

    # pad 113 single-pad comparison vs its column channel (per-pad currents)
    c113 = (113 - 1) % N_COLS + 1
    if 113 in pads and not pad_hard[113] and ch_ok.get(c113):
        v113, i113 = pads[113]
        for f in ISO:
            vs = v_at_i(v113, i113, f * 1e-6)
            vc = ch_vat[c113].get(f, math.nan)
            if math.isfinite(vs) and math.isfinite(vc):
                rows.append({"variant": "pad113", "sensor": meta["label"],
                             "batch": tag, "col": c113, "Ipad_uA": f,
                             "Tp": meta["tp"], "Tn": meta["tn"],
                             "dvI_raw": f"{vs - vc:.4f}",
                             "dvI_corr": f"{vs - vc + term:.4f}"})

    for vname, plist_of in VARIANTS.items():
        scale = N_COLS / len(plist_of(1))
        for c in range(1, N_COLS + 1):
            plist = plist_of(c)
            if not ch_ok.get(c, False):
                continue
            if any(p not in pads or pad_hard[p] for p in plist):
                continue
            grid = common_grid(pads, plist)
            if grid is None or grid.size < 10:
                continue
            isum = column_sum(pads, plist, grid) * scale
            ok = np.isfinite(isum)
            if ok.sum() < 10:
                continue
            vv, ii = grid[ok], isum[ok]
            for f in ISO:
                vs = v_at_i(vv, ii, f * N_COLS * 1e-6)
                vc = ch_vat[c].get(f, math.nan)
                if math.isfinite(vs) and math.isfinite(vc):
                    rows.append({"variant": vname, "sensor": meta["label"],
                                 "batch": tag, "col": c, "Ipad_uA": f,
                                 "Tp": meta["tp"], "Tn": meta["tn"],
                                 "dvI_raw": f"{vs - vc:.4f}",
                                 "dvI_corr": f"{vs - vc + term:.4f}"})


def med(x):
    return float(np.median(x)) if len(x) else math.nan


def num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return math.nan
    return v


def main():
    if "--reuse" in sys.argv and (OUT_TABLES / "s2a_dv_vs_i_inner_sums.csv").is_file():
        with (OUT_TABLES / "s2a_dv_vs_i_inner_sums.csv").open(newline="") as fh:
            rows = list(csv.DictReader(fh))
        print(f"reused rows: {len(rows)}")
    else:
        rows = []
        for tag in ["1st", "2nd", "3rd"]:
            cfg = BATCHES[tag]
            metas = list(load_plan(cfg["plan"]))
            print(f"[{tag}] {len(metas)} sensors")
            for meta in metas:
                sensor_dvI(meta, tag, cfg, rows)
        print(f"rows: {len(rows)}")

        with (OUT_TABLES / "s2a_dv_vs_i_inner_sums.csv").open("w",
                                                              newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["variant", "sensor", "batch",
                                               "col", "Ipad_uA", "Tp", "Tn",
                                               "dvI_raw", "dvI_corr"])
            w.writeheader()
            w.writerows(rows)

    three_panel_figure(rows)
    three_panel_figure(rows, col_ok=lambda c: 2 <= c <= 14,
                       variants=("sum13", "pad113"), suffix="_ring1",
                       title_extra="one edge ring excluded (columns 2-14), ")
    b07_split_figure(rows)
    b07_split_figure(rows, col_ok=lambda c: 2 <= c <= 14,
                     variants=("sum13", "pad113"), suffix="_ring1",
                     title_extra="one edge ring excluded (columns 2-14), ")


def three_panel_figure(rows, col_ok=None, suffix="", title_extra="",
                       variants=("sum13", "sum11", "pad113")):
    """Three-batch three-panel dV(I) figure (optionally column-restricted)."""
    rows = [r for r in rows if col_ok is None or col_ok(int(r["col"]))]
    # aggregate corrected medians per (variant, batch, current)
    agg = {}
    for r in rows:
        key = (r["variant"], r["batch"], float(r["Ipad_uA"]))
        agg.setdefault(key, []).append(float(r["dvI_corr"]))

    # pad 113 (single pad vs its CQC channel / 15), computed alongside
    agg113 = {}
    for r in rows:
        if r["variant"] != "pad113":
            continue
        agg113.setdefault(("pad113", r["batch"], float(r["Ipad_uA"])), []).append(
            float(r["dvI_corr"]))

    # full sum15 reference (corrected) from the tempref table (CSV only)
    ref = {}
    with (OUT_TABLES / "s2a_dv_vs_i_tempref.csv").open(newline="") as fh:
        for r in csv.DictReader(fh):
            ref[(r["batch"], float(r["Ipad_uA"]))] = float(r["median_corr_V"])

    n = len(variants)
    fig, axes = plt.subplots(1, n, figsize=(5.6 * n + 0.5, 5.0))
    summary = []
    ybounds = ([], [])
    titles = {"sum13": "SQC sum of inner 13 pads ($\\times$15/13) vs CQC",
              "sum11": "SQC sum of inner 11 pads ($\\times$15/11) vs CQC",
              "pad113": "SQC pad 113 (single pad) vs CQC/15"}
    panels = [(v, agg113 if v == "pad113" else agg, axes[i], titles[v])
              for i, v in enumerate(variants)]
    for (vname, data, ax, lab) in panels:
        for tag in ["1st", "2nd", "3rd"]:
            xs, m, lo, hi = [], [], [], []
            for f in ISO:
                d = data.get((vname, tag, f) if vname else (tag, f), [])
                if len(d) < 5:
                    continue
                xs.append(f)
                m.append(med(d))
                lo.append(float(np.percentile(d, 16)))
                hi.append(float(np.percentile(d, 84)))
                ybounds[0].append(lo[-1])
                ybounds[1].append(hi[-1])
                if vname:
                    rv = ref.get((tag, f), math.nan)
                    summary.append({"variant": vname, "batch": tag,
                                    "Ipad_uA": f, "n": len(d),
                                    "median_corr_V": f"{m[-1]:.3f}",
                                    "q16_V": f"{lo[-1]:.3f}",
                                    "q84_V": f"{hi[-1]:.3f}",
                                    "sum15_ref_corr_V": f"{rv:.3f}"})
            if not xs:
                continue
            c = BATCH_COLORS[tag]
            ax.fill_between(xs, lo, hi, color=c, alpha=0.15)
            ax.plot(xs, m, "o-", color=c, lw=1.8,
                    label=tag if ax is axes[0] else None)
        ax.axhline(0, color="0.5", lw=0.8, ls=":")
        ax.set_xscale("log")
        ax.set_xticks([1e-2, 1e-1, 1.0])
        ax.set_xticklabels(["$10^{-2}$", "$10^{-1}$", "$1$"], fontsize=8)
        ax.set_xlabel("current per pad [$\\mu$A]")
        ax.set_ylabel("$\\Delta V(I)$")
        ax.set_title(lab, fontsize=10, loc="right")
    if ybounds:
        for ax_ in axes:
            ax_.set_ylim(min(ybounds[0]) - 1, max(ybounds[1]) + 1)
    axes[0].legend(fontsize=9, title="batch", title_fontsize=8)
    axes[-1].text(0.98, 0.04,
                 "$\\Delta V(I)$ = $V_{SQC}$(I/pad) $-$ $V_{CQC}$(I/pad)\n"
                 "T-corr.: CQC $-$1.1 V/$\\degree$C$\\times$(Tp$-$20), SQC at 20$\\degree$C",
                 transform=axes[-1].transAxes, fontsize=7, ha="right",
                 va="bottom",
                 bbox=dict(fc="white", ec="0.7", alpha=0.85, pad=2.0))
    atlas_tag(axes[0], extra="median, 16-84% band")
    fig.suptitle("S2a: SQC vs CQC iso-current offset "
                 f"({title_extra}per-pad currents matched, "
                 "T-corrected to 20$\\degree$C; unit: V)",
                 y=0.98, fontsize=12)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    out_png = OUT_PLOTS / f"s2a_dV_vs_I_inner_sum{suffix}.png"
    fig.savefig(out_png, dpi=150)
    print(f"saved {out_png}")

    with (OUT_TABLES / f"s2a_dv_vs_i_inner_sums_summary{suffix}.csv").open(
            "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["variant", "batch", "Ipad_uA", "n",
                                           "median_corr_V", "q16_V", "q84_V",
                                           "sum15_ref_corr_V"])
        w.writeheader()
        w.writerows(summary)
    for vname in VARIANTS:
        line = [f"{vname} {f:g}uA: " + "  ".join(
            f"{tag} {med(agg.get((vname, tag, f), [])):+.2f}" for tag in
            ["1st", "2nd", "3rd"]) for f in [0.5, 1.0]]
        print("  " + " | ".join(line))




def b07_split_figure(rows, col_ok=None, suffix="", title_extra="",
                     variants=("sum13", "sum11", "pad113")):
    """1st batch only, split into lot B07 vs everything else (T-corrected).

    col_ok: optional predicate on column number (1..15) to restrict columns.
    """
    colors = {"B07": "#d62728", "excl. B07": "#2a78d6"}
    rows = [r for r in rows if col_ok is None or col_ok(int(r["col"]))]

    def group(sensor):
        return "B07" if sensor.split("-")[1] == "B07" else "excl. B07"

    agg, agg113, sens = {}, {}, {"B07": set(), "excl. B07": set()}
    for r in rows:
        if r["batch"] != "1st":
            continue
        g = group(r["sensor"])
        sens[g].add(r["sensor"])
        agg.setdefault((r["variant"], g, float(r["Ipad_uA"])), []).append(
            float(r["dvI_corr"]))
    for r in rows:
        if r["variant"] != "pad113":
            continue
        agg113.setdefault(("pad113", group(r["sensor"]), float(r["Ipad_uA"])),
                          []).append(float(r["dvI_corr"]))

    n = len(variants)
    fig, axes = plt.subplots(1, n, figsize=(5.6 * n + 0.5, 5.0))
    ybounds = ([], [])
    titles = {"sum13": "SQC sum of inner 13 pads ($\\times$15/13) vs CQC",
              "sum11": "SQC sum of inner 11 pads ($\\times$15/11) vs CQC",
              "pad113": "SQC pad 113 (single pad) vs CQC/15"}
    panels = [(v, agg113 if v == "pad113" else agg, axes[i], titles[v])
              for i, v in enumerate(variants)]
    summary = []
    for (vname, data, ax, lab) in panels:
        for g in colors:
            xs, m, lo, hi = [], [], [], []
            for f in ISO:
                d = data.get((vname, g, f) if vname else (g, f), [])
                if len(d) < 5:
                    continue
                xs.append(f)
                m.append(med(d))
                lo.append(float(np.percentile(d, 16)))
                hi.append(float(np.percentile(d, 84)))
                ybounds[0].append(lo[-1])
                ybounds[1].append(hi[-1])
                summary.append({"group": g, "variant": vname or "pad113",
                                "Ipad_uA": f, "n_cols_or_sensors": len(d),
                                "n_sensors": len(sens[g]),
                                "median_corr_V": f"{m[-1]:.3f}",
                                "q16_V": f"{lo[-1]:.3f}", "q84_V": f"{hi[-1]:.3f}"})
            if not xs:
                continue
            c = colors[g]
            ax.fill_between(xs, lo, hi, color=c, alpha=0.15)
            ax.plot(xs, m, "o-", color=c, lw=1.8,
                    label=f"{g} ({len(sens[g])} sensors)")
        ax.axhline(0, color="0.5", lw=0.8, ls=":")
        ax.set_xscale("log")
        ax.set_xticks([1e-2, 1e-1, 1.0])
        ax.set_xticklabels(["$10^{-2}$", "$10^{-1}$", "$1$"], fontsize=8)
        ax.set_xlabel("current per pad [$\\mu$A]")
        ax.set_ylabel("$\\Delta V(I)$")
        ax.set_title(lab, fontsize=10, loc="right")
    if ybounds:
        for ax_ in axes:
            ax_.set_ylim(min(ybounds[0]) - 1, max(ybounds[1]) + 1)
    axes[0].legend(fontsize=9, title="batch", title_fontsize=8)
    axes[-1].text(0.98, 0.04,
                 "$\\Delta V(I)$ = $V_{SQC}$(I/pad) $-$ $V_{CQC}$(I/pad)\n"
                 "T-corr.: CQC $-$1.1 V/$\\degree$C$\\times$(Tp$-$20), SQC at 20$\\degree$C",
                 transform=axes[-1].transAxes, fontsize=7, ha="right",
                 va="bottom",
                 bbox=dict(fc="white", ec="0.7", alpha=0.85, pad=2.0))
    atlas_tag(axes[0], extra="median, 16-84% band")
    fig.suptitle("S2a: 1st batch split by lot — B07 vs excluding B07 "
                 f"({title_extra}edge pads excluded, T-corrected to 20$\\degree$C)",
                 y=0.98, fontsize=12)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    out_png = OUT_PLOTS / f"s2a_dV_vs_I_1stB07_split{suffix}.png"
    fig.savefig(out_png, dpi=150)
    print(f"saved {out_png}")

    with (OUT_TABLES / f"s2a_dv_vs_i_1stB07_split{suffix}.csv").open("w",
                                                            newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["group", "variant", "Ipad_uA",
                                           "n_cols_or_sensors", "n_sensors",
                                           "median_corr_V", "q16_V", "q84_V"])
        w.writeheader()
        w.writerows(summary)
    for vname, key in [("sum13", ("sum13", "B07", 0.5)),
                       ("sum13", ("sum13", "excl. B07", 0.5))]:
        print(f"  {vname} @0.5uA {key[1]}: {med(agg.get(key, [])):+.2f} V")
    for g in colors:
        print(f"  pad113 @0.05uA {g}: {med(agg113.get(('pad113', g, 0.05), [])):+.2f} V | "
              f"@0.5uA: {med(agg113.get(('pad113', g, 0.5), [])):+.2f} V")


if __name__ == "__main__":
    main()
