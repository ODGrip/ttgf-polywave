# Simulation Scripts

| Script | Purpose |
| ------ | ------- |
| `run_verilog.sh` | Compile and run the PolyWave digital Verilog characterization suite. |
| `run_extracted_r2r_from_gds.py` | Extract `r2r_top` from GDS, normalize the netlist for ngspice, and run extracted static/corner/PVT/dynamic characterization. |
| `decompose_r2r_error.py` | Compare extracted ladder-only behavior against real `inv_4` drivers with ideal/equivalent R-2R loading. |
| `plot_characterization.py` | Generate characterization SVG plots from CSV outputs under `sim/_generated/figures/`. |

Scripts are intended to run from the repository root and write generated outputs
under `sim/_generated/`.
