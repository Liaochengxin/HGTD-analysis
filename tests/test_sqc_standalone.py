"""Exercise the standalone macro with no probe-card files or configuration."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import uproot

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'SQC'))
sys.path.insert(0, str(REPO / 'scirpt'))
from plot_vbd import read_sensor_summaries
from extract_sensor_vbd_results import extract_result_root


class StandaloneSQC(unittest.TestCase):
    @unittest.skipUnless(shutil.which('root'), 'ROOT is required for the macro')
    def test_complete_sensor_and_missing_pad(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            batch = Path('CERN/3nd_batch/B10_2')
            data = base / 'sample' / batch / '20WS0011000002'
            data.mkdir(parents=True)
            serial = '20WS2010000201'
            metadata = data / f'{serial}.csv'
            metadata.touch()
            command = [sys.executable, str(REPO / 'SQC/run_sqc.py'), str(metadata),
                       '--temperature', '22', '--output', str(base / 'results')]
            sensor = base / 'results' / batch / 'Sensor_01' / 'sqc'
            for pad in range(1, 226):
                curve = data / f'{serial}-{pad}.csv'
                curve.write_text('Voltage(V),Meas_V(V),Current(A)\n'
                                 '0,0,-1e-9\n-140,0,-1e-8\n-150,0,-2e-8\n'
                                 '-179,0,-4e-7\n-181,0,-6e-7\n')
            subprocess.run(command, check=True)
            path = sensor / f'{serial}_sqc.root'
            self.assertEqual({p.name for p in sensor.glob('*.png')},
                             {'VbdMap.png', 'LeakageMap.png', 'IV_Full.png'})
            with uproot.open(path) as saved:
                self.assertEqual(set(saved.keys(recursive=False, cycle=False)),
                                 {'SQC_results', 'IV_Curves', 'VbdMap', 'LeakageMap'})
                np.testing.assert_allclose(saved['LeakageMap'].values(), 1.4e-8, atol=0)
                self.assertNotIn('CQC_results', saved)
                self.assertEqual(len(saved['IV_Curves'].keys()), 225)
                pads = saved['SQC_results'].arrays(library='np')
                np.testing.assert_array_equal(pads['pad_position'], np.arange(1, 226))
                np.testing.assert_allclose(pads['vbd_corrected_20C_V'], 177.8)
                # Leakage bias is 0.8 * 180 V, before the temperature correction.
                np.testing.assert_allclose(pads['leakage_current_A'], 1.4e-8, atol=0)
            self.assertEqual(read_sensor_summaries(sensor)['Mean'], [177.8])
            self.assertEqual(extract_result_root(path, 'SQC'), [sensor / 'pixel_vbd.csv'])
            self.assertFalse((sensor / 'crosscheck.csv').exists())
            curve.unlink()
            failed = subprocess.run(command, text=True, capture_output=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn('missing 1/225 pads', failed.stderr)
