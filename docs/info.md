# PolyWave Tiny Tapeout User Guide

## How it works

PolyWave exposes four analog outputs, `ua[0]..ua[3]`, driven by four intended
16-bit R-2R DAC paths in the submitted custom GDS. A small digital engine
generates four waveforms, or you can write the four DAC codes directly.

**The DAC outputs have no buffer.** Each `ua` pin has about `100 kOhm` output
resistance (simulated), so the pin and probe capacitance filter the signal. Run
the project with a slow clock, about `50 kHz`, to see the waveforms. At
`50 MHz` the outputs show only about `0.1-0.4 V` of averaged signal
(estimated). See the "How to test" section below.

## User Pins

| Pin | Function |
| --- | -------- |
| `ua[0]` | DAC A analog output |
| `ua[1]` | DAC B analog output |
| `ua[2]` | DAC C analog output |
| `ua[3]` | DAC D analog output |
| `ua[4]..ua[7]` | Present in the analog frame, not documented as PolyWave DAC outputs |
| `uo_out[2:0]` | Mirrors `ui_in[2:0]` |
| `uo_out[6:3]` | Sequencer step, a 4-bit counter (`uo_out[3]` is the LSB) |
| `uo_out[7]` | Tempo tick: high for 1 clock at each sequencer step |
| `uio_out[7:0]` | Always zero |
| `uio_oe[7:0]` | Always zero, so `uio_in` is input-only |

Full scale on `ua` is the digital supply `VDPWR`: code `0x0000` is about `0 V`
and code `0xffff` is about `VDPWR`.

## Generated Mode

Set `ui_in[7] = 0`.

| Input | Meaning |
| ----- | ------- |
| `ui_in[5:4]` | Scene select, see the table below |
| `ui_in[3]` | Fast tempo: the sequencer steps every 8192 clocks instead of 65536 |
| `ui_in[6]` | Freeze: stops the phase accumulators (the noise generator keeps running) |
| `ui_in[2:0]` | Adds a small offset to two phase increments: 0-7 to the `f_clk/48` accumulator and 0-28 to the `f_clk/17` accumulator. This is a tiny frequency shift (below 0.1%) |
| `uio_in[7:0]` | Live control: raises the frequency of `ua[0]`, `ua[1]` and `ua[2]`; sets the PWM duty in scenes 1 and 3; `uio_in[3:0]` also shifts the `ua[2]` triangle |

Every output updates its DAC code on **every clock**. The four phase
accumulators have periods of 48.0, 35.6, 25.3 and 17.0 clocks, so with a clock
`f_clk` the waveform frequencies are `f_clk/48.0`, `f_clk/35.6`, `f_clk/25.3`
and `f_clk/17.0`. The outputs also modulate each other a little, so the
frequencies move by up to about 0.6%. The table assumes `uio_in = 0x00` and
`ui_in[2:0] = 0`.

| Scene (`ui_in`) | `ua[0]` | `ua[1]` | `ua[2]` | `ua[3]` |
| --------------- | ------- | ------- | ------- | ------- |
| 0 (`0x00`) | Sawtooth, `f_clk/48.0`, with a quarter-size triangle ripple at `f_clk/17.0`; occasional wrap glitch near the reset (known issue) | Triangle, `f_clk/35.6`, slightly tilted; narrow spike almost to full scale near each minimum (known issue) | Noise-like: triangle at `f_clk/25.3` XORed with a noise word | Triangle `f_clk/17.0` plus sawtooth `f_clk/25.3`, each at half size |
| 1 (`0x10`) | Clean triangle, `f_clk/48.0`; jumps by 1/16 of a period at each sequencer step | PWM square, `f_clk/35.6`, duty `uio_in/512`. **Flat at about 0 V when `uio_in = 0`** | As scene 0 | As scene 0 |
| 2 (`0x20`) | As scene 0 | As scene 0 | Pseudo-random noise from the LFSR (it shifts one bit per clock, so consecutive codes are correlated) | Noise: sawtooth `f_clk/17.0` XORed with the LFSR |
| 3 (`0x30`) | As scene 1 | As scene 1 | As scene 2 | As scene 2 |

At `50 kHz` this gives: `ua[0]` about `1.04 kHz`, `ua[1]` about `1.41 kHz`, the
`f_clk/25.3` component about `1.97 kHz` and the `f_clk/17.0` component about
`2.94 kHz`. These frequencies come from the RTL.

![Generated mode, all scenes](figures/digital_generated_mode_overview.svg)

One figure per scene, with the overflow samples marked:
[scene 0](https://github.com/ODGrip/ttgf-polywave/blob/main/docs/figures/digital_scene0.svg), [scene 1](https://github.com/ODGrip/ttgf-polywave/blob/main/docs/figures/digital_scene1.svg),
[scene 2](https://github.com/ODGrip/ttgf-polywave/blob/main/docs/figures/digital_scene2.svg), [scene 3](https://github.com/ODGrip/ttgf-polywave/blob/main/docs/figures/digital_scene3.svg).
All these figures show DAC codes from RTL simulation, one point per clock.

### `uo_out` and the 7-segment display

`uo_out = {tempo_tick, seq_step[3:0], ui_in[2:0]}`. On the Tiny Tapeout demo
board `uo_out[0..6]` drive segments a..g and `uo_out[7]` drives the decimal
point.

| Output | Segment | Signal | Frequency |
| ------ | ------- | ------ | --------- |
| `uo_out[0..2]` | a, b, c | Copy of `ui_in[0..2]` | static |
| `uo_out[3]` | d | Sequencer bit 0 | `f_clk/131072` square wave |
| `uo_out[4]` | e | Sequencer bit 1 | `f_clk/262144` |
| `uo_out[5]` | f | Sequencer bit 2 | `f_clk/524288` |
| `uo_out[6]` | g | Sequencer bit 3 | `f_clk/1048576` |
| `uo_out[7]` | dp | Tempo tick, 1 clock high every 65536 clocks | `f_clk/65536` pulse |

With `ui_in[3] = 1` all the sequencer frequencies are 8 times higher.

- With a fast clock (MHz), segments d, e, f and g switch too fast to see. Each
  one looks half-lit, and together they form a **"t"**. This is normal. The
  decimal point pulse is too short to see.
- At `50 kHz`, segment d changes every 1.3 s, and d, e, f, g count in binary
  (g changes every 10.5 s).

## Direct DAC Mode

Set `ui_in[7] = 1`. The generated waveforms stop, and each DAC keeps the last
code written to it.

| Input | Meaning |
| ----- | ------- |
| `ui_in[5:4]` | DAC channel select: 0..3 for `ua[0]..ua[3]` |
| `ui_in[3]` | Byte select: low byte when `0`, high byte when `1` |
| `uio_in[7:0]` | Byte value |
| `ui_in[6]` | Rising-edge load strobe (sampled on the clock) |

To write a 16-bit code, write the low byte and the high byte separately with
two load pulses. The new byte is used at once, so between the two writes the
DAC shows a mixed code for a moment. After reset all four DACs are at
`0x8000`.

![Direct writes](figures/digital_direct_write.svg)

## How to test

You need the Tiny Tapeout demo board and an oscilloscope. Full guide:
[docs/bench_test.md](https://github.com/ODGrip/ttgf-polywave/blob/main/docs/bench_test.md).

1. Select PolyWave, set the project clock to **50 kHz**, set `ui_in = 0x00`
   and `uio_in = 0x00`, then reset.
2. Look at `ua[0]..ua[3]` with a 10x probe, DC coupled, about 0.5 V/div and
   1 ms/div. Expected (scene 0): a sawtooth on `ua[0]`, a triangle with a spike
   at the bottom on `ua[1]`, a noise-like signal on `ua[2]`, and on `ua[3]` a
   triangle plus a sawtooth (two frequencies, each at half size), all
   between about 0 V and `VDPWR`, with visible steps.
3. For a clean triangle, set `ui_in = 0x10` and look at `ua[0]`.
4. For DC levels, use direct DAC mode and the MicroPython script in
   [`bench/polywave_direct_dac_test.py`](https://github.com/ODGrip/ttgf-polywave/blob/main/bench/polywave_direct_dac_test.py),
   and measure with a multimeter.

If you only see about 200 mV of noise, the clock is too fast. A "t" on the
display is normal.

## External hardware

An oscilloscope with a 10x probe for the waveforms, and a multimeter for the
DC levels in direct DAC mode. No other hardware is needed.

## Important Characterization Note

The extracted DAC characterization is not a DAC pass. In simulation the
extracted `r2r_top` path is non-monotonic on major-carry transitions.

| Result | Status |
| ------ | ------ |
| Digital direct writes and raw polarity | PASS (simulated) |
| Extracted analog path simulation | RUNS |
| Sampled extracted DAC monotonicity | FAIL (simulated) |
| Root-cause direction | DRIVER_DOMINATED |
| Overall extracted DAC characterization | FAIL |

For bring-up, `0x0000` is expected near `0 V` and `0xffff` near `VDPWR`. Going
from `0x7fff` to `0x8000` the output is expected to go **down** by about
`140 LSB` (about `7 mV` at `3.3 V`, simulated, typical). The extracted ladder
mapping itself is binary; the failure is dominated by physical `inv_4` driver
resistance under ladder load.
