"""Summarize matched columns at sensor level and compare to the archived extraction."""
import csv
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
TABLES = ROOT / 'serial_matched' / 'tables'


def read(path):
    with path.open(newline='', encoding='utf-8-sig') as stream:
        return list(csv.DictReader(stream))


def write(name, rows):
    with (TABLES / name).open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def verify_pairing():
    base = ROOT.parents[2]
    checked = []
    for site, plan, sample in [('CERN','1nd_batch','1nd_batch_100'),
                               ('CERN','2nd_batch','2nd_batch_95'),
                               ('CERN','3nd_batch','3nd_batch_125')]:
        sample = base / 'CQC_sample/CERN' / sample
        with (sample / 'wafer_temperature_template.csv').open(errors='replace') as stream:
            temps = {r[0].strip(): float(r[1]) for r in csv.reader(stream)
                     if len(r) >= 2 and r[0].strip().startswith('20WS')}
        for r in read(base / 'SQC_results' / site / plan / 'sensor_plan.csv'):
            if not r['cqc'].startswith('matched:'):
                continue
            wafer = sample / r['cqc'].split(':')[1]
            data, = [p for p in wafer.glob('20WS*') if p.is_dir()]
            lot, number = map(int, r['output_group'][1:].split('_'))
            pos = int(r['output_sensor'].split('_')[1])
            serial = f"20WS2{lot:03d}{number:04d}{pos:02d}"
            old = min(data.glob('*-1.csv')).name.rsplit('-', 1)[0]
            registered = ''
            for attr in wafer.glob('sensor_attributes_template_*.CSV'):
                registered, = [a['serial_number'] for a in read(attr)
                               if int(a['wafer_location']) == pos]
                if registered != serial:
                    raise ValueError(f"Registration mismatch for {r['label']}")
            if not (data / f'{serial}-1.csv').exists() or temps[data.name] != float(r['Tp']):
                raise ValueError(f"Curve or temperature mismatch for {r['label']}")
            checked.append(dict(sensor=r['label'], serial=serial, old_serial_ch1=old,
                                registered=registered, wafer_serial=data.name, Tp=r['Tp']))
    write('audit_pairing.csv', checked)
    return {r['sensor']: r['serial'] for r in checked}


def median(values):
    finite = [x for x in values if np.isfinite(x)]
    return np.median(finite) if finite else np.nan


def sensor_summary(cols):
    r = cols[0]
    valid = [c for c in cols if np.isfinite(float(c['dv_sum15']))]
    def med(key, rows=valid):
        return median(float(c[key]) for c in rows)

    shift = med('dv_sum15')
    temp = 1.1 * (float(r['Tp']) - float(r['Tn']))
    # Differences on the same columns before taking the within-sensor median.
    def diff(first, second):
        return median(float(c[first]) - float(c[second]) for c in valid)

    log_shift = diff('vbd_sum15_log', 'vbd_cqc_log')
    return dict(batch=r['batch'], lot=r['lot'], wafer=r['wafer'], sensor=r['sensor'],
                cqc_serial=r['cqc_serial'], Tp=float(r['Tp']), Tn=float(r['Tn']),
                columns=len(valid), corrected=shift, raw=shift-temp, temp_term=temp,
                avg_minus_sum=diff('dv_avg', 'dv_sum15'),
                inner11_minus_sum=diff('dv_sum11', 'dv_sum15'),
                log_minus_linear=log_shift-shift,
                no_clamp=med('dv_sum15', [c for c in valid if not c['sum_contaminated']]),
                edge_minus_center=med('dv_sum15', [c for c in valid if int(c['col']) in (1, 15)])
                - med('dv_sum15', [c for c in valid if 3 <= int(c['col']) <= 13]),
                steep_ratio=median(float(c['S_cqc'])/float(c['S_sum15']) for c in valid
                                   if float(c['S_sum15']) > 0),
                **{f'raw_I_{i}': med('dvI_'+i) for i in ('0.03','0.05','0.1','0.2','0.5','1','2')})


def cohort(sensor_rows, batch):
    rows = [r for r in sensor_rows if r['columns'] and (batch=='combined' or r['batch']==batch)]
    # Resample whole wafers within each batch; all measured dies on a drawn wafer stay together.
    rng = np.random.default_rng(20261212)
    by_batch = defaultdict(lambda: defaultdict(list))
    for r in rows:
        by_batch[r['batch']][r['lot'],r['wafer']].append(r['corrected'])
    draws = [[] for _ in range(5000)]
    for wafers in by_batch.values():
        wafers = list(wafers.values())
        for draw, indices in zip(draws, rng.integers(len(wafers), size=(len(draws),len(wafers)))):
            for i in indices:
                draw.extend(wafers[i])
    low, high = np.percentile([np.median(x) for x in draws], [2.5,97.5])
    qs = np.percentile([r['corrected'] for r in rows], [25,75])
    measurements = ['corrected', 'raw', 'temp_term', 'avg_minus_sum', 'inner11_minus_sum',
                    'log_minus_linear', 'no_clamp', 'edge_minus_center', 'steep_ratio',
                    'old_corrected'] + [k for k in rows[0] if k.startswith('raw_I_')]
    return dict(batch=batch, sensors=len(rows), wafers=sum(map(len,by_batch.values())),
                columns=sum(r['columns'] for r in rows), positive=sum(r['corrected']>0 for r in rows),
                q25=qs[0], q75=qs[1], ci_low=low, ci_high=high,
                **{k: median(r[k] for r in rows) for k in measurements})


def main():
    serials = verify_pairing()
    cols = read(TABLES / 's1_column_table.csv')
    old = {(r['sensor'],r['col']): r for r in read(ROOT / 'tables' / 's1_column_table.csv')}
    by_sensor = defaultdict(list)
    for r in cols:
        if serials[r['sensor']] != r['cqc_serial']:
            raise ValueError(f"Unexpected serial for {r['sensor']}")
        by_sensor[r['sensor']].append(r)
    summary = [sensor_summary(rs) for rs in by_sensor.values()]
    for r in summary:
        rows = by_sensor[r['sensor']]
        r['old_corrected'] = median(float(old[c['sensor'],c['col']]['dv_sum15']) for c in rows)
    write('audit_sensors.csv', summary)
    write('audit_cohorts.csv', [cohort(summary,b) for b in ('1st','2nd','3rd','combined')])


if __name__ == '__main__':
    main()
