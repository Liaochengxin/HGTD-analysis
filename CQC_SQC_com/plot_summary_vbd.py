#!/usr/bin/env python3
"""Compare CQC channel and inner SQC pad Vbd for each sensor."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from collect_results import result_identity

import matplotlib.pyplot as plt
import mplhep as hep
import numpy as np
import uproot


SQC_TREE = "SQC_results"
CQC_TREE = "CQC_results"
VBD_BRANCH = "vbd_corrected_20C_V"
SUP_VBD = 300.0
CQC_COLOR = "#D55E00"
SQC_COLOR = "#0072B2"


def root_files(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    return sorted(path.rglob("*.root"))


def read_cqc(path: Path) -> list[float]:
    with uproot.open(path) as root_file:
        values = root_file[CQC_TREE][VBD_BRANCH].array(library="np")
    valid = np.isfinite(values) & (values > 0) & (values < SUP_VBD)
    return values[valid].astype(float).tolist()


def read_sqc_inner(path: Path) -> list[float]:
    with uproot.open(path) as root_file:
        tree = root_file[SQC_TREE]
        positions = tree["pad_position"].array(library="np").astype(int)
        values = tree[VBD_BRANCH].array(library="np")

    columns = (positions - 1) % 15 + 1
    rows = 15 - (positions - 1) // 15
    inner = (columns > 1) & (columns < 15) & (rows > 1) & (rows < 15)
    valid = inner & np.isfinite(values) & (values > 0) & (values < SUP_VBD)
    return values[valid].astype(float).tolist()


def summarize(values: list[float]) -> tuple[float, float, float] | None:
    if not values:
        return None
    return float(np.mean(values)), float(np.std(values)), float(np.min(values))


def collect(path: Path) -> dict[str, dict[str, tuple[float, float, float] | None]]:
    data = {}
    for root_path in root_files(path):
        lot, wafer, pos = result_identity(root_path.parent.parent.name, root_path.parent.name)
        label = f"B{lot:02d}-W{wafer:02d}-P{pos}"
        data[label] = {
            "cqc": summarize(read_cqc(root_path)),
            "sqc": summarize(read_sqc_inner(root_path)),
        }
    return data


def sort_key(label: str) -> tuple[int, int, int]:
    match = re.fullmatch(r"B(\d+)-W(\d+)-P(\d+)", label)
    return tuple(map(int, match.groups()))


def draw_point(axis, value: float, y: int, color: str, low: float, high: float,
               average: bool, rms: float = 0.0) -> None:
    if low + 1.5 <= value <= high - 1.5:
        if average:
            axis.errorbar(value, y, xerr=rms, fmt="o", color=color, ms=4.5,
                          elinewidth=1.1, capsize=2.5, zorder=3)
        else:
            axis.plot(value, y, marker="^", mfc="none", mec=color, ms=7,
                      mew=1.2, ls="none", zorder=3)
        return
    left = value < low + 1.5
    axis.annotate("", xy=(low + 0.8 if left else high - 0.8, y),
                  xytext=(low + 4.5 if left else high - 4.5, y),
                  arrowprops=dict(arrowstyle="<|-" if left else "-|>", color=color, lw=1.1))
    axis.text(low + 5.2 if left else high - 5.2, y + 0.12, f"{value:.1f}",
              va="center", ha="left" if left else "right", fontsize=7.5, color=color)


def plot(data: dict[str, dict[str, tuple[float, float, float] | None]], output: Path) -> None:
    labels = sorted(data, key=sort_key)
    hep.style.use("ATLAS")
    low, high = 159.0, 215.0
    fig, axis = plt.subplots(figsize=(8.0, 1.7 + 0.3 * len(labels)))
    axis.axvspan(165, 195, color="0.35", alpha=0.08, zorder=0)
    for value in (165, 195):
        axis.axvline(value, color="0.35", alpha=0.5, ls=(0, (4, 3)), lw=0.9, zorder=0)

    for row, label in enumerate(labels):
        for values, color in ((data[label]["cqc"], CQC_COLOR),
                              (data[label]["sqc"], SQC_COLOR)):
            if values is None:
                continue
            mean, rms, minimum = values
            draw_point(axis, mean, row, color, low, high, True, rms)
            draw_point(axis, minimum, row, color, low, high, False)

    batches = [sort_key(label)[0] for label in labels]
    for row in range(1, len(labels)):
        if batches[row] != batches[row - 1]:
            axis.axhline(row, color="0.4", ls=":", lw=0.9, zorder=1)

    axis.set_yticks(range(len(labels)))
    axis.set_yticklabels(labels, fontsize=8)
    axis.set_ylim(-0.6, len(labels) - 0.4)
    axis.invert_yaxis()
    axis.set_xlim(low, high)
    axis.set_xlabel(r"$V_{\mathrm{bd}}$ (20°C) [V]", fontsize=10)
    axis.set_ylabel("Sensor", fontsize=10)
    axis.tick_params(axis="x", labelsize=8.5)
    axis.grid(axis="x", color="0.85", lw=0.6)
    axis.set_axisbelow(True)
    for spine in ("top", "right"):
        axis.spines[spine].set_visible(False)
    hep.atlas.label("HGTD Internal", data=True, rlabel="", loc=2, ax=axis)

    handles = [
        plt.Line2D([], [], marker="^", mfc="none", mec=CQC_COLOR, ms=7, mew=1.2,
                   ls="none", label="Vbd min (CQC channel)"),
        plt.Line2D([], [], marker="o", mec=CQC_COLOR, mfc=CQC_COLOR, ms=4.5,
                   ls="none", label="Vbd avg ± RMS (CQC channel)"),
        plt.Line2D([], [], marker="^", mfc="none", mec=SQC_COLOR, ms=7, mew=1.2,
                   ls="none", label="Vbd min (SQC inner pads)"),
        plt.Line2D([], [], marker="o", mec=SQC_COLOR, mfc=SQC_COLOR, ms=4.5,
                   ls="none", label="Vbd avg ± RMS (SQC inner pads)"),
    ]
    axis.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.0, -0.08),
                ncol=2, fontsize=8, frameon=False, columnspacing=1.2, handletextpad=0.4)

    fig.tight_layout()
    fig.savefig(output.with_suffix(".png"), dpi=200, bbox_inches="tight")
    fig.savefig(output.with_suffix(".pdf"), bbox_inches="tight")
    plt.close(fig)
    print(f"Saved {output}.png and {output}.pdf ({len(labels)} sensors)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    default_input = Path(__file__).resolve().parents[2] / "SQC_results" / "CERN"
    parser.add_argument("input", nargs="?", type=Path, default=default_input)
    path = parser.parse_args().input.expanduser().resolve()
    output_dir = path if path.is_dir() else path.parent
    plot(collect(path), output_dir / "Summary_Vbd_CQC_SQC")


if __name__ == "__main__":
    main()
