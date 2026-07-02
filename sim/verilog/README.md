# Verilog Simulation

`tb_polywave_modes.v` instantiates `polywave_top_digital` and verifies reset,
generated mode, freeze behavior, direct DAC writes, required direct-code
transitions, and active-low `R2R_Bn_*` polarity.

Run from the repository root:

```sh
sim/scripts/run_verilog.sh
```

Generated outputs are written under `sim/_generated/verilog/`.

