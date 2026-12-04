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

The extracted `r2r_top` path simulates, but the sampled static transfer is
non-monotonic at major carry points, especially `0x7fff -> 0x8000`. The DAC
outputs have no buffer: each `ua` pin sees the R-2R ladder output resistance,
about `100 kOhm`, so the pin load sets the speed (see
[Output impedance and pin loading](#output-impedance-and-pin-loading)).

How to read the numbers on this page:

- **measured**: seen on TTGF0p3 silicon;
- **simulated**: from a simulation; the load on the `ua` pin is always stated;
- **estimated**: from a simple model (RC model, assumed supply or load).

| Area | Status | Evidence |
| ---- | ------ | -------- |
| Digital Verilog suite | PASS | Simulated: 49 direct writes, 16 generated-mode cases, active-low raw polarity verified. |
| GDS extraction | PASS for extraction-only | KLayout writes the target netlist with `poly_res=1k`; LVS compare stop is due missing schematic reference. |
| Extracted static DAC | FAIL | Simulated: sampled monotonicity fails; worst transition is `0x7fff -> 0x8000`. |
| Extracted corner/PVT | FAIL | Simulated: all tested corner and PVT groups retain the major-carry failure. |
| Extracted dynamic settling, no pin load | PASS, unloaded only | Simulated with **nothing connected to `ua`**: at 80 ns the error versus the extracted DC target is below `0.01 LSB`. This does **not** describe the real pin. |
| Extracted dynamic settling, 10-30 pF on the pin | slow | Simulated: full-scale step settles to 0.5 LSB in about `12 us` (10 pF) to `37 us` (30 pF). See the table below. |
| Error decomposition | DRIVER_DOMINATED | Simulated: extracted ladder with ideal drivers is monotonic; real `inv_4` drivers with equivalent R-2R loading reproduce the failure. |
| Silicon, TTGF0P3 | digital OK, DAC visible at low clock | Measured: see [Silicon results](#silicon-results-ttgf0p3-december-2026). |

![Static transfer](docs/figures/static_transfer_extracted_vs_ideal.svg)

![Static error](docs/figures/static_error_lsb.svg)

## Output impedance and pin loading

The R-2R ladders drive the `ua` pins directly. There is no buffer or amplifier.
Seen from the pin, each DAC is a voltage source in series with the ladder
output resistance.

| Quantity | Value | Source |
| -------- | ----: | ------ |
| Output resistance, typical (`3.3 V`, `27 C`) | `103.7 kOhm` | Simulated, extracted netlist, 1 uA injected at `0x0000`, `0x8000`, `0xffff` (same within 0.4%). |
| Output resistance, range | `77-133 kOhm` | Simulated, same method, corners `ss/res_ff/3.0 V/125 C` to `ff/res_ss/3.6 V/-40 C`. |
| Full scale | `VDPWR` | From the layout: the `inv_4` drivers and the ladder use `VDPWR` and `VGND`. Voltages below assume `VDPWR = 3.3 V`. |
| Pin load | 10-30 pF | Estimated: pad, board trace and a 10x scope probe. Not measured. |

The extracted dynamic runs in the previous characterization left `ua`
unloaded, so the "80 ns" result only shows that the ladder itself is fast.
With a capacitor `C` on the pin, the output is a first-order RC low-pass with
`tau = Rout x C`. Transient simulation of the extracted netlist
(`sim/scripts/run_pin_load_settling.py`; typical,
`3.3 V`, `27 C`, ideal capacitor on `ua`, no pad resistance) gives:

| Load on `ua` | tau | `0x0000 -> 0xffff`: within 1% of full scale | within 1 LSB | within 0.5 LSB | `0x7fff -> 0x8000`: within 0.5 LSB |
| -----------: | --: | --: | --: | --: | --: |
| none | `3 ns` | `0.01 us` | `0.03 us` | `0.04 us` | `0.03 us` |
| 10 pF | `1.04 us` | `4.8 us` | `11.5 us` | `12.3 us` | `6.3 us` |
| 20 pF | `2.08 us` | `9.6 us` | `23.1 us` | `24.5 us` | `12.1 us` |
| 30 pF | `3.12 us` | `14.4 us` | `34.6 us` | `36.7 us` | `18.0 us` |

All values in this table are simulated. The fitted `tau` matches
`103.7 kOhm x C` within 0.5%, so a simple RC model is good enough for the pin.

The DAC code changes on every clock in generated mode, and the waveform periods
are only 17 to 48 clocks long. At a `50 MHz` clock the pin cannot
follow: the RC filter averages the waveform away. A full-swing waveform needs a
clock in the `50-100 kHz` range.

![Pin amplitude vs clock](docs/figures/pin_amplitude_vs_clock.svg)

Estimated peak-to-peak amplitude on the pin, `ui_in = 0x00`, `uio_in = 0x00`,
RC model with `Rout = 103.7 kOhm`, full scale `3.3 V`, codes from the RTL:

| Clock | 10 pF | 20 pF | 30 pF |
| ----: | ----: | ----: | ----: |
| 50 MHz | 0.20-0.70 V | 0.11-0.38 V | 0.08-0.26 V |
| 10 MHz | 0.79-2.13 V | 0.45-1.38 V | 0.32-1.02 V |
| 1 MHz | 2.83-3.25 V | 2.35-3.16 V | 1.92-3.04 V |
| 100 kHz | 3.29-3.30 V | 3.27-3.30 V | 3.17-3.30 V |
| 50 kHz | 3.29-3.30 V | 3.29-3.30 V | 3.29-3.30 V |

Each range goes from the smallest to the largest of the four outputs. `ua[0]`
always has the largest amplitude; `ua[2]` and `ua[3]` the smallest.

## Silicon results (TTGF0P3, December 2026)

First results on TTGF0P3 silicon, reported on the Tiny Tapeout Discord.
Everything in this section is **measured**, unless a line says otherwise.

Thanks to Sylvain Munaut (tnt) and Matt Venn for the first silicon tests.

What was seen:

- With all inputs low and a fast clock, `uo_out[2:0]` were zero, `uo_out[6:3]`
  were clocks divided by larger and larger factors, and `uo_out[7]` was a very
  short pulse. The 7-segment display showed a "t".
- On the analog outputs: nothing on three outputs and about 200 mV of noise on
  the fourth. Slowing the clock a little still gave about 200 mV.
- With the clock at `50 kHz` the waveforms are visible. On the scope, one
  output shows a stepped triangle with a narrow spike, almost to full scale,
  near every minimum.

Why:

- The digital outputs are exactly what the RTL produces:
  `uo_out = {tempo_tick, seq_step, ui_in[2:0]}`. The "t" is segments d, e, f
  and g (`uo_out[3..6]`), which switch too fast to see them blink. The tempo
  tick is high for 1 clock every 65536 clocks. See [docs/info.md](docs/info.md).
- The DAC outputs are not buffered (about `100 kOhm`, see above). At a fast
  clock the pin capacitance averages the waveform: estimated `0.1-0.4 V` peak
  to peak at `50 MHz` with 20 pF, largest on `ua[0]`. This is consistent with
  the "about 200 mV on one output" observation, but the clock frequency and
  the probe setup of that test are not known exactly.
- At `50 kHz` each code lasts `20 us`, many times `tau`, so the pin settles on
  every clock. The scope shows each DAC code as a flat step. A stepped triangle
  with a spike at the minimum matches `ua[1]` in scene 0, whose period is
  about 35.6 clocks (`1.41 kHz` at `50 kHz`, from the RTL).
- The spike near the triangle minimum is an RTL bug, not an analog problem. See
  [Known issues](#known-issues).

What works (measured):

- The design is selected, clocked and reset correctly; `uo_out` matches the RTL.
- At `50 kHz` the DAC output shows the expected stepped triangle, so the
  analog path (drivers, R-2R ladder, pad) works on silicon. This was seen on
  at least one output; the amplitude has not been measured yet.

Not measured yet: the waveform amplitude, static DAC levels, the
`0x7fff -> 0x8000` step, the four outputs one by one, and the output
resistance. The
[bench test guide](docs/bench_test.md) describes how to measure them.

## Known issues

| Issue | Where | Effect | Status |
| ----- | ----- | ------ | ------ |
| DAC outputs have no buffer | Layout: ladder output goes straight to `ua[0..3]` | About `100 kOhm` output resistance. Waveforms are averaged away at high clock rates; use about `50 kHz`. A DC meter or a 10 MOhm probe reads about 1% low; a 1 MOhm (1x) probe reads about 9% low. | Measured symptom, simulated cause. |
| Adder overflow on `ua[1]` | `src/project.v` line 139: `wave_1 = tri_1 + (saw_1 >>> 3)` | 16-bit sum without saturation. At the triangle minimum the sum is about `-32768 - 4096`, wraps to about `+28672`, and the code jumps to `0xf000-0xffff`. 1 sample per period (about 35.6 clocks), 2 samples in about 5% of periods. Scenes 0 and 2 only (`ui_in[4] = 0`). | Seen on silicon, reproduced in RTL simulation. |
| Adder overflow on `ua[0]` | `src/project.v` line 138: `wave_0 = saw_0 + (tri_3 >>> 2)` | Same kind of wrap, close to the reset of the sawtooth; about 6% of the samples hold a wrapped value. In about 82% of the periods it only moves the reset edge by a few clocks. In about 18% the output jumps bottom, top, bottom within up to about 11 clocks around the reset. Scenes 0 and 2 only. | RTL simulation. |
| Non-monotonic DAC at mid scale | Driver resistance of the `inv_4` cells | `0x7fff -> 0x8000` goes **down** by about 140 LSB (typical). See [Key Result](#key-result) and [docs/polywave_characterization.md](docs/polywave_characterization.md). | Simulated, not measured yet. |
| LFSR runs during FREEZE | `src/project.v` line 186 (LFSR update is not gated); freeze gate at line 188 | `ui_in[6] = 1` stops the phase accumulators, but the LFSR keeps running and the DAC registers keep updating. `ua[2]` keeps moving in all scenes: in scenes 0 and 1 by a small amount (the LFSR only reaches the low 12 bits there), in scenes 2 and 3 as full-scale noise, together with `ua[3]`. See [the freeze figure](docs/figures/digital_freeze_behavior.svg). | RTL simulation. |
| Slow first tick after setting `ui_in[3]` | `src/project.v` lines 119-120 | The tempo counter is compared with `==`. If `ui_in[3]` goes high while the counter is above 8191, the counter runs to its 20-bit wrap first: the next tick can take up to about 1 million clocks (about 21 s at `50 kHz`). | RTL simulation: `ui_in[3]` set at clock 30000, next tick 1026765 clocks later, then every 8192. |
| `ua[1]` is flat in scenes 1 and 3 when `uio_in = 0` | `src/project.v` line 135 | The PWM threshold is `uio_in x 128`; with `uio_in = 0` the duty cycle is zero and `ua[1]` stays at code `0x0001` (about 0 V). Not a bug, but easy to mistake for a dead output. | RTL simulation. |

## Key Result

Typical `3.3 V`, `27 C` extracted static sweep (simulated, DC, nothing
connected to `ua`):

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
sim/scripts/run_pin_load_settling.py
sim/scripts/plot_bench_figures.py
```

`plot_bench_figures.py` runs a per-clock RTL trace (needs `iverilog`) and draws
the waveform figures in `docs/figures/` from it: the `digital_*` code plots,
the estimated 50 kHz scope view and the pin amplitude versus clock.

Generated CSV, netlists, logs, and intermediate figures are written under
`sim/_generated/`, which is intentionally ignored by git.
`run_pin_load_settling.py` produces the output-resistance and pin-load
settling numbers in [Output impedance and pin loading](#output-impedance-and-pin-loading)
from the same extracted netlist; it writes `rout_summary.csv` and
`settling_summary.csv` to `sim/_generated/pin_load/`.

## Documentation

- [Bench test guide](docs/bench_test.md)
- [Tiny Tapeout user guide](docs/info.md)
- [Architecture](docs/polywave_architecture.md)
- [Simulation and reproducibility](docs/polywave_simulation.md)
- [Extracted DAC characterization](docs/polywave_characterization.md)
