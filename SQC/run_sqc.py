#!/usr/bin/env python3
"""Analyze one EasyLink sensor from its metadata CSV without probe-card inputs."""
import argparse
import json
import math
from pathlib import Path
import re
import subprocess

from sample_layout import missing_pads, sensor_csv


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('metadata', type=Path, help='EasyLink <sensor serial>.csv')
    parser.add_argument('--temperature', type=float, required=True, help='measurement temperature in degC')
    parser.add_argument('--output', type=Path, required=True, help='results root above site/batch')
    args = parser.parse_args()
    metadata = args.metadata.resolve(strict=True)
    match = re.fullmatch(r'20WS2(\d{3})(\d{4})(\d{2})\.csv', metadata.name)
    if not match or not math.isfinite(args.temperature):
        parser.error('expected a sensor metadata CSV and a finite temperature')
    lot, wafer, pos = map(int, match.groups())
    batch = metadata.parents[2]
    if sensor_csv(batch, lot, wafer, pos) != metadata:
        parser.error('sensor serial and wafer path disagree')
    missing = missing_pads(metadata)
    if missing:
        parser.error(f"{metadata.stem}: missing {len(missing)}/225 pads, first missing pad {missing[0]}")
    output = args.output.resolve() / batch.parent.name / batch.name / f'B{lot}_{wafer}' / f'Sensor_{pos:02d}'
    if output.exists() and any(output.iterdir()):
        parser.error(f'output is not empty: {output}')
    output.mkdir(parents=True, exist_ok=True)
    macro = Path(__file__).with_name('analyze_sqc.C').resolve()
    prefix = json.dumps(str(metadata.with_suffix('')))
    call = f'{macro}({prefix},{args.temperature},{json.dumps(str(output))})'
    print(output, flush=True)
    with (output / 'run.log').open('w') as log:
        subprocess.run(['root', '-l', '-b', '-q', call], stdout=log, stderr=subprocess.STDOUT, check=True)
    if not (output / 'sensor_summary.csv').is_file():
        raise RuntimeError(f'SQC analysis did not finish, see {output / "run.log"}')


if __name__ == '__main__':
    main()
