# HGTD 的 CQC–SQC 击穿电压差：原始文献核查

本文采用 `ΔV = V_SQC − V_CQC`，反向偏压以幅值表示。检索截至 2026-12-12，通过 INSPIRE 检索 HGTD、IHEP-IME、LGAD、quality control、temperature、floating 和 guard ring，核对作者公开全文。最接近本次 R&D 的文献是 K. Ma、W. Sun 等的 HGTD 预量产 QC 预印本。它直接比较过两种测试方法，也测过相同阈值的温度系数，但没有给出能归因于 GR 接地状态、可用于修正这三批传感器的电压偏移量。[Ma 等，arXiv:2611.22201v1](https://arxiv.org/abs/2611.22201v1)

## 同一 HGTD 设计的实测结果

| 原文位置 | 对照与结果 | 对本次复核的约束 |
|---|---|---|
| Ma 等，§2、§3.3、Fig. 3 | 对切割后的 IHEP-IME 器件在同一 SQC 台上，以 10 °C 步进从 −40 到 +40 °C 扫描。逐 pad 以 500 nA 定义击穿，代表性 sensor 在各温度的 pad 分布用 Gaussian 拟合，均值随温度的线性拟合为 `Vbd[V] = 165.9 + 1.14 × T[°C]`。 | 直接支持在固定阈值下采用约 +1.1 V/K 的方向和量级。1.10 换成 1.14 只改变每 K 温差 0.04 V。该结果没有标定本批两台设备实际硅温，也没有验证列电流在所有阈值上服从同一系数。[§3.3](https://arxiv.org/pdf/2611.22201v1#page=8) |
| §4.2、Fig. 10 | 对两整片 IHEP-IME wafer、共 104 个 sensor，将每列 15 条逐 pad `I(V)` 在相同电压相加，和 15×1 probe card 同时测列比较；两侧均在 7.5 µA 提取，各 1560 列。Fig. 10(b) 中 needle 的漏电分布明显偏高；作者将漏电标度差主要归于 needle 时 GR 浮置、card 时 GR 接地，并指出接触和采集设置也可能有贡献。 | Fig. 10(a) 中 needle 的 `Vbd` 主峰位于 card 主峰较低电压一侧。图给出各自按峰高归一化的边际分布，不能据图求逐列配对效应或误差，也不能把该图当作本次正 `ΔV` 的直接重复。该实验同时改变了 GR、并接方式和采集条件。[§4.2、Fig. 10](https://arxiv.org/pdf/2611.22201v1#page=14) |
| §5.1、Fig. 12 | 一个 IHEP-IME sensor 在 wafer 级 CQC 逐 pad 测量，UBM 和切割后于 SQC 再逐 pad 测量。作者定义的 `CQC − SQC` 均值为 +0.03 V，pad 间标准差 2.69 V。`I_CQC/I_SQC` 在 `0.8 Vbd` 处均值为 0.26，标准差 0.03。 | 同一例中，漏电有数倍差异，`Vbd` 的平均差仍接近零。本项目符号下均值为 −0.03 V。该例只覆盖一个 sensor 和逐 pad 对逐 pad，不能给出 15×1 测量的 GR 效应。[§5.1、Fig. 12](https://arxiv.org/pdf/2611.22201v1#page=15) |
| §5.2 | USTC-IME 示例的 SQC 比 CQC 低约 10 V。CQC 未监测 chuck 温度，在可控温 SQC 台上把 chuck 设到约 28 °C 后复现了 CQC 结果。 | 这是实测验证温差假说的先例。它的供应方设计、台架、温差历史和偏移符号均与本次不同。[§5.2](https://arxiv.org/pdf/2611.22201v1#page=16) |

预印本 Table 1 将历史 IHEP CQC/SQC 的 chuck 温度列为 22/22 °C，settling time 为 0.03/0.1 s，电压步长为 2/5 V。§4.2 另明确描述了单针 CQC 的浮置接法，故接线应按**具体测量模式**核对。表中的参数可以用于寻找试验日志，不能替代本批实测温度、integration time 或逐步 dwell。论文中的 `Vgl` 用 C–V 提取；使用 I–V 低压拐点时应明确标记为代理量。[Table 1、§2](https://arxiv.org/pdf/2611.22201v1#page=8)

## GR 可能怎样影响读数

Fernández-Martínez 等从 LGAD 周边设计和 TCAD 电流路径说明，在其版图中，接到与主电极相同电位并独立读出的 **collector ring** 可收集周边体电流和表面漏电。文章还区分了用于整形边缘电场的 **floating guard ring** 与这个可读出的 collector ring。把这一结果用于 IHEP-IME 前，应核实可探测 GR 电极在版图及 SMU 回路中的作用，尤其是仪器记录 pad 电流、GR 电流还是共用背电极总电流。[Fernández-Martínez 等，NIM A，§3A、§3C](https://doi.org/10.1016/j.nima.2016.03.049) · [作者全文](https://arxiv.org/pdf/1510.08626)

对正斜率的 pad `I(V)`，若浮置 GR 的唯一作用是在**同一 pad 读出通道**增加正的漏电，则相同阈值会更早跨过。小扰动下 `δV ≈ −δI/(dI/dV)`。因此，该简单分流模型单独给出的符号与当前正 `ΔV` 相反。若浮置同时改变邻 pad 电位、边缘场、雪崩起始位置，或 CQC 仪器把 GR 电流计入列电流，推论的前提就变了。仅以外圈电流差或剔除部分边缘 pad 后的比较，无法测出这些效应。能区分它们的观测量是同一器件、同一实测温度和采集设置，仅切换 GR 时的配对 `ΔV_GR`，以及明确电流回路后的 `I_pad/column`、`I_GR`、`I_back`。

Sun 等在 IHEP-IME 浅碳 LGAD 的 γ 辐照研究中，另用 2×2 原型比较过 GR 与不同数目浮置 pad 的接线组合；作者报告未观察到显著的漏电或 BV 变化。该样品每 pad 为 2×2 mm²，论文没有给出可用于本次 15×15 量产 sensor 的伏特级效应上限。这条结果支持保留“效应可能很小”的假设。把 GR 效应解释为跨设计的固定偏移缺少依据。[W. Sun 等，JINST 18 P06031，§2–3](https://doi.org/10.1088/1748-0221/18/06/P06031) · [作者全文](https://arxiv.org/pdf/2303.05839)

截至上述检索日期，已核对的原始文献支持 GR 接线改变漏电分配，也支持温度改变固定阈值 `Vbd`。对于本批 **温度修正后 SQC 高于 CQC** 的量级和方向，尚未找到同时固定实际硅温、采集和邻 pad 条件，只切换 GR 并复现该偏移的发表结果。
