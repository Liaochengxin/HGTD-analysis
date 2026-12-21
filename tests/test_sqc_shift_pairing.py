import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'SQC'))
import sqc_cqc_shift_diagnostics as shift


class ShiftDiagnosticsTest(unittest.TestCase):
    def test_two_dies_on_the_same_wafer(self):
        with tempfile.TemporaryDirectory() as tmp:
            wafer = Path(tmp)
            data = wafer / '20WS0013100022'
            data.mkdir()
            plan = wafer / 'sensor_plan.csv'
            plan.write_text('label,output_group,output_sensor,Tp,Tn,cqc\n'
                            '2nd-B31-W22-P3,B31,W22-P3,22.2,20,matched:B31_22\n')
            for pos, channels in [(1, [1, 2]), (3, [1])]:
                for channel in channels:
                    curve = 'Voltage(V),Current(A)\n' + ''.join(
                        f'{v},{pos * 1e-6}\n' for v in range(10))
                    (data / f'20WS20310022{pos:02d}-{channel}.csv').write_text(curve)
            meta, = shift.load_plan(plan)
            self.assertEqual(meta['cqc_serial'], '20WS2031002203')
            channels = shift.load_cqc_channels(wafer, meta['cqc_serial'])
            self.assertEqual(set(channels), {1})
            np.testing.assert_allclose(channels[1][1], 3e-6)

    def test_exact_threshold_and_differential_slope_units(self):
        v = np.array([0., 1., 2., 3.])
        i = v * 1e-6
        self.assertEqual(shift.vbd_cross(v, i, 2e-6), (2., 1))
        # Evaluate only measured levels; the fit then has exactly 2 V/uA.
        i = np.linspace(1e-6, 2e-6, 12)
        v = 150 + 2e6 * i
        self.assertAlmostEqual(shift.rs_eff(v, i, i[0], i[-1]), 2.)
