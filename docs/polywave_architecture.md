# PolyWave Architecture

## Blocks

PolyWave has a small digital waveform engine and a custom analog layout.

| Block | Role |
| ----- | ---- |
| `tt_um_odgrip_polywave` | Tiny Tapeout-compatible top wrapper. |
| `polywave_top_digital` | RTL waveform engine and direct DAC register interface. |
| `polywave_top_analog_stub` | Verilog boundary placeholder for the custom GDS analog path. |
| `r2r_top` | Extracted GDS subpath containing physical `inv_4` cells and one R-2R ladder. |

## Physical Layout Context

The custom GDS is the analog artifact being characterized. The upper macro area
contains the digital waveform engine and routing, while the lower edge contains
four repeated R-2R DAC ladder regions. These layout figures are rendered from
GDS polygon geometry only; GDS text labels are intentionally omitted.

![GDS overview](figures/layout_gds_overview.png)

The lower analog band shows the four DAC channels side by side. The row above
the ladders contains the final inverter/routing interface that loads the
extracted ladder in the DAC simulations.

![R-2R driver and ladder region](figures/layout_r2r_driver_region.png)

A single-channel crop makes the repeated resistor structure visible without
pin/name labels covering the geometry.

![R-2R channel detail](figures/layout_r2r_channel_detail.png)

## Polarity Boundary

The digital DAC registers are positive binary codes. The layout-facing buses are
active-low:

```verilog
assign R2R_Bn_0 = ~dac_0;
assign R2R_Bn_1 = ~dac_1;
assign R2R_Bn_2 = ~dac_2;
assign R2R_Bn_3 = ~dac_3;
```

The physical GDS contains `gf180mcu_fd_sc_mcu7t5v0__inv_4` cells before the
ladder input nodes, so the extracted simulation must drive raw active-low
`R2R_Bn_*` pins and let the physical inverters perform the inversion.

![Raw polarity](figures/digital_raw_polarity.svg)

## Extracted Formal Mapping

KLayout extraction anonymizes the local `r2r_top` formals, but the top-level
instance and digital cell pins preserve the mapping to `R2R_Bn_x[n]`.

| `r2r_top` raw formal index | Connected logical raw bit |
| -------------------------: | ------------------------- |
| 0 | `R2R_Bn_x[0]` |
| 1 | `R2R_Bn_x[2]` |
| 2 | `R2R_Bn_x[8]` |
| 3 | `R2R_Bn_x[4]` |
| 4 | `R2R_Bn_x[10]` |
| 5 | `R2R_Bn_x[6]` |
| 6 | `R2R_Bn_x[12]` |
| 7 | `R2R_Bn_x[14]` |
| 8 | `R2R_Bn_x[3]` |
| 9 | `R2R_Bn_x[5]` |
| 10 | `R2R_Bn_x[7]` |
| 11 | `R2R_Bn_x[15]` |
| 12 | `R2R_Bn_x[1]` |
| 13 | `R2R_Bn_x[13]` |
| 14 | `R2R_Bn_x[9]` |
| 15 | `R2R_Bn_x[11]` |

This non-sequential formal order is handled by the extracted simulation runner.

## Physical DAC Finding

The extracted transfer failure is tied to major-carry behavior, not to a missing
raw-bus inversion in the testbench.

![Midscale zoom](figures/static_zoom_7fff_8000.svg)
