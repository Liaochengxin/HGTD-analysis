"""SQC EasyLink metadata and per-pad paths within one contribution batch."""
import re


def sensor_csv(root, lot, wafer, pos):
    directory = root / f'B{lot}_{wafer}' / f'20WS001{lot:02d}{wafer:05d}'
    return directory / f'20WS2{lot:03d}{wafer:04d}{pos:02d}.csv'


def sensors(root):
    for path in sorted(root.glob('B*/20WS*/20WS2*.csv')):
        match = re.fullmatch(r'20WS2(\d{3})(\d{4})(\d{2})', path.stem)
        if match:
            lot, wafer, pos = map(int, match.groups())
            if path != sensor_csv(root, lot, wafer, pos):
                raise ValueError(f'Sensor serial and wafer path disagree: {path}')
            yield lot, wafer, pos, path


def missing_pads(metadata):
    names = {path.name for path in metadata.parent.iterdir()}
    return [pad for pad in range(1, 226) if f'{metadata.stem}-{pad}.csv' not in names]
