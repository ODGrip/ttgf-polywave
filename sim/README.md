# PolyWave Simulation

This folder contains reproducible characterization scripts and testbenches.

## Run Digital Verification

```sh
sim/scripts/run_verilog.sh
```

## Run Extracted DAC Characterization

```sh
sim/scripts/run_extracted_r2r_from_gds.py --mode full
```

## Run Error Decomposition

```sh
sim/scripts/decompose_r2r_error.py --mode full
```

## Generate Plots

```sh
sim/scripts/plot_characterization.py
```

Generated data is written under `sim/_generated/` and should not be committed.

| Path | Purpose |
| ---- | ------- |
| `sim/verilog/tb_polywave_modes.v` | Digital RTL characterization testbench. |
| `sim/scripts/run_verilog.sh` | Compiles and runs the digital suite. |
| `sim/scripts/run_extracted_r2r_from_gds.py` | Extracts and simulates the GDS-derived `r2r_top` path. |
| `sim/scripts/decompose_r2r_error.py` | Separates extracted ladder behavior from real `inv_4` driver behavior. |
| `sim/scripts/plot_characterization.py` | Generates SVG plots from generated CSV outputs. |
