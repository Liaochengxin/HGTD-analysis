# SQC

All three batches belong to the CERN contribution. IHEP has no SQC measurements yet. Sensor serials distinguish measurements within each wafer.

`SQC_sample/<site>/<batch>/B<lot>_<wafer>/<wafer serial>/<sensor serial>-<pad>.csv`

Sync raw test data into `SQC_sample/temporary/` with the original names and layout, for example `3nd_batch_SQC/B10/W2_P1/SweepVoltage0/1-1.csv`. Analysis reads only the published batch selected by `sqc_folder`.

## Analyze one sensor

Run from `HGTD` with `root` on PATH. Supply the EasyLink metadata CSV and measurement temperature in °C. No probe-card data or configuration is required.

```bash
python3 HGTD-analysis/SQC/run_sqc.py \
  SQC_sample/CERN/3nd_batch/B10_2/20WS0011000002/20WS2010000201.csv \
  --temperature 20 --output SQC_standalone_results
```

The output directory is `<output>/CERN/3nd_batch/B10_2/Sensor_01/`. A nonempty output directory or missing pad file stops the run. Only the 225 nominal files are used, excluding numbered repeats.

- `<serial>.root` contains `SQC_results`, `IV_Curves/Pad_001` through `Pad_225`, `VbdMap` and `LeakageMap` (V and A).
- `sensor_summary.csv` contains `Needle`, `Needle(inner)` and `Needle(inner2)`. Removing one or two outer rings affects leakage extrema and ratios only. `FinalStatus`/`SensorClass` columns carry the CQC yield class; `run_sqc.py` annotates them automatically, and `sensor_class.py` can (re-)annotate a whole results tree.
- `VbdMap.png` (V) and `LeakageMap.png` (nA) label each pad with the nearest integer. `N/C` means no threshold crossing. `IV_Full.png` overlays all 225 curves.

`SQCAnalysis.h` uses absolute columns 1 and 3 and interpolates the first strict crossing of 0.5 µA. Vbd is corrected to 20°C at 1.1 V/°C. The historical 300 V marker indicates no crossing. Leakage is evaluated at 0.8 times the minimum uncorrected sensor Vbd. The analysis stops if no usable crossing exists or the bias falls outside a sweep.

## Single-column IV check

`run.C` calls `process_perpad.C` on raw SQC data without CQC input.

[CQC and SQC comparison scripts](../CQC_SQC_com/README.md)

## Plot SQC sensor and pad Vbd distributions

Use the single entry point `plot_vbd.py`; `--level` selects the input and
plotting path. For `sensor-level`, pass an SQC batch results directory. The
script recursively reads each sensor's `sensor_summary.csv` (legacy `crosscheck.csv`), selects only the
`Group=Needle(inner)` row, and creates separate Vbd average (`Mean`), minimum
(`VbdMin`), and RMS PDFs. The default output is
`<input directory>/vbd_sensor_plots/`; pass `--output` to choose another
output directory:

```bash
HGTD-analysis/.venv/bin/python HGTD-analysis/SQC/plot_vbd.py \
  SQC_results/CERN/1nd_batch \
  --level sensor-level \
  --output HGTD-analysis/SQC/plots/1nd_batch_sensor_vbd
```

For `pad-level`, pass one sensor ROOT file. The script reads each pad's
corrected-to-20°C `vbd_corrected_20C_V` from the `SQC_results` TTree and creates
one histogram. By default, the PDF is written beside the ROOT file; `--output`
takes a PDF file path:

```bash
HGTD-analysis/.venv/bin/python HGTD-analysis/SQC/plot_vbd.py \
  SQC_results/CERN/1nd_batch/B6_1/Sensor_02/20WS2006000102.root \
  --level pad-level \
  --output HGTD-analysis/SQC/plots/W01-P2_pad_vbd.pdf
```

Both modes use mplhep's ATLAS style, label the plots `HGTD Internal`, and omit
the collision-energy label. ROOT files are read with `uproot`, included in
`HGTD-analysis/requirements.txt`.
