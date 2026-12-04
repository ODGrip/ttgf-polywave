# Simulation Scripts

| Script | Purpose |
| ------ | ------- |
| `run_verilog.sh` | Compile and run the PolyWave digital Verilog characterization suite. |
| `run_extracted_r2r_from_gds.py` | Extract `r2r_top` from GDS, normalize the netlist for ngspice, and run extracted static/corner/PVT/dynamic characterization. |
| `decompose_r2r_error.py` | Compare extracted ladder-only behavior against real `inv_4` drivers with ideal/equivalent R-2R loading. |
| `plot_characterization.py` | Generate characterization SVG plots from CSV outputs under `sim/_generated/figures/`. |
| `run_pin_load_settling.py` | Measure the DAC output resistance (DC, several corners) and the settling with an ideal capacitor on `ua` (default 0, 10, 20, 30 pF) on the extracted netlist. Writes `sim/_generated/pin_load/`. |
| `plot_bench_figures.py` | Run a per-clock RTL trace (iverilog) and draw the `digital_*` waveform figures, the estimated 50 kHz scope view and the pin amplitude versus clock into `docs/figures/`. Use `--no-sim` to reuse existing traces. |

Scripts are intended to run from the repository root and write generated outputs
under `sim/_generated/`.
