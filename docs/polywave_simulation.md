# PolyWave Simulation And Reproducibility

All generated outputs go under `sim/_generated/`.

## Digital Suite

```sh
sim/scripts/run_verilog.sh
```

This compiles `sim/verilog/tb_polywave_modes.v` with `iverilog`, runs it with
`vvp`, and writes:

- `sim/_generated/verilog/polywave_modes.csv`
- `sim/_generated/verilog/digital_metrics.csv`
- `sim/_generated/verilog/polywave_modes.vcd`

Coverage includes reset, generated scenes, direct DAC writes, required
transitions, freeze behavior, and active-low raw polarity.

## Extracted GDS Characterization

```sh
sim/scripts/run_extracted_r2r_from_gds.py --mode full
```

The script:

1. runs KLayout GF180 extraction on `gds/tt_um_odgrip_polywave.gds`;
2. uses `poly_res=1k`;
3. accepts the extraction-only LVS stop when the target netlist is written;
4. normalizes the extracted netlist for ngspice;
5. runs static, corner, PVT, dynamic, and mixed-flow extracted simulations.

For a quick smoke:

```sh
sim/scripts/run_extracted_r2r_from_gds.py --mode smoke
```

## Pin-Load Settling

The extracted dynamic runs leave `ua` unloaded. To simulate the real pin, with
the ladder output resistance and an ideal capacitor on `ua`:

```sh
sim/scripts/run_pin_load_settling.py --loads-pf 0,10,20,30
```

It writes `rout_summary.csv` and `settling_summary.csv` under
`sim/_generated/pin_load/`.

## Plot Generation

```sh
sim/scripts/plot_characterization.py
sim/scripts/plot_bench_figures.py
```

The plotter reads generated CSV files and writes SVGs under
`sim/_generated/figures/`. The checked-in documentation figures are copied from
that generated set.

## Layout Figure Generation

```sh
sim/scripts/render_gds_layout_figures.py
```

This reads `gds/tt_um_odgrip_polywave.gds` with KLayout and renders selected
documentation PNGs from polygon geometry only. GDS text objects are ignored, so
pin/name labels do not cover the useful layout details.

## Error Decomposition

```sh
sim/scripts/decompose_r2r_error.py --mode full
```

This diagnostic run compares the full extracted path against two orthogonal
experiments: extracted ladder with ideal post-inverter sources, and real
`inv_4` drivers with ideal/equivalent R-2R loading. It writes generated decks,
logs, and waves under `sim/_generated/error_decomposition/`.

## 3.3V Driver Replacement Study

```sh
LOCAL_PDK_ROOT="${LOCAL_PDK_ROOT:?set LOCAL_PDK_ROOT}" \
sim/scripts/run_3v3_driver_swap.py --mode full --out-dir sim/_generated/driver_swap_3v3
```

This diagnostic run keeps the GDS-extracted `r2r` ladder and virtually replaces
only the final DAC inverter drivers with local 3.3 V standard-cell inverter
models. It runs unit tests, critical-code sizing, selected full static sweeps,
corner/PVT checks, dynamic transitions, and area estimates.

This is a retrospective what-if flow for studying a possible future driver
change. It does not regenerate or modify the submitted GDS, and the replacement
drivers are not present in the closed submission artifact.

For figure regeneration after a completed run:

```sh
RUN_WORK_DIR="${RUN_WORK_DIR:?set RUN_WORK_DIR}" \
sim/scripts/plot_3v3_driver_swap_results.py --work-dir "$RUN_WORK_DIR"
```

The study outcome is `3V3_DRIVER_IMPROVES_BUT_NOT_ENOUGH`: single 3.3 V
inverters improve the DAC but remain non-monotonic, while the virtual `inv_6 x64`
case recovers typical sampled monotonicity but still fails one targeted PVT
point and is not layout-plausible as a drop-in replacement.

## Main Outputs

| Output | Meaning |
| ------ | ------- |
| `sim/_generated/extraction/klayout_lvs_1k/tt_um_odgrip_polywave_extracted.cir` | Original KLayout target netlist. |
| `sim/_generated/extraction/klayout_lvs_1k/tt_um_odgrip_polywave_extracted.ngspice_pdkres.cir` | ngspice-normalized extracted netlist. |
| `sim/_generated/extraction/klayout_lvs_1k/static/metrics.csv` | Static and corner summary. |
| `sim/_generated/extraction/klayout_lvs_1k/pvt/summary.csv` | PVT summary. |
| `sim/_generated/extraction/klayout_lvs_1k/dynamic/summary.csv` | Dynamic settling summary. |

## Expected Current Result

The scripts are expected to run, but the extracted DAC characterization is
expected to report FAIL because sampled monotonicity fails around
`0x7fff -> 0x8000`. The decomposition run attributes that failure primarily to
the finite output resistance of the physical `inv_4` drivers under ladder load,
not to a ladder bit-ordering error.

The dynamic runs leave the `ua` output unloaded, so their 80 ns settling result
describes the ladder alone, not the physical pin. See
[Output impedance and pin loading](../README.md#output-impedance-and-pin-loading)
for the loaded case.

![Dynamic settling, unloaded output](figures/dynamic_80ns_settling_bar.svg)
