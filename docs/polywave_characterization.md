# PolyWave Extracted DAC Characterization

Final extracted DAC classification:

```text
DAC_EXTRACTED_CHARACTERIZATION_FAIL
```

The extracted path is simulable, but sampled static monotonicity fails. All
results on this page are simulated. Unless a section says otherwise, nothing is
connected to the `ua` output in these simulations. The real pin sees about
`100 kOhm` with no buffer; see
[Output impedance and pin loading](../README.md#output-impedance-and-pin-loading).

## Digital Result

| Metric | Result |
| ------ | -----: |
| direct writes checked | 49 |
| generated-mode cases | 16 |
| critical digital failures | 0 |
| active-low raw polarity | PASS |

![Direct write](figures/digital_direct_write.svg)

![Freeze behavior](figures/digital_freeze_behavior.svg)

## Static Extracted Result

![Static transfer](figures/static_transfer_extracted_vs_ideal.svg)

![Static error](figures/static_error_lsb.svg)

![Sampled DNL](figures/static_sampled_dnl.svg)

| Metric | Typical result |
| ------ | -------------- |
| sampled points | 273 |
| output min | `0.000000010 V` |
| output max | `3.299946980 V` |
| estimated LSB | `50.353963 uV` |
| sampled monotonicity | FAIL |
| worst code | `0x8000` |
| worst error | `-131.925 LSB` |
| worst transition | `0x7fff -> 0x8000` |
| worst sampled DNL | `-140.900 LSB` |

![Byte carry zoom](figures/static_zoom_00ff_0100.svg)

![Midscale zoom](figures/static_zoom_7fff_8000.svg)

## Corner Result

![Corner overlay](figures/corner_transfer_overlay.svg)

![Corner worst error](figures/corner_worst_error_bar.svg)

| Corner | Resistor lib | Points | Monotonicity | Worst code | Worst error |
| ------ | ------------ | -----: | ------------ | ---------- | ----------: |
| typical | `res_typical` | 273 | FAIL | `0x8000` | `-131.925 LSB` |
| ff | `res_ff` | 10 | FAIL | `0x8000` | `-130.608 LSB` |
| ss | `res_ss` | 10 | FAIL | `0x8000` | `-144.124 LSB` |
| fs | `res_typical` | 10 | FAIL | `0x8000` | `-162.948 LSB` |
| sf | `res_typical` | 10 | FAIL | `0x8000` | `-106.264 LSB` |

## PVT Result

![PVT midscale heatmap](figures/pvt_midscale_error_heatmap.svg)

![PVT worst error](figures/pvt_worst_error_bar.svg)

| Metric | Value |
| ------ | ----- |
| PVT groups | 45 |
| code samples | 270 |
| worst point | `fs`, `3.0 V`, `125 C` |
| worst code | `0x8000` |
| worst error | `-254.542 LSB` normalized to VDD |
| sampled monotonicity | FAIL in all PVT groups |

## Dynamic Result

Dynamic simulation compares each transition against the destination DC operating
point of the same extracted netlist. In these runs the `ua` output is
**unloaded**: no pad, board or probe capacitance. They show that the ladder and
drivers are fast, not how fast the pin is. With 10-30 pF on the pin the
full-scale step needs about `12-37 us` to settle within 0.5 LSB (simulated, see
[the loaded table in the README](../README.md#output-impedance-and-pin-loading)).

![80 ns settling](figures/dynamic_80ns_settling_bar.svg)

![Settling samples](figures/dynamic_settling_error_samples.svg)

| Corner | Max settling @80 ns vs extracted target | Max total @80 ns vs ideal |
| ------ | --------------------------------------: | ------------------------: |
| typical | `0.008 LSB` | `131.925 LSB` |
| ff | `0.009 LSB` | `130.608 LSB` |
| ss | `0.009 LSB` | `144.124 LSB` |
| fs | `0.009 LSB` | `162.948 LSB` |
| sf | `0.007 LSB` | `106.264 LSB` |

With no load on the pin, the output settles within 80 ns. The remaining 80 ns
total error is static DAC error, not dynamic settling error. This 80 ns figure
does not apply to the physical `ua` pin.

## Error Decomposition

A follow-up decomposition separated the extracted ladder from the physical
`inv_4` drivers.

![Ladder-only error](figures/error_decomp_ladder_ideal_error.svg)

![Driver-equivalent error](figures/error_decomp_driver_equiv_error.svg)

| Case | Drivers | Ladder | Monotonicity | Error at `0x8000` | Major-carry step |
| ---- | ------- | ------ | ------------ | ----------------: | ---------------: |
| Extracted ladder only | ideal | extracted `r2r` | PASS | `0.000 LSB` | `+1.000 LSB` |
| Driver-equivalent | real `inv_4` | calibrated ideal R-2R | FAIL | `-131.925 LSB` | `-139.900 LSB` |
| Baseline extracted | real `inv_4` | extracted `r2r` | FAIL | `-131.925 LSB` | `-139.900 LSB` |

The extracted ladder bit weights are binary under the formal labels: S0 is LSB,
S15 is MSB, the MSB weight is `32768 LSB`, and the lower-bit sum is
`32767 LSB`.

![Extracted ladder bit weights](figures/error_decomp_bit_weights.svg)

The root-cause classification is:

```text
DRIVER_DOMINATED
```

The physical `inv_4` cells are not ideal voltage sources relative to the ladder
load. Their finite output resistance becomes part of the DAC network and breaks
major-carry monotonicity.

![Error decomposition corner summary](figures/error_decomp_corner_summary.svg)

## 3.3V Driver Replacement Study

This is a post-submission retrospective study. It does not describe the GDS that
was submitted, and it does not modify the submitted layout. The submitted GDS
contains the current 5 V `inv_4` final-driver path; the failing extracted
characterization above is the result for that closed artifact.

The virtual replacement study tested local GF180 3.3 V standard-cell inverters
against the extracted GDS `r2r` ladder to evaluate a possible future respin
direction. The result is:

```text
3V3_DRIVER_IMPROVES_BUT_NOT_ENOUGH
```

The best single 3.3 V inverter tested, `gf180mcu_as_sc_mcu7t3v3__inv_6`,
improves the midscale error but does not restore monotonicity. The first tested
variant that is monotonic in the full typical sampled sweep is `inv_6 x64`.
That virtual parallel driver reduces the `0x8000` error from `-131.926 LSB` to
`-0.576 LSB` and makes the typical major-carry step positive at `+0.318 LSB`.

![3.3V driver swap error overlay](figures/driver_swap_error_overlay.png)

![3.3V driver size sweep](figures/driver_size_vs_major_carry_step.png)

However, `inv_6 x64` is not a robust fix. In targeted PVT it still fails local
major-carry monotonicity at `ff`, `3.0 V`, `125 C`, where the major-carry step
is `-0.0437 LSB`. It also has a very large physical implication: the
four-channel, 64-driver bounding-box estimate is `89915.392 um2`, about
`84.1%` of the macro area estimate before added routing.

![3.3V driver PVT worst case](figures/driver_swap_pvt_worst_case.png)

Dynamic checks (unloaded output) settle to each circuit's extracted DC target. At 80 ns, the
`inv_6 x64` `0x7fff -> 0x8000` settling error versus target is only
`-0.0008 LSB`; the remaining `-0.577 LSB` total error is static DAC error.

![3.3V driver dynamic major carry](figures/driver_swap_dynamic_major_carry.png)

The practical interpretation is that the DAC failure is confirmed to be driver
strength dominated, but a simple 3.3 V standard-cell inverter swap is not enough
for signoff. A custom low-output-resistance 3.3 V driver, larger margin than the
tested virtual `x64`, or a DAC topology/layout change would be needed in a
future layout revision.

## Mixed-Flow Demo

![Mixed flow](figures/mixed_flow_direct_sequence.svg)

The mixed-flow demonstration uses Verilog direct-mode raw bus evidence and then
drives the extracted `r2r_top` with corresponding raw active-low PWL sources.

## Final Status

| Topic | Status |
| ----- | ------ |
| Digital direct mode | PASS |
| Extracted simulation flow | PASS |
| Static DAC monotonicity | FAIL |
| Dynamic settling to extracted target, unloaded output | PASS |
| Dynamic settling with 10-30 pF on the pin | `12-37 us` to 0.5 LSB, simulated |
| Driver strength | FAIL for DAC linearity |
| Overall extracted DAC characterization | FAIL |
