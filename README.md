# PolyWave

PolyWave is a GF180 Tiny Tapeout mixed-signal waveform source. The RTL generates
four 16-bit DAC code streams; the submitted custom GDS contains the physical
inverter and R-2R ladder path that converts those streams onto `ua[0]..ua[3]`.

This repository uses a custom GDS/LEF submission path. The physical layout in
`gds/` and `lef/` is the artifact that must be characterized for analog DAC
behavior.

## Architecture

```text
polywave_top_digital
  -> internal positive dac_* registers
  -> active-low R2R_Bn_* raw buses
  -> physical GF180 inv_4 cells in GDS
  -> extracted ppolyf_u_1k_6p0 R-2R ladder
  -> ua[0]..ua[3]
```

The raw bus polarity is intentional: `src/project.v` assigns each `R2R_Bn_*`
bus as the inverse of its internal DAC code. The physical `inv_4` cells in the
custom layout perform the second inversion before the ladder.

![Raw polarity](docs/figures/digital_raw_polarity.svg)

## Physical Layout

The submitted GDS places the digital waveform engine in the upper portion of
the macro and the four repeated R-2R DAC ladders along the lower edge. The
layout figures below are rendered from GDS polygons only; text labels are
hidden so they do not cover the DAC geometry.

![GDS layout overview](docs/figures/layout_gds_overview.png)

The DAC area has four repeated ladder regions with the final inverter/route
interface immediately above them.

![R-2R driver region](docs/figures/layout_r2r_driver_region.png)

## Current Characterization Status

The extracted DAC characterization is complete enough to identify a real
problem:

```text
DAC_EXTRACTED_CHARACTERIZATION_FAIL
```

The extracted `r2r_top` path simulates and dynamically settles to its own DC
target, but the sampled static transfer is non-monotonic at major carry points,
especially `0x7fff -> 0x8000`.

| Area | Status | Evidence |
| ---- | ------ | -------- |
| Digital Verilog suite | PASS | 49 direct writes, 16 generated-mode cases, active-low raw polarity verified. |
| GDS extraction | PASS for extraction-only | KLayout writes the target netlist with `poly_res=1k`; LVS compare stop is due missing schematic reference. |
| Extracted static DAC | FAIL | Sampled monotonicity fails; worst transition is `0x7fff -> 0x8000`. |
| Extracted corner/PVT | FAIL | All tested corner and PVT groups retain the major-carry failure. |
| Extracted dynamic settling | PASS to extracted target | At 80 ns, settling error versus extracted DC target is below `0.01 LSB`. |
| Error decomposition | DRIVER_DOMINATED | Extracted ladder with ideal drivers is monotonic; real `inv_4` drivers with equivalent R-2R loading reproduce the failure. |

![Static transfer](docs/figures/static_transfer_extracted_vs_ideal.svg)

![Static error](docs/figures/static_error_lsb.svg)

## Key Result

Typical `3.3 V`, `27 C` extracted static sweep:

| Metric | Result |
| ------ | -----: |
| sampled points | 273 |
| output min | `0.000000010 V` |
| output max | `3.299946980 V` |
| estimated LSB | `50.353963 uV` |
| sampled monotonicity | `FAIL` |
| worst code | `0x8000` |
| worst error | `-131.925 LSB` |
| worst sampled transition | `0x7fff -> 0x8000` |
| worst sampled DNL | `-140.900 LSB` |

![Midscale zoom](docs/figures/static_zoom_7fff_8000.svg)

The extracted ladder bit weights are binary under the formal labels, so the
major-carry failure is not explained by a ladder bit permutation. The failure is
driver dominated: physical `inv_4` output resistance loads the R-2R network
enough to break monotonicity.

A post-submission 3.3 V driver replacement study confirms that interpretation.
It is a retrospective what-if analysis, not a change to the submitted GDS. The
GDS artifact that was submitted contains the current 5 V `inv_4` driver path and
has the characterization results above. Single local 3.3 V inverters improve the
major-carry error but remain non-monotonic; the first virtual parallel case that
recovers typical sampled monotonicity is `inv_6 x64`, reducing the `0x8000`
error to `-0.576 LSB`. That result is useful as a possible future respin
direction, but it is not part of the closed submission and is not a drop-in fix:
it still fails one targeted PVT point and has a four-channel driver-cell area
estimate of `89915.392 um2`.

![3.3V driver swap](docs/figures/driver_swap_error_overlay.png)

## Reproducibility

Run in the GF180 tool environment:

```sh
sim/scripts/run_verilog.sh
sim/scripts/run_extracted_r2r_from_gds.py --mode full
sim/scripts/decompose_r2r_error.py --mode full
LOCAL_PDK_ROOT="${LOCAL_PDK_ROOT:?set LOCAL_PDK_ROOT}" sim/scripts/run_3v3_driver_swap.py --mode full
sim/scripts/plot_characterization.py
```

Generated CSV, netlists, logs, and intermediate figures are written under
`sim/_generated/`, which is intentionally ignored by git.

## Documentation

- [Tiny Tapeout user guide](docs/info.md)
- [Architecture](docs/polywave_architecture.md)
- [Simulation and reproducibility](docs/polywave_simulation.md)
- [Extracted DAC characterization](docs/polywave_characterization.md)
