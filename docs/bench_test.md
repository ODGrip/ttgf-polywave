# PolyWave Bench Test Guide

This guide explains how to test PolyWave (`tt_um_odgrip_polywave`) on a
TTGF0P3 chip with the Tiny Tapeout demo board. It lists what you should see on
every output, and what it means if you see something else.

Every number says where it comes from:

- **measured**: seen on TTGF0P3 silicon;
- **simulated**: RTL simulation, or SPICE on the extracted layout netlist (the
  load on the `ua` pin is stated);
- **estimated**: simple model, for example the RC model of the pin.

All voltages assume a full scale of `3.3 V`. The DAC full scale is the digital
supply `VDPWR`; if your `VDPWR` is different, scale the voltages by
`VDPWR / 3.3 V`.

## 1. The one thing to know first

**The DAC outputs have no buffer.** Each `ua` pin is the output of an R-2R
ladder with about `100 kOhm` output resistance (simulated: `103.7 kOhm`
typical, `77-133 kOhm` over corners). With 10-30 pF of pad, board and probe
capacitance, the pin is a low-pass filter with a time constant of
`1-3 us` (estimated: simulated output resistance times an estimated
capacitance).

In generated mode the DAC code changes on **every clock**, and the waveform
periods are only 17 to 48 clocks. So:

- at a `50 MHz` clock the waveforms are averaged away, and you see
  only about `0.1-0.4 V` of noise-like signal (estimated, 20 pF);
- at **`50 kHz`** every code lasts `20 us` and the pin settles fully: you see
  stepped waveforms from about `0 V` to about `3.3 V` (estimated). On silicon,
  Matt Venn saw the expected stepped triangle, with the `ua[1]` spike, on at
  least one output at `50 kHz` (measured; amplitude not measured yet).

Use a `50 kHz` project clock for everything in this guide.

## 2. Equipment and setup

- Tiny Tapeout demo board with a TTGF0P3 chip and the MicroPython SDK.
- Oscilloscope, at least 2 channels; any bandwidth is enough at `50 kHz`.
- 10x probes (10 MOhm). A 1x probe (1 MOhm) works, but reads about 9% low
  because of the `100 kOhm` output resistance.
- A multimeter for DC levels. A 10 MOhm meter reads about 1% low (estimated:
  `10 MOhm / (10 MOhm + 103.7 kOhm) = 0.990`).

Setup from the MicroPython REPL:

```python
from ttboard.demoboard import DemoBoard
from ttboard.mode import RPMode

tt = DemoBoard.get()
tt.shuttle.tt_um_odgrip_polywave.enable()
tt.mode = RPMode.ASIC_RP_CONTROL
tt.uio_oe_pico.value = 0xFF   # the RP2040 drives uio_in
tt.uio_in.value = 0x00
tt.ui_in.value = 0x00         # scene 0, generated mode
tt.clock_project_PWM(50000)   # 50 kHz
tt.reset_project(True)
tt.reset_project(False)
```

Drive `uio_in` from the RP2040 as shown, or set it to zero some other way.
If it floats, it changes the waveform frequencies and the PWM.

Scope settings to start with:

| Setting | Value |
| ------- | ----- |
| Coupling | DC |
| Probe | 10x |
| Vertical | `0.5 V/div`, offset so that `0-3.3 V` fits on screen |
| Horizontal | `1 ms/div` (about one period of `ua[0]` per division) |
| Trigger | rising edge on the channel you look at, about `1.6 V` |
| Acquisition | normal; turn on a 20 MHz bandwidth limit if the scope has one |

## 3. What you should see in generated mode

Set `ui_in[7] = 0`. The scene is `ui_in[5:4]`. Periods and frequencies below
come from the RTL and are for a `50 kHz` clock, with `uio_in = 0x00` and
`ui_in[2:0] = 0`.

| Scene, `ui_in` | `ua[0]` | `ua[1]` | `ua[2]` | `ua[3]` |
| -------------- | ------- | ------- | ------- | ------- |
| 0, `0x00` | Sawtooth, period `0.96 ms` (`1.04 kHz`), with a small ripple; in about 1 period out of 5, a bottom-top-bottom glitch near the reset | Stepped triangle, period `0.71 ms` (`1.41 kHz`), with a **narrow spike almost to full scale near each minimum** | Noise-like, with a component at `1.97 kHz` | Sum of a `2.94 kHz` triangle and a `1.97 kHz` sawtooth, each at half size |
| 1, `0x10` | **Clean triangle**, period `0.96 ms`; every 1.31 s it jumps by 1/16 of a period | **Flat at about 0 V** (PWM with zero duty because `uio_in = 0`) | As scene 0 | As scene 0 |
| 2, `0x20` | As scene 0 | As scene 0 | Pseudo-random noise (LFSR), full scale | Pseudo-random noise (sawtooth XOR LFSR), full scale |
| 3, `0x30` | As scene 1 | As scene 1 | As scene 2 | As scene 2 |

All waveforms go from about `0 V` to about `3.3 V`. At `50 kHz` each DAC code
is a visible flat step of `20 us`.

![Estimated scope view at 50 kHz](figures/scope_50khz_pin.svg)

The figure above is estimated: RTL codes, RC model with `103.7 kOhm` and
20 pF on the pin, full scale `3.3 V`.

To see the PWM in scenes 1 and 3, set `uio_in` to a non-zero value. The duty
cycle is `uio_in / 512`, so `uio_in = 0x80` gives 25%.

### Clean triangle

For the simplest check of one DAC, set `ui_in = 0x10` and look at `ua[0]`: a
triangle from about `0 V` to about `3.3 V` with period `0.96 ms`. About every
`1.31 s` (each sequencer step) the triangle jumps forward by 1/16 of a period.
This is expected.

### `uo_out` and the 7-segment display

`uo_out = {tempo_tick, seq_step[3:0], ui_in[2:0]}`. Segments a, b, c copy
`ui_in[0..2]`. Segments d, e, f, g show a 4-bit counter. The decimal point is
the tempo tick.

| Pin | Segment | At `50 kHz` | At `50 MHz` |
| --- | ------- | ----------- | ----------- |
| `uo_out[0..2]` | a, b, c | Copy of `ui_in[0..2]` | Copy of `ui_in[0..2]` |
| `uo_out[3]` | d | Changes every `1.31 s` | `381 Hz`, looks half-lit |
| `uo_out[4]` | e | Changes every `2.6 s` | `191 Hz` |
| `uo_out[5]` | f | Changes every `5.2 s` | `95 Hz` |
| `uo_out[6]` | g | Changes every `10.5 s` | `48 Hz` |
| `uo_out[7]` | dp | `20 us` pulse every `1.31 s` | `20 ns` pulse every `1.31 ms` |

At a fast clock segments d, e, f and g look steadily half-lit and form a
**"t"**. This is normal; it was also seen on silicon. With `ui_in[3] = 1`
only the sequencer is 8 times faster: segments d-g, the decimal point and the
1/16-period jumps of the scene 1 triangle. The waveform frequencies do not
change.

## 4. Direct DAC mode

The script [`bench/polywave_direct_dac_test.py`](../bench/polywave_direct_dac_test.py)
writes fixed codes to the four DACs, so you can measure them with a
multimeter. Copy it to the board and run it, for example with
`mpremote run bench/polywave_direct_dac_test.py`. It uses a `1 MHz` project
clock; the DAC outputs are static in direct mode, so the clock does not matter
for them.

Each 16-bit code is written as two bytes, low byte first. The DAC uses each
byte as soon as it is loaded, so for about 2-3 ms between the two writes the
DAC shows a mixed code. For example `0x7fff -> 0x8000` goes through `0x7f00`.
A scope shows this as a short extra step; a multimeter does not.

### Static levels

The script sets all four DACs to `0x0000`, `0x8000` and `0xffff`, 10 s each.

| Code | Simulated, unloaded | Expected with a 10 MOhm meter (estimated) |
| ---- | ------------------: | ----------------------------------------: |
| `0x0000` | `0.000 V` | `0.000 V` |
| `0x8000` | `1.6434 V` | `1.626 V` |
| `0xffff` | `3.2999 V` | `3.266 V` |

Simulated: extracted netlist, typical, `27 C`, `VDPWR = 3.3 V`. `0x8000` is
`6.6 mV` below the ideal mid scale because of the mid-scale error described
below. The four outputs should agree within a few mV. A large difference
between outputs, or a level stuck at `0 V` or full scale, is a real problem.

### Slow staircase

All four DACs step through the high byte, `0x0000` to `0xff00` in 256 steps,
about 8 s in total. On the scope (`1 s/div`, `0.5 V/div`) this is a slow ramp.
Zoomed in, each step is about 256 LSB, `13 mV`. The steps at the major
carries are smaller because the DAC is sub-binary. Estimated, typical: nodal
model of the ladder with the simulated `inv_4` resistances (this model matches
the extracted SPICE result at mid scale within 1.5%):

| Step | Expected size |
| ---- | ------------: |
| normal step | about `260 LSB`, `13.1 mV` |
| `0x3f00 -> 0x4000` | about `182 LSB`, `9.2 mV` |
| `0xbf00 -> 0xc000` | about `198 LSB`, `10.0 mV` |
| `0x7f00 -> 0x8000` | about `119 LSB`, `6.0 mV` |

### Mid-scale step `0x7fff -> 0x8000`

The script switches DAC A (`ua[0]`) between `0x7fff` and `0x8000`, 1 s each,
five times. In an ideal DAC the output would go **up** by 1 LSB (`50 uV`).
The extracted-layout simulation predicts that it goes **down**:

| Condition | Step `V(0x8000) - V(0x7fff)` | Source |
| --------- | ---------------------------: | ------ |
| Typical, `3.3 V`, `27 C` | `-140 LSB`, `-7.0 mV` | Simulated, extracted netlist, unloaded |
| All 5 corners at `3.3 V`, `27 C` | `-133` to `-153 LSB`, `-6.7` to `-7.7 mV` | Simulated, extracted PVT grid |
| PVT grid, `3.0-3.6 V`, `-40` to `125 C` | `-88` to `-239 LSB`, `-4.8` to `-11.0 mV` | Simulated, extracted PVT grid, 45 points |

The PVT grid and its source are described in
[the characterization page](polywave_characterization.md#pvt-result).

A 10 MOhm meter makes the step about 1% smaller; that does not matter here.

Note the difference between two numbers in the characterization pages:
`-131.9 LSB` is the **error of code `0x8000`** against an ideal DAC
(typical). The **step** from `0x7fff` is larger, `-139.8 LSB`, because
`0x7fff` itself is about 9 LSB high. On the bench you measure the step.

Measure the step with the meter on a fixed range (for example 2 V), so that
the range does not change between the two codes. Please report the two
voltages, `VDPWR`, and the board temperature if you know it.

## 5. Troubleshooting

| Symptom | Cause | What to do |
| ------- | ----- | ---------- |
| Only about 200 mV of noise on one output, nothing on the others | Clock too fast. The `100 kOhm` output and the pin capacitance average the waveform. Measured on silicon, explained by the RC estimate. | Set the project clock to `50 kHz`. |
| Small, rounded waveforms instead of steps | Clock still too fast for the load. | Lower the clock, see the table below. Remove extra cable capacitance. |
| Narrow spike almost to full scale near each minimum of the `ua[1]` triangle | RTL bug: 16-bit adder overflow in `wave_1` (`src/project.v` line 139). | Expected in scenes 0 and 2. Use scene 1 (`ui_in = 0x10`) and `ua[0]` for a clean triangle. |
| `ua[0]` sawtooth sometimes jumps bottom-top-bottom near the reset, for up to about 11 clocks | RTL bug: overflow in `wave_0` (`src/project.v` line 138). About 18% of the periods (RTL simulation). | Expected in scenes 0 and 2. |
| `ua[1]` flat at 0 V | Scene 1 or 3 with `uio_in = 0`: PWM duty is zero. | Set `uio_in` to a non-zero value, or use scene 0. |
| "t" on the display | Normal with a clock of a few MHz or more: segments d, e, f, g switch faster than the eye can see. | Nothing, if the clock is fast. At `50 kHz` you should instead see d, e, f, g count slowly; a steady "t" at `50 kHz` means the project clock is not `50 kHz`. |
| Waveforms change frequency for no reason | `uio_in` is floating. | Drive `uio_in` from the RP2040 (`uio_oe_pico = 0xFF`). |
| `ua[2]` keeps moving with `ui_in[6] = 1` (freeze) | The noise generator is not frozen. Known issue. | Expected. |
| Sequencer stops for a long time after setting `ui_in[3]` | Tempo counter must wrap first (up to about 1 million clocks, 21 s at `50 kHz`). Known issue. | Set `ui_in[3]` before reset, or wait. |
| DC levels about 9% low | 1x probe or 1 MOhm input. | Use a 10x probe or a 10 MOhm meter. |
| `0x8000` lower than `0x7fff` | Expected: driver resistance makes the DAC non-monotonic at mid scale. | Report the two values. |

## 6. Expected amplitude versus clock

Peak-to-peak amplitude on the pin in scene 0, estimated: RTL codes, RC model
with `103.7 kOhm`, full scale `3.3 V`. Each range goes from the smallest to the
largest of the four outputs.

| Clock | 10 pF | 20 pF | 30 pF |
| ----: | ----: | ----: | ----: |
| 50 MHz | 0.20-0.70 V | 0.11-0.38 V | 0.08-0.26 V |
| 25 MHz | 0.37-1.17 V | 0.20-0.70 V | 0.14-0.49 V |
| 10 MHz | 0.79-2.13 V | 0.45-1.38 V | 0.32-1.02 V |
| 5 MHz | 1.35-2.77 V | 0.79-2.13 V | 0.56-1.69 V |
| 2 MHz | 2.35-3.16 V | 1.60-2.92 V | 1.18-2.63 V |
| 1 MHz | 2.83-3.25 V | 2.35-3.16 V | 1.92-3.04 V |
| 500 kHz | 3.04-3.29 V | 2.83-3.25 V | 2.57-3.21 V |
| 200 kHz | 3.27-3.30 V | 3.08-3.29 V | 3.00-3.28 V |
| 100 kHz | 3.29-3.30 V | 3.27-3.30 V | 3.17-3.30 V |
| 50 kHz | 3.29-3.30 V | 3.29-3.30 V | 3.29-3.30 V |

Peak-to-peak counts the spikes on `ua[1]`, so `ua[1]` reaches almost full
scale even when its triangle is still filtered. Above about `200 kHz` the
waveforms are visibly rounded, even when the amplitude is still large.

![Pin amplitude vs clock](figures/pin_amplitude_vs_clock.svg)

## 7. What to report

- Board, chip, `VDPWR`, project clock, probe type.
- A scope picture of `ua[0..3]` in scene 0 and of `ua[0]` in scene 1, at
  `50 kHz`.
- The three static levels on all four outputs.
- The two voltages of the `0x7fff -> 0x8000` test.
- Anything that does not match the tables above.
