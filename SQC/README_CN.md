# SQC

三个 batch 均属于 `CERN` contribution，`IHEP` 暂无 SQC 测试数据。每片 wafer 目录内通过 sensor serial 区分测量文件。

`SQC_sample/<site>/<batch>/B<lot>_<wafer>/<wafer serial>/<sensor serial>-<pad>.csv`

同步原始测试数据到 `SQC_sample/temporary/`，保留原始目录和文件名，例如 `3nd_batch_SQC/B10/W2_P1/SweepVoltage0/1-1.csv`。分析只读取 `sqc_folder` 指定的正式批次。

## 独立分析一个 sensor

在 `HGTD` 目录下运行，需要 `root` 命令。输入为 EasyLink metadata CSV 和实测温度（°C），不读取 CQC 数据或配置。

```bash
python3 HGTD-analysis/SQC/run_sqc.py \
  SQC_sample/CERN/3nd_batch/B10_2/20WS0011000002/20WS2010000201.csv \
  --temperature 20 --output SQC_standalone_results
```

输出到 `<output>/CERN/3nd_batch/B10_2/Sensor_01/`。目录非空或缺少原始 pad 文件时停止。只使用 225 份无重复后缀的测量。

- `<serial>.root` 保存 `SQC_results`、`IV_Curves/Pad_001` 至 `Pad_225`、`VbdMap` 和 `LeakageMap`（单位为 V 和 A）。
- `sensor_summary.csv` 包含 `Needle`、`Needle(inner)`、`Needle(inner2)`。后两组分别去掉最外一圈和两圈，仅影响漏电流极值及比值。`FinalStatus`/`SensorClass` 列为 CQC yield 表给出的 sensor class；`run_sqc.py` 会自动标注，`sensor_class.py` 可对整棵结果树（重）标注。
- `VbdMap.png`（V）和 `LeakageMap.png`（nA）逐 pad 显示整数，`N/C` 表示未跨过阈值。`IV_Full.png` 叠加全部 225 条曲线。

`SQCAnalysis.h` 读取第 1、3 列绝对值，线性插值找到严格跨过 0.5 µA 的首个交点。Vbd 按 1.1 V/°C 修正到 20°C，未跨过阈值保留原有 300 V 标记。漏电流在整片 sensor 最小未修正 Vbd 的 0.8 倍处取值。没有可用交点或偏压不在扫描范围内时停止分析。

## 单列 IV 检查

`run.C` 调用 `process_perpad.C`，直接读取 SQC 原始数据，不需要 CQC 输入。

[CQC 与 SQC 比较脚本](../CQC_SQC_com/README_CN.md)

## 绘制 SQC sensor 和 pad 的 Vbd 分布

使用统一脚本 `plot_vbd.py`，通过 `--level` 选择输入和绘图流程。
`sensor-level` 输入 SQC batch results 目录；脚本递归读取各 sensor 的
`sensor_summary.csv`（兼容历史 `crosscheck.csv`），只使用 `Group=Needle(inner)` 这一行，分别绘制 Vbd average
（`Mean`）、Vbd min（`VbdMin`）和 RMS 三张 PDF。默认输出到输入目录下的
`vbd_sensor_plots/`，也可以通过 `--output` 指定目录：

```bash
HGTD-analysis/.venv/bin/python HGTD-analysis/SQC/plot_vbd.py \
  SQC_results/CERN/1nd_batch \
  --level sensor-level \
  --output HGTD-analysis/SQC/plots/1nd_batch_sensor_vbd
```

`pad-level` 输入一个 sensor 的 ROOT 文件，从 `SQC_results` TTree 读取每个 pad
修正到 20°C 的 `vbd_corrected_20C_V`，绘制单张直方图。默认 PDF 写在 ROOT 文件
旁边；此模式下 `--output` 接收 PDF 文件路径：

```bash
HGTD-analysis/.venv/bin/python HGTD-analysis/SQC/plot_vbd.py \
  SQC_results/CERN/1nd_batch/B6_1/Sensor_02/20WS2006000102.root \
  --level pad-level \
  --output HGTD-analysis/SQC/plots/W01-P2_pad_vbd.pdf
```

两个模式都使用 mplhep ATLAS style，标注 `HGTD Internal`，不显示能量标签。
ROOT 文件通过已列入 `HGTD-analysis/requirements.txt` 的 `uproot` 读取。
