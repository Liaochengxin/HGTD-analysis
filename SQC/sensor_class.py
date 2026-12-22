#!/usr/bin/env python3
"""Attach the CQC sensor class to standalone SQC sensor summaries.

The class of a sensor is decided by the CQC yield table (Final_Status of the
wafer position), so it is metadata provenance rather than a SQC measurement
result: annotate_sensor_summary() only appends the two columns, it never
changes the analysis numbers. Reusable from run_sqc.py (single sensor) and
as a CLI that annotates a whole results tree.

Usage:
    python3 SQC/sensor_class.py SQC_results            # annotate every summary
    python3 SQC/sensor_class.py SQC_results --check    # report without writing
"""
import argparse
import csv
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "CQC"))
from yield_tables import GRADES, find_yield_file, read_yields

SUMMARY_NAMES = ("sensor_summary.csv", "crosscheck.csv")
CLASS_COLUMNS = ("FinalStatus", "SensorClass")
SENSOR_DIR_RE = re.compile(r"Sensor_(\d{2})$")
WAFER_DIR_RE = re.compile(r"B(\d+)_(\d+)$")


def find_class(cqc_roots, lot, wafer, pos):
    """Return (yield file, Final_Status) for one sensor, or (None, None)."""
    wafer_name = f"B{lot}_{wafer}"
    for base in cqc_roots:
        for wafer_dir in sorted(base.glob(f"*/{wafer_name}")):
            try:
                yield_file = find_yield_file(wafer_dir)
            except ValueError:
                continue
            _, rows = read_yields(yield_file)
            if pos not in rows:
                raise ValueError(f"{yield_file}: no entry for sensor {pos}")
            return yield_file, rows[pos]["Final_Status"]
    return None, None


def annotate_sensor_summary(summary, final_status):
    """Add/refresh FinalStatus and SensorClass columns of one summary CSV."""
    sensor_class = GRADES.get(final_status)
    with summary.open(newline="", encoding="utf-8") as stream:
        reader = csv.reader(stream)
        rows = list(reader)
    header = rows[0]
    for column in CLASS_COLUMNS:
        if column not in header:
            header.append(column)
    status_col = header.index("FinalStatus")
    class_col = header.index("SensorClass")
    for row in rows[1:]:
        if len(row) < len(header):
            row.extend([""] * (len(header) - len(row)))
        row[status_col] = final_status
        row[class_col] = sensor_class
    with summary.open("w", newline="", encoding="utf-8") as stream:
        csv.writer(stream).writerows(rows)


def sensor_position(summary):
    """Resolve (lot, wafer, pos) of a summary from its Sensor_XX/B<lot>_<wafer> path."""
    sensor_dir = next(p for p in summary.parents if SENSOR_DIR_RE.fullmatch(p.name))
    wafer_dir = next(p for p in summary.parents if WAFER_DIR_RE.fullmatch(p.name))
    pos = int(SENSOR_DIR_RE.fullmatch(sensor_dir.name).group(1))
    lot, wafer = map(int, WAFER_DIR_RE.fullmatch(wafer_dir.name).groups())
    return lot, wafer, pos


def annotate_result_file(summary, cqc_roots):
    """Annotate one summary/crosscheck CSV; return (status, class, yield_file)."""
    lot, wafer, pos = sensor_position(summary)
    yield_file, status = find_class(cqc_roots, lot, wafer, pos)
    if status is not None:
        annotate_sensor_summary(summary, status)
    return status, GRADES.get(status) if status else None, yield_file


def annotate_tree(results_root, cqc_roots, check_only=False):
    summaries = sorted(p for name in SUMMARY_NAMES for p in results_root.rglob(name))
    if not summaries:
        raise SystemExit(f"no {', '.join(SUMMARY_NAMES)} under {results_root}")
    cache = {}
    missing = []
    annotated = 0
    for summary in summaries:
        lot, wafer, pos = sensor_position(summary)
        label = f"{wafer_name(lot, wafer)}/Sensor_{pos:02d}"
        if (lot, wafer) not in cache:
            cache[(lot, wafer)] = find_class(cqc_roots, lot, wafer, pos)
        yield_file, status = cache[(lot, wafer)]
        if status is None:
            missing.append(label)
            print(f"[no class] {summary}")
        elif not check_only:
            annotate_sensor_summary(summary, status)
            annotated += 1
            print(f"{summary}: {status} -> {GRADES[status]} ({yield_file})")
    print(f"{len(summaries)} files, {annotated} annotated, {len(missing)} missing class")
    return missing


def wafer_name(lot, wafer):
    return f"B{lot}_{wafer}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results_root", type=Path, help="results tree, e.g. SQC_results/CERN")
    # ^ annotates sensor_summary.csv and crosscheck.csv wherever they sit below it
    parser.add_argument("--cqc-root", type=Path, action="append", dest="cqc_roots",
                        default=None, help="directory holding per-wafer yield tables "
                        "(repeatable; default: CQC_sample/CERN and CQC_results/CERN "
                        "next to the repository)")
    parser.add_argument("--check", action="store_true", help="report only, do not write")
    args = parser.parse_args()
    repo_parent = Path(__file__).resolve().parents[2]
    cqc_roots = args.cqc_roots or [repo_parent / "CQC_sample" / "CERN",
                                   repo_parent / "CQC_results" / "CERN"]
    missing = annotate_tree(args.results_root.resolve(), [p.resolve() for p in cqc_roots],
                            check_only=args.check)
    sys.exit(1 if missing else 0)


if __name__ == "__main__":
    main()
