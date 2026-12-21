# SQC vs CQC 击穿电压偏移诊断 — 目录索引

**当前有效结果一律以 `serial_audit_CN.md` 为准**，数据在 `serial_matched/{plots,tables}/`。

## 文件说明

| 文件/目录 | 内容 |
|---|---|
| `serial_audit_CN.md` | **主报告**：按完整 sensor 序列号配对后的 S1–S3 复核结果（2026-12-12） |
| `serial_matched/plots/` | 正确配对的全部诊断图（s0 example curves ×81 + s1–s3 图） |
| `serial_matched/tables/` | 正确配对的表格：`audit_pairing.csv`（逐条新旧配对清单）、`audit_sensors.csv`、`audit_cohorts.csv`、`raw_bracket_checks.csv` 及 s1–s3 各表 |
| `serial_matched/{job.sh,submit.sh,logs/}` | HTCondor 批量重跑脚本与日志 |
| `summarize_serial_audit.py` | 汇总脚本（生成 audit 报告中的统计） |
| `bench_protocol_CN.md` + `bench_run_sheet.csv` | 台架复核实验方案（GR 接线/电流回路/采集时序）与记录表 |
| `literature_review_CN.md` | 相关文献调研 |

## 核心结论（详见 serial_audit_CN.md）

- 按序列号正确配对后，SQC 相对 CQC 的固定电流击穿电压偏移**仍为正**：81 颗中 80 颗为正，sum15 口径合并中位 **+6.98 V**（wafer 级 bootstrap 95% 区间 [6.38, 7.44]）；
- 偏移集中在**雪崩倍增区**：ΔV(I) 从 0.1 µA/pad 的 ≈0 单调升至 2 µA/pad 的 +8.47 V；7.5 µA 处陡度比 S_CQC/S_sum15 中位 3.26；
- 插值方式、钳位设置、外圈 pad 等替代解释均被排除。

## 历史结果清理记录

2026-12-21：本目录原 `plots/`、`tables/`（2026-12-08 旧版分析）**已删除**。旧版在 `B<lot>_<wafer>/` 目录按"首个匹配文件"取 CQC 曲线、未用 pos/序列号，同一 wafer 目录下存在多个 die 的测量，81 条配对中 59 条错配（逐条清单保留在 `serial_matched/tables/audit_pairing.csv`），由此得到的"60 个硬短路 CQC 通道""165–195 V 窗口偏差 +0.5 V""Tp 相关性"等结论作废。旧版数字可由 `audit_pairing.csv` 中的 `old_serial_ch1` 列追溯，或用现版脚本改回旧匹配逻辑复现。
