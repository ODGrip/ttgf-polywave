# PolyWave Tiny Tapeout User Guide

PolyWave exposes four analog outputs, `ua[0]..ua[3]`, driven by four intended
16-bit R-2R DAC paths in the submitted custom GDS.

## User Pins

| Pin | Function |
| --- | -------- |
| `ua[0]` | DAC A analog output |
| `ua[1]` | DAC B analog output |
| `ua[2]` | DAC C analog output |
| `ua[3]` | DAC D analog output |
| `ua[4]..ua[7]` | Present in the analog frame, not documented as PolyWave DAC outputs |
| `uo_out[2:0]` | Mirrors `ui_in[2:0]` |
| `uo_out[6:3]` | Sequencer step |
| `uo_out[7]` | Tempo tick |
| `uio_out[7:0]` | Always zero |
| `uio_oe[7:0]` | Always zero, so `uio_in` is input-only |

## Generated Mode

Set `ui_in[7] = 0`.

| Input | Meaning |
| ----- | ------- |
| `ui_in[5:4]` | Scene select |
| `ui_in[3]` | Fast internal tempo select |
| `ui_in[6]` | Phase-freeze control |
| `ui_in[2:0]` | Live modulation bits |
| `uio_in[7:0]` | Live modulation/control byte |

![Generated mode](figures/digital_generated_mode_overview.svg)

## Direct DAC Mode

Set `ui_in[7] = 1`.

| Input | Meaning |
| ----- | ------- |
| `ui_in[5:4]` | DAC channel select |
| `ui_in[3]` | Byte select: low byte when `0`, high byte when `1` |
| `uio_in[7:0]` | Byte value |
| `ui_in[6]` | Rising-edge load strobe |

To write a 16-bit code, write low byte and high byte separately with two load
pulses.

![Direct writes](figures/digital_direct_write.svg)

## Important Characterization Note

The current extracted DAC characterization is not a DAC pass. The extracted
`r2r_top` path is non-monotonic on sampled major-carry transitions.

| Result | Status |
| ------ | ------ |
| Digital direct writes and raw polarity | PASS |
| Extracted analog path simulation | RUNS |
| Sampled extracted DAC monotonicity | FAIL |
| Root-cause direction | DRIVER_DOMINATED |
| Overall extracted DAC characterization | FAIL |

For bring-up, `0x0000` is expected near low output and `0xffff` near high
output, but major-carry behavior around `0x7fff -> 0x8000` should be treated as
known-bad based on extracted simulation. The extracted ladder mapping itself is
binary; the failure is dominated by physical `inv_4` driver resistance under
ladder load.
