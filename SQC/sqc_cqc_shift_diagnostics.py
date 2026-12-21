#!/usr/bin/env python3
"""SQC vs CQC breakdown-voltage shift diagnostics (S1 / S2 / S3).

Works directly on the raw per-pad SQC sweeps and per-column CQC sweeps:

  SQC : SQC_sample/{1nd,2nd,3nd}_batch_SQC/<lot>/<W>_P<n>/SweepVoltage0/1-{1..225}.csv
  CQC : CQC_sample/CERN/{1nd_batch_100,2nd_batch_95,3nd_batch_125}/<B*_*>/<serial>/<serial>-{1..15}.csv

Sensor pairing / temperatures come from SQC_results/{CERN,IHEP}/<batch>/sensor_plan.csv.

Conventions follow SQC/temp_vbdmin_cross_toIME_v2.C:
  * pad idx (1..225) belongs to probe-card column c = (idx-1) % 15 + 1  (idx = c + 15r)
  * SQC single-pad threshold 0.5 uA, column (CQC) threshold 7.5 uA = 15 x 0.5 uA
  * linear interpolation on the set-voltage column; |V| and |I| for SQC
  * CQC corrected to 20 C:  Vbd - (Tp - 20) * 1.1 ; SQC uses Tn (= 20.0 here)

Outputs (tables/ and plots/ under the output directory):
  S1  same-observable residuals: dV_avg / dV_sum15 / dV_min (+ inner-11 variant)
  S2  iso-current offset dV(I_pad), gain-layer knee dV_gl, avalanche steepness
  S3  interpolation sensitivity, 165-195 V window selection bias, clamp groups,
      Tp / wafer / test-date correlations
"""

from __future__ import annotations

import argparse
import csv
import math
import re
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import to_rgba
import mplhep
import numpy as np
from scipy.stats import pearsonr

mplhep.style.use("ATLAS")

REPO = Path(__file__).resolve().parents[2]
OUTDIR = Path(__file__).resolve().parent / "shift_diagnostics" / "serial_matched"

BATCHES = {
    "1st": {
        "plan": REPO / "SQC_results/CERN/1nd_batch/sensor_plan.csv",
        "sqc": REPO / "SQC_sample/1nd_batch_SQC",
        "cqc": REPO / "CQC_sample/CERN/1nd_batch_100",
    },
    "2nd": {
        "plan": REPO / "SQC_results/CERN/2nd_batch/sensor_plan.csv",
        "sqc": REPO / "SQC_sample/2nd_batch_SQC",
        "cqc": REPO / "CQC_sample/CERN/2nd_batch_95",
    },
    "3rd": {
        "plan": REPO / "SQC_results/IHEP/3nd_batch/sensor_plan.csv",
        "sqc": REPO / "SQC_sample/3nd_batch_SQC",
        "cqc": REPO / "CQC_sample/CERN/3nd_batch_125",
    },
}

BATCH_COLORS = {"1st": "#2a78d6", "2nd": "#d55d00", "3rd": "#008859"}
N_PADS = 225
N_COLS = 15
PAD_COL = lambda idx: (idx - 1) % N_COLS + 1          # column of pad idx (1-based)
COL_PADS = lambda c: [c + N_COLS * r for r in range(N_COLS)]   # pads in column c
COL_OF_PAD113 = PAD_COL(113)

THR_PAD_UA = 0.5          # uA, single pad
THR_COL_UA = 7.5          # uA, 15-pad column (= CQC per channel)
ISO_CURRENTS_UA = [0.03, 0.05, 0.10, 0.20, 0.50, 1.00, 2.00]   # per-pad equivalent
VGL_WINDOW = (16.0, 32.0)
TEMP_COEF = 1.1           # V/C
WINDOWS = [("full", None), ("W165", (165.0, 195.0)), ("W150", (150.0, 220.0))]

COL_KEYS = ["sensor", "batch", "lot", "wafer", "pos", "cqc_serial", "col", "Tp", "Tn", "n_pads",
            "n_hard_pads", "cqc_hard",
            "vbd_avg", "vbd_min", "vbd_avg_log", "vbd_cqc", "vbd_cqc_log",
            "sum_cross_v", "sum_contaminated", "clamp_pad_at_cross",
            "vbd_sum15", "vbd_sum15_log", "vbd_sum11",
            "dv_avg", "dv_avg_log", "dv_min", "dv_sum15", "dv_sum11",
            "S_cqc", "S_sum15", "S_cqc_log", "rs_cqc_perpad", "rs_sum15_perpad",
            "knee_cqc"] + [f"dvI_{f:g}" for f in ISO_CURRENTS_UA]


# --------------------------------------------------------------------------- IO
def read_iv(path: Path):
    """Read a 2- or 3-column IV csv. Returns (V, I) float arrays, header skipped."""
    rows = []
    with path.open("r", errors="replace") as fh:
        started = False
        for line in fh:
            line = line.strip()
            if not line:
                continue
            if not started:
                if line.lower().startswith("voltage"):
                    started = True
                continue
            parts = line.replace(",", " ").split()
            try:
                rows.append([float(t) for t in parts])
            except ValueError:
                continue
    arr = np.asarray(rows, dtype=float)
    if arr.size == 0:
        return np.array([]), np.array([])
    return arr[:, 0], arr[:, -1]


def read_star_time(sensor_dir: Path):
    """StarTime from the per-sensor EasyLink csv (<W>_P<n>.csv beside the folder)."""
    cands = sorted(sensor_dir.parent.glob(f"{sensor_dir.name}.csv"))
    for cand in cands:
        try:
            with cand.open("r", errors="replace") as fh:
                for _ in range(10):
                    line = fh.readline()
                    if not line:
                        break
                    if line.startswith("!StarTime"):
                        stamp = line.split(",", 1)[1].strip()
                        try:
                            return datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
                        except ValueError:
                            return None
                    if line.lower().startswith("voltage"):
                        break
        except OSError:
            continue
    return None


def load_plan(path: Path):
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as fh:
        for row in csv.DictReader(fh):
            m = re.match(r"matched:(\S+)", (row.get("cqc") or "").strip())
            if not m:
                continue
            wafer, pos = (row["output_sensor"]).split("-P")
            lot_no = int(row["output_group"].lstrip("Bb"))
            wafer_no = int(wafer.lstrip("Ww"))
            yield {
                "label": row["label"],
                "batch": row["label"].split("-")[0],
                "lot": row["output_group"],
                "wafer": wafer,
                "pos": int(pos),
                "cqc_serial": f"20WS2{lot_no:03d}{wafer_no:04d}{int(pos):02d}",
                "tp": float(row["Tp"]),
                "tn": float(row["Tn"]),
                "cqc_loc": m.group(1),
            }


def load_sqc_pads(sensor_dir: Path):
    """Return dict idx -> (|V| ascending, |I|) for pads present."""
    sweep = sensor_dir / "SweepVoltage0"
    pads = {}
    for idx in range(1, N_PADS + 1):
        f = sweep / f"1-{idx}.csv"
        if not f.is_file():
            continue
        v, i = read_iv(f)
        if v.size < 10:
            continue
        v = np.abs(v)
        i = np.abs(i)
        order = np.argsort(v)
        pads[idx] = (v[order], i[order])
    return pads


def load_cqc_channels(loc_dir: Path, serial: str):
    """Read only channels belonging to this die on the specified wafer."""
    matches = list(loc_dir.glob(f"20WS*/{serial}-1.csv"))
    if len(matches) != 1:
        raise ValueError(f"{loc_dir}: expected one channel 1 for {serial}, got {matches}")
    out = {}
    for ch in range(1, N_COLS + 1):
        f = matches[0].parent / f"{serial}-{ch}.csv"
        if not f.is_file():
            continue
        v, i = read_iv(f)
        if v.size < 10:
            continue
        v = np.abs(v)
        i = np.abs(i)
        order = np.argsort(v)
        out[ch] = (v[order], i[order])
    return out


# ----------------------------------------------------------------- extraction
def vbd_cross(v, i, thr_a, method="lin"):
    """First upward crossing of thr_a [A] that persists to the sweep end.

    Transient spikes (a single noisy point above threshold that falls back
    below) are rejected by requiring all following points to stay >= 0.9*thr,
    which is physically safe: avalanche current never recovers at fixed bias.
    Returns (V, k) or (nan, None).
    """
    if v.size < 2:
        return math.nan, None
    cond = (i[:-1] < thr_a) & (i[1:] >= thr_a)
    for k in np.where(cond)[0]:
        if np.all(i[k + 1:] >= 0.9 * thr_a):
            i1, i2 = i[k], i[k + 1]
            if method == "lin":
                f = (thr_a - i1) / (i2 - i1)
            else:
                if i1 <= 0 or i2 <= i1:
                    return math.nan, None
                f = math.log(thr_a / i1) / math.log(i2 / i1)
            return v[k] + (v[k + 1] - v[k]) * f, int(k)
    return math.nan, None


def i_at(v, i, volt):
    """|I| at a given |V| via interpolation; nan outside the swept range."""
    if v.size == 0 or volt < v[0] - 1e-6 or volt > v[-1] + 1e-6:
        return math.nan
    return float(np.interp(volt, v, i))


def is_hard_short(v, i, thr_a=THR_PAD_UA * 1e-6):
    """True if the curve behaves like a hard short / early leakage path:
    a persistent crossing below 100 V, or > 2 uA already at 100 V."""
    val, _ = vbd_cross(v, i, thr_a)
    if math.isfinite(val) and val < 100.0:
        return True
    i100 = i_at(v, i, 100.0)
    return math.isfinite(i100) and i100 > 2e-6


def v_at_i(v, i, thr_a):
    """Voltage where |I| reaches thr_a (log-I interpolation); nan if never."""
    val, _ = vbd_cross(v, i, thr_a, method="log")
    return val


def knee_vgl(v, i, window=VGL_WINDOW):
    """Gain-layer depletion knee: parabolic-refined peak of d(log10 I)/dV."""
    m = (v >= window[0]) & (v <= window[1]) & (i > 1e-11)
    if m.sum() < 5:
        return math.nan
    vv, ii = v[m], i[m]
    dlog = np.gradient(np.log10(ii), vv)
    j = int(np.argmax(dlog))
    if 0 < j < len(dlog) - 1:
        y = dlog[j - 1:j + 2]
        denom = y[0] - 2 * y[1] + y[2]
        delta = 0.5 * (y[0] - y[2]) / denom if abs(denom) > 1e-12 else 0.0
        if abs(delta) <= 1.0:
            return float(vv[j] + delta * (vv[j + 1] - vv[j]))
    return float(vv[j])


def steepness(v, i, thr_a):
    """log10(I2/I1)/(V2-V1) on the bracketing segment of the thr crossing."""
    _, k = vbd_cross(v, i, thr_a)
    if k is None:
        return math.nan
    i1, i2 = i[k], i[k + 1]
    if i1 <= 0:
        return math.nan
    return math.log10(i2 / i1) / (v[k + 1] - v[k])


def rs_eff(v, i, i_lo_a, i_hi_a):
    """Linear dV/dI [V/uA] fitted between two current levels (log-I interp)."""
    if i_hi_a <= i_lo_a:
        return math.nan
    pts = []
    for n in range(12):
        lev = i_lo_a + (i_hi_a - i_lo_a) * n / 11.0
        vv = v_at_i(v, i, lev)
        if math.isfinite(vv):
            pts.append((lev, vv))
    if len(pts) < 6:
        return math.nan
    lev = np.array([p[0] for p in pts])
    vv = np.array([p[1] for p in pts])
    slope = np.polyfit(lev, vv, 1)[0]
    return slope * 1e-6  # V/A -> V/uA


def clamp_level(pads):
    """Sensor-level current compliance = median of per-pad max |I|."""
    maxes = [i.max() for _, i in pads.values() if i.size]
    if not maxes:
        return math.nan
    return float(np.median(maxes))


def common_grid(pads, pad_list):
    grids = [np.round(pads[p][0], 4) for p in pad_list if p in pads]
    if len(grids) != len(pad_list):
        return None
    g = grids[0]
    for other in grids[1:]:
        g = np.intersect1d(g, other)
    return g[g > 0]


def column_sum(pads, pad_list, vgrid):
    """Sum of pad currents interpolated on the common grid (NaN past last point)."""
    vgrid = np.asarray(vgrid)
    v_last = min(pads[p][0][-1] for p in pad_list if p in pads)
    ok = vgrid <= v_last + 1e-6
    total = np.zeros(vgrid.size)
    for p in pad_list:
        if p not in pads:
            continue
        v, i = pads[p]
        total += np.interp(vgrid, v, i, left=0.0, right=0.0)
    total[~ok] = np.nan
    return total


def blank_row(meta, tag, c):
    row = {k: math.nan for k in COL_KEYS}
    row.update({"sensor": meta["label"], "batch": tag, "lot": meta["lot"],
                "wafer": meta["wafer"], "pos": meta["pos"], "col": c,
                "cqc_serial": meta["cqc_serial"],
                "Tp": meta["tp"], "Tn": meta["tn"], "n_pads": 0,
                "n_hard_pads": 0, "cqc_hard": 0,
                "sum_contaminated": "", "clamp_pad_at_cross": 0})
    return row


# ------------------------------------------------------------------ gaussian
def gauss_fit(x):
    """Iterative 2-sigma truncated moments -> (mu, mu_err, sig, sig_err, n).

    Stable against outliers/outlier tails (a binned curve_fit diverged on
    some histograms); mu_err/sig_err are the sample errors of the truncated
    core (n_core = 2.55*n for a pure Gaussian correction is neglected).
    """
    x = np.asarray([t for t in x if math.isfinite(t)], dtype=float)
    n = x.size
    if n < 15:
        return math.nan, math.nan, math.nan, math.nan, n
    mu = float(np.median(x))
    sig = max(1.4826 * float(np.median(np.abs(x - mu))), 0.5)
    m = np.ones(n, dtype=bool)
    for _ in range(4):
        m = np.abs(x - mu) < 2.0 * sig
        if m.sum() < 12:
            break
        mu = float(x[m].mean())
        sig = max(float(x[m].std()), 0.2)
    nc = int(m.sum())
    return mu, sig / math.sqrt(nc), sig, sig / math.sqrt(2 * nc), n


def draw_fit(ax, color, x, ls="-"):
    mu, mue, sig, sige, n = gauss_fit(x)
    if math.isfinite(mu) and math.isfinite(sig):
        xx = np.linspace(mu - 3.2 * sig, mu + 3.2 * sig, 200)
        amp = np.full_like(xx, len(x) * 0.25 / (sig * math.sqrt(2 * math.pi)))
        ax.plot(xx, amp, linestyle=ls, color=color, lw=1.6)
    return mu, mue, sig, sige, n


def atlas_tag(ax, extra=None, x=0.04, y=0.95, dx=0.155):
    """Manual ATLAS-work tag (avoids mplhep com-energy clutter)."""
    ax.text(x, y, "ATLAS", transform=ax.transAxes, fontsize=12,
            fontweight="bold", fontstyle="italic", va="top")
    ax.text(x + dx, y, "work in progress", transform=ax.transAxes,
            fontsize=9, va="top")
    if extra:
        ax.text(x, y - 0.09, extra, transform=ax.transAxes, fontsize=9,
                va="top")


def fmt(v, nd=2):
    return "-" if v is None or not math.isfinite(v) else f"{v:.{nd}f}"


# =========================================================== per-sensor work
def process_sensor(meta, tag, sqc_root, cqc_root, out_table):
    lot, pos = meta["lot"], meta["pos"]
    lots = {lot, f"B{int(lot.lstrip('Bb'))}"} if lot[1:].isdigit() else {lot}
    sqc_dir = None
    for lot_name in lots:
        for name in {f"{meta['wafer']}_P{pos}",
                     f"W{int(meta['wafer'].lstrip('Ww'))}_P{pos}"}:
            cand = sqc_root / lot_name / name
            if cand.is_dir():
                sqc_dir = cand
                break
        if sqc_dir is not None:
            break
    cqc_dir = cqc_root / meta["cqc_loc"]
    if sqc_dir is None or not sqc_dir.is_dir():
        print(f"  [missing SQC ] {meta['label']} -> {sqc_dir}")
        return None
    pads = load_sqc_pads(sqc_dir)
    if len(pads) < N_PADS:
        print(f"  [partial pads ] {meta['label']}: {len(pads)}/{N_PADS}")
    chans = load_cqc_channels(cqc_dir, meta["cqc_serial"])
    if len(chans) < N_COLS:
        print(f"  [missing CQC ] {meta['label']} ({meta['cqc_loc']}): "
              f"{len(chans)}/{N_COLS} channels")
    if not pads or not chans:
        return None

    tp, tn = meta["tp"], meta["tn"]
    cqc_shift = (tp - 20.0) * TEMP_COEF
    sqc_shift = (tn - 20.0) * TEMP_COEF
    clamp = clamp_level(pads)

    # ---- per-pad quantities
    pad_vbd, pad_vbd_log, pad_knee, pad_S, pad_rs = {}, {}, {}, {}, {}
    pad_hard = {}
    for idx, (v, i) in pads.items():
        val, _ = vbd_cross(v, i, THR_PAD_UA * 1e-6)
        pad_vbd[idx] = val - sqc_shift if math.isfinite(val) else math.nan
        val, _ = vbd_cross(v, i, THR_PAD_UA * 1e-6, method="log")
        pad_vbd_log[idx] = val - sqc_shift if math.isfinite(val) else math.nan
        pad_knee[idx] = knee_vgl(v, i)
        pad_S[idx] = steepness(v, i, THR_PAD_UA * 1e-6)
        pad_rs[idx] = rs_eff(v, i, 0.5e-6, 5e-6)
        pad_hard[idx] = (idx not in pad_vbd or not math.isfinite(pad_vbd[idx])
                         or pad_vbd[idx] < 100.0
                         or is_hard_short(*pads[idx]))

    # ---- per-channel CQC quantities
    ch = {}
    for c, (v, i) in chans.items():
        val, _ = vbd_cross(v, i, THR_COL_UA * 1e-6)
        val_log, _ = vbd_cross(v, i, THR_COL_UA * 1e-6, method="log")
        hard = (not math.isfinite(val) or val < 100.0
                or is_hard_short(v, i, THR_COL_UA * 1e-6))
        ch[c] = {
            "vbd": val - cqc_shift if math.isfinite(val) else math.nan,
            "vbd_log": val_log - cqc_shift if math.isfinite(val_log) else math.nan,
            "knee": knee_vgl(v, i),
            "S": steepness(v, i, THR_COL_UA * 1e-6),
            "S_log": steepness(v, i, THR_COL_UA * 1e-6),
            "rs": rs_eff(v, i, THR_COL_UA * 1e-6, min(48e-6, i.max() * 0.98)),
            "v_at": {f: v_at_i(v, i, f * N_COLS * 1e-6) for f in ISO_CURRENTS_UA},
            "hard": hard,
            "_cv": v, "_ci": i,
        }

    # ---- per-column S1/S2 quantities
    for c in range(1, N_COLS + 1):
        row = blank_row(meta, tag, c)
        plist = COL_PADS(c)
        good = [p for p in plist if p in pad_vbd and not pad_hard[p]]
        row["n_pads"] = len(good)
        row["n_hard_pads"] = N_COLS - len(good)
        vbds = [pad_vbd[p] for p in good if math.isfinite(pad_vbd[p])]
        if len(vbds) >= 12:
            row["vbd_avg"] = float(np.mean(vbds))
            row["vbd_min"] = float(np.min(vbds))
        vbds_log = [pad_vbd_log[p] for p in good
                    if math.isfinite(pad_vbd_log.get(p, math.nan))]
        if len(vbds_log) >= 12:
            row["vbd_avg_log"] = float(np.mean(vbds_log))
        if c in ch:
            row["vbd_cqc"] = ch[c]["vbd"]
            row["vbd_cqc_log"] = ch[c]["vbd_log"]
            row["cqc_hard"] = 1 if ch[c]["hard"] else 0
            if not ch[c]["hard"]:
                row["S_cqc"] = ch[c]["S"]
                row["S_cqc_log"] = ch[c]["S"]
                row["knee_cqc"] = ch[c]["knee"]
                row["rs_cqc_perpad"] = (ch[c]["rs"] * N_COLS
                                        if math.isfinite(ch[c]["rs"]) else math.nan)
        if math.isfinite(row["vbd_avg"]) and math.isfinite(row["vbd_cqc"]) \
                and not row["cqc_hard"]:
            row["dv_avg"] = row["vbd_avg"] - row["vbd_cqc"]
        if math.isfinite(row["vbd_min"]) and math.isfinite(row["vbd_cqc"]) \
                and not row["cqc_hard"]:
            row["dv_min"] = row["vbd_min"] - row["vbd_cqc"]
        if math.isfinite(row["vbd_avg_log"]) and math.isfinite(row["vbd_cqc_log"]) \
                and not row["cqc_hard"]:
            row["dv_avg_log"] = row["vbd_avg_log"] - row["vbd_cqc_log"]

        # column-sum curve (needs all 15 pads present and none hard-shorted)
        grid = common_grid(pads, plist)
        clean_col = (grid is not None and grid.size >= 10 and c in ch
                     and not ch[c]["hard"]
                     and not any(pad_hard.get(p, True) for p in plist))
        if clean_col:
            isum = column_sum(pads, plist, grid)
            okm = np.isfinite(isum)
            if okm.sum() >= 10:
                vv, ii = grid[okm], isum[okm]
                val, k = vbd_cross(vv, ii, THR_COL_UA * 1e-6)
                if math.isfinite(val) and k is not None:
                    row["sum_cross_v"] = val
                    row["vbd_sum15"] = val - sqc_shift
                    val2, _ = vbd_cross(vv, ii, THR_COL_UA * 1e-6, method="log")
                    if math.isfinite(val2):
                        row["vbd_sum15_log"] = val2 - sqc_shift
                    # contamination diagnostics at the upper bracket point
                    vk1 = vv[k + 1]
                    n_clamped = sum(
                        1 for p in plist if p in pads
                        and pads[p][0][-1] >= vk1 - 1e-6
                        and np.interp(vk1, pads[p][0], pads[p][1]) >= 0.97 * clamp)
                    beyond = [p for p in plist
                              if p in pads and pads[p][0][-1] < vk1 - 1e-6]
                    flags = []
                    if n_clamped:
                        flags.append(f"clamped_pad={n_clamped}")
                    if beyond:
                        flags.append("sweep_ended_before_cross")
                    row["clamp_pad_at_cross"] = n_clamped
                    row["sum_contaminated"] = ";".join(flags)
                    if math.isfinite(row["vbd_cqc"]):
                        row["dv_sum15"] = row["vbd_sum15"] - row["vbd_cqc"]
                # inner-11 variant (r = 2..12), rescaled by 15/11
                inner = [c + N_COLS * r for r in range(2, 13)]
                if all(p in pads for p in inner):
                    gi = common_grid(pads, inner)
                    if gi is not None and gi.size >= 10:
                        isum11 = column_sum(pads, inner, gi)
                        oki = np.isfinite(isum11)
                        if oki.sum() >= 10:
                            v11, _ = vbd_cross(gi[oki], isum11[oki] * 15.0 / 11.0,
                                               THR_COL_UA * 1e-6)
                            if math.isfinite(v11):
                                row["vbd_sum11"] = v11 - sqc_shift
                                if math.isfinite(row["vbd_cqc"]) \
                                        and not row["cqc_hard"]:
                                    row["dv_sum11"] = row["vbd_sum11"] - row["vbd_cqc"]
                # S2 from the column-sum curve
                if okm.sum() >= 10:
                    row["S_sum15"] = steepness(vv, ii, THR_COL_UA * 1e-6)
                    ihi = min(75e-6, ii.max() * 0.98)
                    if ihi > THR_COL_UA * 1e-6:
                        rs = rs_eff(vv, ii, THR_COL_UA * 1e-6, ihi)
                        row["rs_sum15_perpad"] = rs * N_COLS if math.isfinite(rs) else math.nan
                    for f_ua in ISO_CURRENTS_UA:
                        vs = v_at_i(vv, ii, f_ua * N_COLS * 1e-6)
                        vc = ch[c]["v_at"].get(f_ua, math.nan)
                        if math.isfinite(vs) and math.isfinite(vc):
                            row[f"dvI_{f_ua:g}"] = vs - vc
        out_table.append(row)

    # ---- S2 pad113 vs its column (sensor level)
    ch8 = ch.get(COL_OF_PAD113, {})
    ch8_ok = bool(ch8) and not ch8.get("hard", True)
    r113 = {"sensor": meta["label"], "cqc_serial": meta["cqc_serial"],
            "batch": tag, "Tp": tp, "Tn": tn, "clamp": clamp,
            "star_time": "",
            "knee_pad113": pad_knee.get(113, math.nan)
            if not pad_hard.get(113, True) else math.nan,
            "knee_ch": ch8.get("knee", math.nan) if ch8_ok else math.nan,
            "S_pad113": pad_S.get(113, math.nan)
            if not pad_hard.get(113, True) else math.nan,
            "S_ch": ch8.get("S", math.nan) if ch8_ok else math.nan,
            "rs_pad113": pad_rs.get(113, math.nan)
            if not pad_hard.get(113, True) else math.nan,
            "rs_ch_perpad": (ch8["rs"] * N_COLS
                             if ch8_ok and math.isfinite(ch8["rs"]) else math.nan),
            "n_hard_pads": sum(pad_hard.values()),
            "n_hard_chans": sum(c["hard"] for c in ch.values())}
    for k in [f"dvI_{f:g}" for f in ISO_CURRENTS_UA]:
        r113[k] = math.nan
    if math.isfinite(r113["knee_pad113"]) and math.isfinite(r113["knee_ch"]):
        r113["dv_knee113"] = r113["knee_pad113"] - r113["knee_ch"]
    else:
        r113["dv_knee113"] = math.nan
    knee_all = [pad_knee[p] for p in pads
                if not pad_hard.get(p, True) and math.isfinite(pad_knee[p])]
    knee_ch_all = [ch[c]["knee"] for c in ch
                   if not ch[c]["hard"] and math.isfinite(ch[c]["knee"])]
    r113["dv_knee_median"] = (float(np.median(knee_all)) - float(np.median(knee_ch_all))
                              if knee_all and knee_ch_all else math.nan)
    if 113 in pads and COL_OF_PAD113 in ch and not pad_hard[113] and ch8_ok:
        v, i = pads[113]
        cv, ci = ch[COL_OF_PAD113]["_cv"], ch[COL_OF_PAD113]["_ci"]
        for f_ua in ISO_CURRENTS_UA:
            vs = v_at_i(v, i, f_ua * 1e-6)
            vc = v_at_i(cv, ci, f_ua * N_COLS * 1e-6)
            if math.isfinite(vs) and math.isfinite(vc):
                r113[f"dvI_{f_ua:g}"] = vs - vc
    st = read_star_time(sqc_dir)
    if st:
        r113["star_time"] = st.isoformat()
    return {"meta": meta, "tag": tag, "pads": pads, "ch": ch, "r113": r113,
            "clamp": clamp, "pad_vbd": pad_vbd, "pad_knee": pad_knee,
            "pad_S": pad_S, "sqc_dir": sqc_dir}


# =================================================================== figures
def fig_example_curves(res, outdir):
    meta, ch = res["meta"], res["ch"]
    c = COL_OF_PAD113
    if c not in ch or 113 not in res["pads"]:
        return
    fig, ax = plt.subplots(figsize=(7, 5.5))
    v, i = res["pads"][113]
    ax.semilogy(v, i * 1e6, color="0.35", lw=1.2, label="SQC pad 113 (single)")
    plist = COL_PADS(c)
    grid = common_grid(res["pads"], plist)
    if grid is not None:
        isum = column_sum(res["pads"], plist, grid)
        ok = np.isfinite(isum)
        if ok.sum() > 10:
            ax.semilogy(grid[ok], isum[ok] / N_COLS * 1e6,
                        color=BATCH_COLORS[res["tag"]], lw=1.6,
                        label=f"SQC col {c} sum / 15")
    cv, ci = ch[c]["_cv"], ch[c]["_ci"]
    ax.semilogy(cv, ci / N_COLS * 1e6, color="crimson", lw=1.6, ls="--",
                label=f"CQC ch {c} / 15")
    ax.axhline(THR_PAD_UA, color="0.6", lw=0.7, ls=":")
    ax.text(148, THR_PAD_UA * 1.3, "0.5 $\\mu$A/pad ($\\equiv$7.5 $\\mu$A/col)",
            fontsize=8, color="0.4")
    ax.set_xlabel("|Bias| [V]")
    ax.set_ylabel("current per pad [$\\mu$A]")
    ax.set_ylim(2e-4, 12)
    atlas_tag(ax, extra=f"{res['tag']} batch, {meta['label']}, "
                        f"Tp={meta['tp']}$\\degree$C")
    ax.legend(fontsize=9, loc=3)
    fig.tight_layout()
    fig.savefig(outdir / "plots" / f"s0_example_curves_{res['tag']}_"
                f"{meta['label']}.png", dpi=150)
    plt.close(fig)


def fig_s1(col_rows, outdir):
    keys = [("dv_avg", "SQC avg (0.5$\\mu$A) $-$ CQC", "#1f77b4"),
            ("dv_sum15", "SQC sum15 (7.5$\\mu$A) $-$ CQC", "#d55d00"),
            ("dv_min", "SQC min (0.5$\\mu$A) $-$ CQC", "#2ca02c")]
    summary = []
    for tag in ["1st", "2nd", "3rd", "combined"]:
        rows = [r for r in col_rows if tag == "combined" or r["batch"] == tag]
        if not rows:
            continue
        fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.6))
        for ax, (key, lab, col) in zip(axes, keys):
            x = [r[key] for r in rows if math.isfinite(r.get(key, math.nan))]
            if not x:
                ax.text(0.5, 0.5, "no data", ha="center", transform=ax.transAxes)
                continue
            lo = max(np.percentile(x, 0.5) - 1.5, -15)
            hi = min(np.percentile(x, 99.5) + 1.5, 40)
            bins = np.arange(np.floor(lo) - 0.5, np.ceil(hi) + 0.5, 0.5)
            ax.hist(x, bins=bins, histtype="stepfilled", color=col, alpha=0.55,
                    edgecolor=col)
            ax.set_xlim(bins[0], bins[-1])
            mu, mue, sig, sige, n = draw_fit(ax, "k", x)
            ax.set_xlabel(f"{lab} [V]")
            ax.set_title(f"$\\mu$={fmt(mu)}$\\pm${fmt(mue)} V, "
                         f"$\\sigma$={fmt(sig)}$\\pm${fmt(sige)} V, N={n}",
                         fontsize=8.5, loc="right")
            summary.append({"test": "S1", "batch": tag, "metric": key, "n": n,
                            "mu_V": mu, "mu_err_V": mue, "sigma_V": sig,
                            "sigma_err_V": sige})
        atlas_tag(axes[0], extra="all batches" if tag == "combined"
                  else f"{tag} batch")
        fig.suptitle("S1: same-observable Vbd residuals (all matched columns)",
                     y=1.02, fontsize=12)
        fig.tight_layout()
        fig.savefig(outdir / "plots" / f"s1_residuals_{tag}.png", dpi=150)
        plt.close(fig)

    # inner-11 vs full-sum robustness
    fig, ax = plt.subplots(figsize=(7.5, 5.2))
    for tag in ["1st", "2nd", "3rd"]:
        rows = [r for r in col_rows if r["batch"] == tag]
        for key, lab, ls in [("dv_sum15", "sum15", "-"),
                             ("dv_sum11", "sum11$\\times$15/11", "--")]:
            x = [r[key] for r in rows if math.isfinite(r.get(key, math.nan))]
            if not x:
                continue
            mu, mue, sig, sige, n = draw_fit(ax, BATCH_COLORS[tag], x, ls)
            ax.hist(x, bins=np.arange(-4, 20, 0.5), histtype="step",
                    color=BATCH_COLORS[tag], ls=ls, lw=1.4,
                    label=f"{tag} {lab}: $\\mu$={fmt(mu)}$\\pm${fmt(mue)}, N={n}")
    ax.set_xlabel("$\\Delta V_{sum}$ [V]")
    atlas_tag(ax, extra="outer-row check")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(outdir / "plots" / "s1_sum15_vs_inner11.png", dpi=150)
    plt.close(fig)
    return summary


def fig_s2(col_rows, r113_rows, outdir):
    # --- 2a: dV vs iso-current
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.8))
    for ax, src, lab in [(axes[0], col_rows, "SQC sum15 vs CQC"),
                         (axes[1], r113_rows, "SQC pad 113 vs CQC/15")]:
        for tag in ["1st", "2nd", "3rd"]:
            xs, med, q16, q84 = [], [], [], []
            for f in ISO_CURRENTS_UA:
                key = f"dvI_{f:g}"
                x = [r[key] for r in src if r["batch"] == tag
                     and math.isfinite(r.get(key, math.nan))]
                if len(x) < 5:
                    continue
                xs.append(f)
                med.append(float(np.median(x)))
                q16.append(float(np.percentile(x, 16)))
                q84.append(float(np.percentile(x, 84)))
            if xs:
                c = BATCH_COLORS[tag]
                ax.plot(xs, med, "o-", color=c, label=tag)
                ax.fill_between(xs, q16, q84, color=c, alpha=0.18)
        ax.set_xscale("log")
        ax.axhline(0, color="0.5", lw=0.8, ls=":")
        ax.set_xlabel("equivalent per-pad current [$\\mu$A]")
        ax.set_ylabel("raw $\\Delta V(I)$ [V]")
        ax.set_title(lab, fontsize=10, loc="right")
        ax.set_xticks([0.03, 0.1, 0.2, 0.5, 1.0, 2.0])
        ax.set_xticklabels(["0.03", "0.1", "0.2", "0.5", "1", "2"], fontsize=8)
    axes[0].legend(fontsize=8, title="batch")
    atlas_tag(axes[0], extra="median, 16-84% band")
    fig.suptitle("S2a: iso-current offset vs current level", y=1.0, fontsize=12)
    fig.tight_layout()
    fig.savefig(outdir / "plots" / "s2a_dV_vs_I.png", dpi=150)
    plt.close(fig)

    with (outdir / "tables" / "s2a_dv_vs_i_median.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["variant", "batch", "Ipad_uA", "n", "median_V", "q16_V", "q84_V"])
        for pfx, src in [("sum15", col_rows), ("pad113", r113_rows)]:
            for tag in ["1st", "2nd", "3rd", "combined"]:
                for f in ISO_CURRENTS_UA:
                    key = f"dvI_{f:g}"
                    x = [r[key] for r in src
                         if (tag == "combined" or r["batch"] == tag)
                         and math.isfinite(r.get(key, math.nan))]
                    if len(x) >= 5:
                        w.writerow([pfx, tag, f, len(x), fmt(np.median(x), 3),
                                    fmt(np.percentile(x, 16), 3),
                                    fmt(np.percentile(x, 84), 3)])

    # --- 2b: steepness
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.6))
    ax = axes[0]
    allS = []
    for tag in ["1st", "2nd", "3rd"]:
        sc = [r["S_cqc"] for r in col_rows if r["batch"] == tag
              and math.isfinite(r.get("S_cqc", math.nan))]
        ss = [r["S_sum15"] for r in col_rows if r["batch"] == tag
              and math.isfinite(r.get("S_sum15", math.nan))]
        allS += sc + ss
    if allS:
        lo, hi = min(allS), max(allS)
        bins = np.linspace(max(0.01, lo - 0.02), hi + 0.02, 45)
        for tag in ["1st", "2nd", "3rd"]:
            sc = [r["S_cqc"] for r in col_rows if r["batch"] == tag
                  and math.isfinite(r.get("S_cqc", math.nan))]
            ss = [r["S_sum15"] for r in col_rows if r["batch"] == tag
                  and math.isfinite(r.get("S_sum15", math.nan))]
            if sc:
                ax.hist(sc, bins=bins, histtype="step", ls="--", lw=1.3,
                        color=BATCH_COLORS[tag], label=f"S_CQC {tag}")
            if ss:
                ax.hist(ss, bins=bins, histtype="step", lw=1.6,
                        color=BATCH_COLORS[tag], label=f"S_sum15 {tag}")
    ax.set_xlabel("avalanche steepness S [dec/V] at threshold")
    ax.set_yscale("log")
    ax.legend(fontsize=7, ncol=2)
    atlas_tag(ax, extra="dashed CQC / solid SQC")

    ax = axes[1]
    ratio_all = []
    for tag in ["1st", "2nd", "3rd"]:
        xs = [r["S_cqc"] / r["S_sum15"] for r in col_rows if r["batch"] == tag
              and math.isfinite(r.get("S_cqc", math.nan))
              and math.isfinite(r.get("S_sum15", math.nan)) and r["S_sum15"] > 0]
        if xs:
            ratio_all += xs
            ax.hist(xs, bins=np.linspace(0, 3, 40), histtype="stepfilled",
                    color=BATCH_COLORS[tag], alpha=0.5,
                    label=f"{tag}, med={fmt(np.median(xs))}")
    ax.set_xlabel("$S_{CQC} / S_{sum15}$")
    ax.legend(fontsize=8)
    atlas_tag(ax)
    fig.suptitle("S2b: avalanche steepness comparison", y=1.0, fontsize=12)
    fig.tight_layout()
    fig.savefig(outdir / "plots" / "s2b_steepness.png", dpi=150)
    plt.close(fig)

    # --- 2c: correlations
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.8))
    ax = axes[0]
    cor_rows = [r for r in col_rows
                if math.isfinite(r.get("S_cqc", math.nan))
                and math.isfinite(r.get("S_sum15", math.nan))
                and r["S_sum15"] > 0
                and math.isfinite(r.get("dvI_0.5", math.nan))]
    if len(cor_rows) > 10:
        for tag in ["1st", "2nd", "3rd"]:
            m = [r for r in cor_rows if r["batch"] == tag]
            ax.scatter([r["S_cqc"] / r["S_sum15"] for r in m],
                       [r["dvI_0.5"] for r in m], s=8, alpha=0.6,
                       color=BATCH_COLORS[tag], label=tag)
        r_, p_ = pearsonr([r["S_cqc"] / r["S_sum15"] for r in cor_rows],
                          [r["dvI_0.5"] for r in cor_rows])
        ax.set_title(f"$\\Delta V$(0.5$\\mu$A) vs $S_{{CQC}}/S_{{sum15}}$: "
                     f"r={r_:.3f} (p={p_:.1e})", fontsize=9, loc="right")
        ax.legend(fontsize=8, title="batch")
    ax.set_xlabel("$S_{CQC} / S_{sum15}$")
    ax.set_ylabel("$\\Delta V$ @ 0.5$\\mu$A [V]")

    ax = axes[1]
    cor2 = [r for r in col_rows if math.isfinite(r.get("dvI_0.05", math.nan))
            and math.isfinite(r.get("dvI_0.5", math.nan))]
    if len(cor2) > 10:
        for tag in ["1st", "2nd", "3rd"]:
            m = [r for r in cor2 if r["batch"] == tag]
            ax.scatter([r["dvI_0.05"] for r in m], [r["dvI_0.5"] for r in m],
                       s=8, alpha=0.6, color=BATCH_COLORS[tag], label=tag)
        r_, p_ = pearsonr([r["dvI_0.05"] for r in cor2],
                          [r["dvI_0.5"] for r in cor2])
        ax.set_title(f"$\\Delta V$(0.5$\\mu$A) vs $\\Delta V$(0.05$\\mu$A): "
                     f"r={r_:.3f}", fontsize=9, loc="right")
        ax.legend(fontsize=8, title="batch")
    ax.set_xlabel("$\\Delta V$ @ 0.05$\\mu$A [V]")
    ax.set_ylabel("$\\Delta V$ @ 0.5$\\mu$A [V]")
    atlas_tag(axes[1])
    fig.suptitle("S2c: offset correlations (column level)", y=1.0, fontsize=12)
    fig.tight_layout()
    fig.savefig(outdir / "plots" / "s2c_correlations.png", dpi=150)
    plt.close(fig)

    # --- 2d: dV_gl
    fig, ax = plt.subplots(figsize=(7.5, 5.2))
    for tag in ["1st", "2nd", "3rd"]:
        x = [r["dv_knee_median"] for r in r113_rows if r["batch"] == tag
             and math.isfinite(r.get("dv_knee_median", math.nan))]
        if x:
            ax.hist(x, bins=np.arange(-3, 3.01, 0.25), histtype="step", lw=1.6,
                    color=BATCH_COLORS[tag],
                    label=f"{tag}: med={fmt(np.median(x))} V, N={len(x)}")
    ax.set_xlabel("$\\Delta V_{gl}$ (median SQC pads $-$ CQC) [V]")
    atlas_tag(ax, extra="gain-layer knee 16-32 V")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(outdir / "plots" / "s2d_dVgl.png", dpi=150)
    plt.close(fig)


def fig_s3(col_rows, r113_rows, outdir):
    # --- 3a: interpolation sensitivity
    fig, ax = plt.subplots(figsize=(7.5, 5.2))
    table = []
    variants = [("vbd_avg_log", "vbd_avg", "SQC pad-avg @0.5$\\mu$A", "#1f77b4"),
                ("vbd_sum15_log", "vbd_sum15", "SQC sum15 @7.5$\\mu$A", "#d55d00"),
                ("vbd_cqc_log", "vbd_cqc", "CQC @7.5$\\mu$A", "crimson")]
    for klog, klin, lab, c in variants:
        d = [r[klog] - r[klin] for r in col_rows
             if math.isfinite(r.get(klog, math.nan))
             and math.isfinite(r.get(klin, math.nan))]
        if d:
            ax.hist(d, bins=np.arange(-1.5, 1.51, 0.05), histtype="step", lw=1.6,
                    color=c, label=f"{lab}: $\\mu$={fmt(np.mean(d), 3)}, "
                                   f"RMS={fmt(np.std(d), 3)}, N={len(d)}")
            table.append({"variant": lab, "n": len(d), "mean_V": fmt(np.mean(d), 3),
                          "rms_V": fmt(np.std(d), 3),
                          "max_abs_V": fmt(max(abs(min(d)), abs(max(d))), 3)})
    ax.set_xlabel("$V_{log\\,I} - V_{linear}$ [V]")
    atlas_tag(ax, extra="interpolation sensitivity")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(outdir / "plots" / "s3a_interp_sensitivity.png", dpi=150)
    plt.close(fig)
    with (outdir / "tables" / "s3a_interp_sensitivity.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["variant", "n", "mean_V", "rms_V",
                                           "max_abs_V"])
        w.writeheader()
        w.writerows(table)

    # --- 3b: window selection bias
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
    ax = axes[0]
    rows = []
    shades = {0: 0.35, 1: 0.65, 2: 1.0}
    for wi, (wname, wnd) in enumerate(WINDOWS):
        for bi, tag in enumerate(["1st", "2nd", "3rd", "combined"]):
            sel = [r for r in col_rows if (tag == "combined" or r["batch"] == tag)
                   and math.isfinite(r.get("dv_avg", math.nan))
                   and math.isfinite(r.get("vbd_cqc", math.nan))]
            if wnd:
                sel = [r for r in sel if wnd[0] <= r["vbd_avg"] <= wnd[1]
                       and wnd[0] <= r["vbd_cqc"] <= wnd[1]]
            if len(sel) < 10:
                continue
            d = [r["dv_avg"] for r in sel]
            mu, mue, sig, sige, n = gauss_fit(d)
            x = bi + (wi - 1) * 0.26
            ax.bar(x, mu, 0.26, yerr=mue,
                   color=to_rgba(BATCH_COLORS.get(tag, "0.3"), shades[wi]),
                   edgecolor="k", linewidth=0.5)
            rows.append({"batch": tag, "window": wname, "n": n,
                         "mu_dv_avg_V": fmt(mu, 3), "mu_err": fmt(mue, 3),
                         "sigma_V": fmt(sig, 3)})
    ax.set_xticks(range(4))
    ax.set_xticklabels(["1st", "2nd", "3rd", "comb"])
    ax.set_ylabel("$\\mu(\\Delta V_{avg})$ [V]")
    atlas_tag(ax, extra="light→dark: full / 165-195 / 150-220")

    ax = axes[1]
    sel = [r for r in col_rows if math.isfinite(r.get("dv_avg", math.nan))]
    for r in sel:
        inw = (165 <= r.get("vbd_cqc", -1) <= 195
               and 165 <= r.get("vbd_avg", -1) <= 195)
        ax.scatter(r["vbd_cqc"], r["dv_avg"], s=9, alpha=0.65,
                   color=BATCH_COLORS[r["batch"]],
                   edgecolors="k" if inw else "none", linewidths=0.35)
    for x0 in (165, 195):
        ax.axvline(x0, color="0.4", ls="--", lw=0.8)
    ax.set_xlabel("CQC $V_{bd}^{20C}$ [V]")
    ax.set_ylabel("$\\Delta V_{avg}$ [V]")
    r_all = r_w = math.nan
    if len(sel) > 10:
        r_all = pearsonr([r["vbd_cqc"] for r in sel],
                         [r["dv_avg"] for r in sel])[0]
        inw = [r for r in sel if 165 <= r["vbd_cqc"] <= 195
               and 165 <= r["vbd_avg"] <= 195]
        if len(inw) > 10:
            r_w = pearsonr([r["vbd_cqc"] for r in inw],
                           [r["dv_avg"] for r in inw])[0]
        ax.set_title(f"corr(CQC, $\\Delta V_{{avg}}$): all r={r_all:.3f}, "
                     f"165-195 r={fmt(r_w, 3)}", fontsize=9, loc="right")
    atlas_tag(ax, extra="outlined = in 165-195")
    fig.suptitle("S3b: 165-195 V acceptance-window selection bias", y=1.0,
                 fontsize=12)
    fig.tight_layout()
    fig.savefig(outdir / "plots" / "s3b_window_bias.png", dpi=150)
    plt.close(fig)
    with (outdir / "tables" / "s3b_window_compare.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["batch", "window", "n", "mu_dv_avg_V",
                                           "mu_err", "sigma_V"])
        w.writeheader()
        w.writerows(rows)

    # --- 3c: clamp groups
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
    ax = axes[0]
    sens = {}
    for r in col_rows:
        sens.setdefault((r["sensor"], r["batch"]), []).append(r)
    group_pts = {"~2.55uA": [], "~10uA": []}
    for r in r113_rows:
        key = (r["sensor"], r["batch"])
        rs = sens.get(key, [])
        dv = [x["dv_sum15"] for x in rs if math.isfinite(x.get("dv_sum15", math.nan))]
        if not dv:
            continue
        cl = r.get("clamp", 0.0)
        g = ("~2.55uA" if 2.2e-6 <= cl <= 2.9e-6
             else ("~10uA" if cl > 8e-6 else "late-BD/unclamped"))
        group_pts.setdefault(g, []).append((float(np.mean(dv)), r["batch"]))
    handles = set()
    for g, items in group_pts.items():
        if g == "late-BD/unclamped":
            continue
        glab = g.replace("uA", "$\\mu$A")
        for tag in ["1st", "2nd", "3rd"]:
            tv = [v for v, t in items if t == tag]
            if not tv:
                continue
            ls = "--" if g == "~2.55uA" else "-"
            lab = (f"{tag} {glab} (N={len(tv)}, "
                   f"$\\mu$={fmt(np.mean(tv))})")
            ax.hist(tv, bins=np.arange(-2, 20, 0.5), histtype="step", lw=1.5,
                    color=BATCH_COLORS[tag], ls=ls, label=lab if tag not in handles else None)
            handles.add(tag)
    ax.set_xlabel("sensor-mean $\\Delta V_{sum15}$ [V]")
    ax.legend(fontsize=7.5)
    atlas_tag(ax, extra="solid 10$\\mu$A / dashed 2.55$\\mu$A")

    ax = axes[1]
    for r in r113_rows:
        if math.isfinite(r.get("S_pad113", math.nan)) and r.get("clamp"):
            ax.scatter(r["clamp"] * 1e6, r["S_pad113"], s=16,
                       color=BATCH_COLORS[r["batch"]], alpha=0.7,
                       label=r["batch"])
    ax.set_xscale("log")
    ax.set_xlabel("sensor current compliance [$\\mu$A]")
    ax.set_ylabel("S pad113 [dec/V] @0.5$\\mu$A")
    h, l = ax.get_legend_handles_labels()
    uniq = dict(zip(l, h))
    ax.legend(uniq.values(), uniq.keys(), fontsize=8, title="batch")
    fig.suptitle("S3c: current-compliance (2.55 vs 10 $\\mu$A) effect",
                 y=1.0, fontsize=12)
    fig.tight_layout()
    fig.savefig(outdir / "plots" / "s3c_clamp_groups.png", dpi=150)
    plt.close(fig)
    with (outdir / "tables" / "s3c_clamp_groups.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["group", "batch", "n_sensors", "mean_dv_sum15_V"])
        for g, items in group_pts.items():
            for tag in ["1st", "2nd", "3rd"]:
                tv = [v for v, t in items if t == tag]
                if tv:
                    w.writerow([g, tag, len(tv), fmt(float(np.mean(tv)), 3)])

    # --- 3d: Tp / wafer / date correlations
    fig, axes = plt.subplots(1, 3, figsize=(15.5, 4.6))
    ax = axes[0]
    pts = []
    for r in r113_rows:
        rs = [x["dv_sum15"] for x in col_rows if x["sensor"] == r["sensor"]
              and math.isfinite(x.get("dv_sum15", math.nan))]
        if rs:
            pts.append((r["Tp"], float(np.mean(rs)), r["batch"]))
    for tag in ["1st", "2nd", "3rd"]:
        m = [(t, d) for t, d, b in pts if b == tag]
        if m:
            t_, d_ = zip(*m)
            ax.scatter(t_, d_, s=18, color=BATCH_COLORS[tag], label=tag, alpha=0.75)
    ax.set_xlabel("CQC probe temperature Tp [$\\degree$C]")
    ax.set_ylabel("sensor-mean $\\Delta V_{sum15}$ [V]")
    ax.legend(fontsize=8, title="batch")
    atlas_tag(ax)

    ax = axes[1]
    by_wafer = {}
    for r in col_rows:
        if math.isfinite(r.get("dv_sum15", math.nan)):
            by_wafer.setdefault(f"{r['batch']}-{r['lot']}-{r['wafer']}", []).append(
                r["dv_sum15"])
    keys = sorted(by_wafer)
    if keys:
        bp = ax.boxplot([by_wafer[k] for k in keys], tick_labels=keys,
                        showfliers=False, patch_artist=True)
        for patch, k in zip(bp["boxes"], keys):
            patch.set_facecolor(to_rgba(BATCH_COLORS[k.split("-")[0]], 0.5))
        ax.tick_params(axis="x", rotation=90, labelsize=7)
    ax.set_ylabel("$\\Delta V_{sum15}$ [V]")
    atlas_tag(ax, extra="by wafer (IQR box)")

    ax = axes[2]
    dated = []
    for r in r113_rows:
        if not r.get("star_time"):
            continue
        rs = [x["dv_sum15"] for x in col_rows
              if x["sensor"] == r["sensor"]
              and math.isfinite(x.get("dv_sum15", math.nan))]
        if not rs:
            continue
        t = datetime.fromisoformat(r["star_time"])
        dated.append((t, float(np.mean(rs)), r["batch"]))
    for tag in ["1st", "2nd", "3rd"]:
        m = sorted([d for d in dated if d[2] == tag])
        if m:
            ax.plot([d[0] for d in m], [d[1] for d in m], "o", ms=4, alpha=0.7,
                    color=BATCH_COLORS[tag], label=tag)
    if dated:
        fig.autofmt_xdate(rotation=30)
    ax.set_ylabel("sensor-mean $\\Delta V_{sum15}$ [V]")
    ax.legend(fontsize=8)
    atlas_tag(ax, extra="SQC StarTime")
    fig.suptitle("S3d: shift vs Tp / wafer / test date", y=1.02, fontsize=12)
    fig.tight_layout()
    fig.savefig(outdir / "plots" / "s3d_tp_wafer_date.png", dpi=150)
    plt.close(fig)

    rows_out = []
    if len(pts) > 10:
        t_ = np.array([p[0] for p in pts])
        d_ = np.array([p[1] for p in pts])
        A = np.polyfit(t_, d_, 1)
        rr = pearsonr(t_, d_)
        rows_out.append({"fit": "all batches", "slope_V_per_C": fmt(A[0], 3),
                         "intercept_V": fmt(A[1], 3), "pearson_r": fmt(rr[0], 3),
                         "n": len(pts)})
        for tag in ["1st", "2nd", "3rd"]:
            m = [p for p in pts if p[2] == tag]
            if len(m) > 5:
                t2 = np.array([p[0] for p in m])
                d2 = np.array([p[1] for p in m])
                A2 = np.polyfit(t2, d2, 1)
                rr2 = pearsonr(t2, d2)
                rows_out.append({"fit": tag, "slope_V_per_C": fmt(A2[0], 3),
                                 "intercept_V": fmt(A2[1], 3),
                                 "pearson_r": fmt(rr2[0], 3), "n": len(m)})
    with (outdir / "tables" / "s3d_tp_fit.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["fit", "slope_V_per_C", "intercept_V",
                                           "pearson_r", "n"])
        w.writeheader()
        w.writerows(rows_out)


# ====================================================================== main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true", help="only 2 sensors per batch")
    ap.add_argument("--outdir", default=str(OUTDIR))
    args = ap.parse_args()
    outdir = Path(args.outdir)
    (outdir / "plots").mkdir(parents=True, exist_ok=True)
    (outdir / "tables").mkdir(parents=True, exist_ok=True)

    col_rows, r113_rows = [], []
    for tag in ["1st", "2nd", "3rd"]:
        cfg = BATCHES[tag]
        metas = list(load_plan(cfg["plan"]))
        if args.smoke:
            metas = metas[:2]
        print(f"[{tag}] {len(metas)} matched sensors")
        for meta in metas:
            res = process_sensor(meta, tag, cfg["sqc"], cfg["cqc"], col_rows)
            if res is None:
                continue
            r113_rows.append(res["r113"])
            fig_example_curves(res, outdir)
            if len(r113_rows) % 10 == 0:
                print(f"  ... {len(r113_rows)} sensors done")

    print(f"\nProcessed {len(r113_rows)} sensors, {len(col_rows)} columns.")
    with (outdir / "tables" / "s1_column_table.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COL_KEYS, extrasaction="ignore")
        w.writeheader()
        w.writerows(col_rows)
    with (outdir / "tables" / "s2_pad113_table.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(r113_rows[0].keys()),
                           extrasaction="ignore")
        w.writeheader()
        w.writerows(r113_rows)

    summary = fig_s1(col_rows, outdir)
    fig_s2(col_rows, r113_rows, outdir)
    fig_s3(col_rows, r113_rows, outdir)

    with (outdir / "tables" / "s1_summary.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["test", "batch", "metric", "n", "mu_V",
                                           "mu_err_V", "sigma_V", "sigma_err_V"])
        w.writeheader()
        for row in summary:
            w.writerow({k: (fmt(v, 4) if isinstance(v, float) else v)
                        for k, v in row.items()})
    print(f"Outputs written to {outdir}")


if __name__ == "__main__":
    main()
