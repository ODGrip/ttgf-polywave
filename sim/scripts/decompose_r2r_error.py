#!/usr/bin/env python3
import argparse
import csv
import math
import statistics
import subprocess
import sys
from pathlib import Path

import run_extracted_r2r_from_gds as base


BASELINE_CODES = [0x0000, 0x0001, 0x00FF, 0x0100, 0x7FFF, 0x8000, 0x8001, 0xFFFF]
CRITICAL_CODES = [
    0x00FE,
    0x00FF,
    0x0100,
    0x0101,
    0x7FFE,
    0x7FFF,
    0x8000,
    0x8001,
    0xBFFF,
    0xC000,
    0xC001,
]
CORNER_CODES = [0x7FFF, 0x8000, 0x8001, 0xFFFF]
TARGET_CORNERS = ["typical", "fs", "ss"]
FULL_CORNERS = ["typical", "ff", "ss", "fs", "sf"]
SAMPLE_NS = [1.0, 5.0, 20.0, 80.0]
INV4 = "gf180mcu_fd_sc_mcu7t5v0__inv_4$1"


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("")
        return
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def hcode(code):
    return f"0x{code:04x}"


def ffmt(value):
    if isinstance(value, str):
        return value
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "NA"
    return f"{value:.6g}"


def run(cmd, cwd, log=None, timeout=600):
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
        timeout=timeout,
    )
    if log is not None:
        log.write_text(proc.stdout)
    if proc.returncode != 0:
        raise SystemExit(f"Command failed ({proc.returncode}): {' '.join(map(str, cmd))}\n{proc.stdout[-3000:]}")
    return proc.stdout


def code_list(mode):
    if mode == "smoke":
        return sorted(set(BASELINE_CODES + CRITICAL_CODES))
    uniform = [round(i * 65535 / 256) for i in range(257)]
    return sorted(set(uniform + BASELINE_CODES + CRITICAL_CODES))


def parse_print_values(text):
    values = {}
    for line in text.splitlines():
        stripped = line.strip()
        if "=" not in stripped:
            continue
        name, value = stripped.split("=", 1)
        name = name.strip().lower()
        try:
            values[name] = float(value.strip().split()[0])
        except ValueError:
            pass
    return values


def r2r_instance_line(r2r_pins):
    nodes = []
    for pin in r2r_pins:
        if pin in {"VGND", "gf180mcu_gnd"}:
            nodes.append("0")
        elif pin == "OUT":
            nodes.append("out")
        elif pin.startswith("S["):
            bit = int(pin[2:].strip("[]"))
            nodes.append(f"s{bit}")
        else:
            raise ValueError(f"Unhandled r2r pin {pin}")
    return "Xlad " + " ".join(nodes) + " r2r"


def ideal_r2r_lines(runit, node_prefix="z"):
    lines = [f"* Ideal 16-bit voltage-mode R-2R, Runit={runit:.9g} ohm"]
    def ladder_node(bit):
        return "out" if bit == 15 else f"n{bit}"
    lines.append(f"Rterm n0 0 {2.0 * runit:.9g}")
    for bit in range(16):
        lines.append(f"Rbit{bit} {node_prefix}{bit} {ladder_node(bit)} {2.0 * runit:.9g}")
    for bit in range(15):
        lines.append(f"Rser{bit} {ladder_node(bit)} {ladder_node(bit + 1)} {runit:.9g}")
    return lines


def ideal_r2r_node_solution(code, vdd, runit):
    n = 16
    g = [[0.0] * n for _ in range(n)]
    cur = [0.0] * n
    def add_to_ground(i, r, source_v=0.0):
        conductance = 1.0 / r
        g[i][i] += conductance
        cur[i] += conductance * source_v
    def add_between(i, j, r):
        conductance = 1.0 / r
        g[i][i] += conductance
        g[j][j] += conductance
        g[i][j] -= conductance
        g[j][i] -= conductance
    add_to_ground(0, 2.0 * runit)
    for bit in range(16):
        add_to_ground(bit, 2.0 * runit, vdd if ((code >> bit) & 1) else 0.0)
    for bit in range(15):
        add_between(bit, bit + 1, runit)
    return solve_linear(g, cur)


def solve_linear(matrix, rhs):
    a = [row[:] + [rhs[i]] for i, row in enumerate(matrix)]
    n = len(a)
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-30:
            raise ValueError("Singular ideal R-2R matrix")
        a[col], a[pivot] = a[pivot], a[col]
        scale = a[col][col]
        for j in range(col, n + 1):
            a[col][j] /= scale
        for r in range(n):
            if r == col:
                continue
            factor = a[r][col]
            if factor == 0:
                continue
            for j in range(col, n + 1):
                a[r][j] -= factor * a[col][j]
    return [a[i][n] for i in range(n)]


def ideal_r2r_total_abs_current(code, vdd, runit):
    nodes = ideal_r2r_node_solution(code, vdd, runit)
    total = 0.0
    for bit, vnode in enumerate(nodes):
        src = vdd if ((code >> bit) & 1) else 0.0
        total += abs((src - vnode) / (2.0 * runit))
    return total


def source_lines_for_case(case, code, vdd):
    lines = []
    if case == "baseline":
        for idx, bit in enumerate(base.FORMAL_TO_BIT):
            lines.append(f"Vraw{idx} raw{idx} 0 {base.raw_voltage(code, bit, vdd):.9g}")
    elif case == "ladder":
        for bit in range(16):
            value = vdd if ((code >> bit) & 1) else 0.0
            lines.append(f"Vs{bit} s{bit} 0 {value:.9g}")
    elif case.startswith("driver"):
        for bit in range(16):
            lines.append(f"Vraw{bit} raw{bit} 0 {base.raw_voltage(code, bit, vdd):.9g}")
    else:
        raise ValueError(case)
    return lines


def circuit_lines(case, r2r_pins, runit=None):
    if case == "baseline":
        return [base.xlad_line()]
    if case == "ladder":
        return [r2r_instance_line(r2r_pins)]
    if case.startswith("driver"):
        lines = []
        for bit in range(16):
            lines.append(f"Xinv{bit} 0 vdd raw{bit} z{bit} 0 0 vdd 0 {INV4}")
        lines += ideal_r2r_lines(runit, "z")
        return lines
    raise ValueError(case)


def op_deck(path, wave, case, normalized, ngspice_dir, r2r_pins, corner, res_lib, code, vdd, temp, runit=None, currents=False):
    lines = [f"* PolyWave error decomposition OP case={case} code={hcode(code)}"]
    lines += base.ngspice_header(ngspice_dir, normalized, corner, res_lib, vdd, temp)
    lines += source_lines_for_case(case, code, vdd)
    lines += circuit_lines(case, r2r_pins, runit)
    vectors = ["v(out)"]
    if currents:
        vectors += [f"i(Vs{bit})" for bit in range(16)]
    lines += [
        ".control",
        "op",
        "set filetype=ascii",
        "set wr_singlescale",
        "set wr_vecnames",
        f"wrdata {wave} {' '.join(vectors)}",
        "quit",
        ".endc",
        ".end",
        "",
    ]
    path.write_text("\n".join(lines))


def read_op_wave(path):
    header = None
    with path.open() as f:
        for line in f:
            parts = line.split()
            if not parts:
                continue
            try:
                nums = [float(p) for p in parts]
            except ValueError:
                header = [p.lower() for p in parts]
                continue
            if header and len(header) == len(nums):
                return dict(zip(header, nums))
            if len(nums) >= 3 and abs(nums[0] - nums[1]) <= max(1e-30, abs(nums[0]) * 1e-9):
                return {"v(out)": nums[2]}
            return {"v(out)": nums[-1]}
    raise RuntimeError(f"No OP wave data in {path}")


def run_op_case(root, gen_dir, normalized, ngspice_dir, r2r_pins, case, corner, res_lib, code, vdd, temp, runit=None, currents=False):
    stem = f"{case}_{corner}_{code:04x}"
    if runit is not None:
        stem += f"_r{int(round(runit))}"
    deck = gen_dir / "decks" / f"{stem}.spice"
    wave = (gen_dir / "waves" / f"{stem}.csv").resolve()
    log = gen_dir / "logs" / f"{stem}.log"
    deck.parent.mkdir(parents=True, exist_ok=True)
    wave.parent.mkdir(parents=True, exist_ok=True)
    log.parent.mkdir(parents=True, exist_ok=True)
    op_deck(deck, wave, case, normalized, ngspice_dir, r2r_pins, corner, res_lib, code, vdd, temp, runit, currents)
    run(["ngspice", "-b", str(deck)], root, log=log, timeout=300)
    return read_op_wave(wave)


def samples_for_case(root, gen_dir, normalized, ngspice_dir, r2r_pins, case, codes, corners, vdd, temp, runit=None, currents=False):
    rows = []
    for corner in corners:
        res_lib = base.RES_LIB_FOR_CORNER[corner]
        for code in codes:
            values = run_op_case(root, gen_dir, normalized, ngspice_dir, r2r_pins, case, corner, res_lib, code, vdd, temp, runit, currents)
            vout = values["v(out)"]
            row = {
                "case": case,
                "corner": corner,
                "res_lib": res_lib,
                "vdd_v": vdd,
                "temp_c": temp,
                "code_dec": code,
                "code": hcode(code),
                "vout_v": vout,
                "ideal_v": base.ideal_v(code, vdd),
                "error_v": vout - base.ideal_v(code, vdd),
                "error_lsb": (vout - base.ideal_v(code, vdd)) / base.lsb_v(vdd),
            }
            if currents:
                total_abs = 0.0
                for bit in range(16):
                    val = values.get(f"i(vs{bit})", math.nan)
                    row[f"source_current_s{bit}_a"] = val
                    if math.isfinite(val):
                        total_abs += abs(val)
                row["source_total_abs_current_a"] = total_abs
            rows.append(row)
    return rows


def metrics_for_rows(rows, label, vdd):
    samples = [
        {
            "code_dec": int(row["code_dec"]),
            "code": row["code"],
            "vout_v": float(row["vout_v"]),
            "error_lsb": float(row["error_lsb"]),
        }
        for row in rows
    ]
    return base.metrics_for_samples(samples, vdd, label)


def rows_by_corner(rows, corner):
    return [row for row in rows if row["corner"] == corner]


def calibrate_runit_from_ladder(ladder_rows, nominal_runit, vdd):
    ratios = []
    for code in [0x7FFF, 0x8000, 0x8001, 0xFFFF]:
        row = next((r for r in ladder_rows if r["corner"] == "typical" and int(r["code_dec"]) == code), None)
        if not row:
            continue
        extracted_current = abs(float(row.get("source_total_abs_current_a", 0.0)))
        if extracted_current <= 0:
            continue
        ideal_current = ideal_r2r_total_abs_current(code, vdd, nominal_runit)
        ratios.append(ideal_current / extracted_current)
    if not ratios:
        return nominal_runit, "no usable ladder-current calibration; nominal used"
    calibrated = nominal_runit * statistics.median(ratios)
    return calibrated, f"median total-current match over 0x7fff/0x8000/0x8001/0xffff; scale={statistics.median(ratios):.6g}"


def bit_weight_rows(ladder_rows, vdd):
    zero = next(row for row in ladder_rows if row["corner"] == "typical" and int(row["code_dec"]) == 0)
    zero_v = float(zero["vout_v"])
    rows = []
    for bit in range(16):
        code = 1 << bit
        row = next((r for r in ladder_rows if r["corner"] == "typical" and int(r["code_dec"]) == code), None)
        if row is None:
            values = None
            continue
        weight_v = float(row["vout_v"]) - zero_v
        ideal_weight_lsb = float(code)
        rows.append(
            {
                "bit": bit,
                "code": hcode(code),
                "weight_v": weight_v,
                "weight_lsb": weight_v / base.lsb_v(vdd),
                "ideal_weight_lsb": ideal_weight_lsb,
                "ratio_to_ideal": (weight_v / base.lsb_v(vdd)) / ideal_weight_lsb,
            }
        )
    rows.sort(key=lambda row: row["bit"])
    return rows


def write_svg_line_plot(path, title, rows_by_label, x_key="code_dec", y_key="error_lsb", ylabel="Error (LSB)"):
    width, height = 920, 520
    margin = dict(left=88, right=28, top=58, bottom=70)
    colors = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#17becf"]
    points = []
    for _, rows in rows_by_label:
        for row in rows:
            points.append((float(row[x_key]), float(row[y_key])))
    if not points:
        return
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    ymin, ymax = min(ymin, 0.0), max(ymax, 0.0)
    if xmin == xmax:
        xmax += 1
    if ymin == ymax:
        ymax += 1
    ypad = (ymax - ymin) * 0.08
    ymin -= ypad
    ymax += ypad
    pw = width - margin["left"] - margin["right"]
    ph = height - margin["top"] - margin["bottom"]
    def sx(x):
        return margin["left"] + (x - xmin) * pw / (xmax - xmin)
    def sy(y):
        return margin["top"] + (ymax - y) * ph / (ymax - ymin)
    body = [
        f'<rect width="100%" height="100%" fill="#fff"/>',
        f'<text x="{width/2}" y="32" text-anchor="middle" font-family="sans-serif" font-size="21" font-weight="700">{title}</text>',
        f'<line x1="{margin["left"]}" y1="{margin["top"]+ph}" x2="{margin["left"]+pw}" y2="{margin["top"]+ph}" stroke="#30363d"/>',
        f'<line x1="{margin["left"]}" y1="{margin["top"]}" x2="{margin["left"]}" y2="{margin["top"]+ph}" stroke="#30363d"/>',
    ]
    if ymin < 0 < ymax:
        body.append(f'<line x1="{margin["left"]}" y1="{sy(0):.1f}" x2="{margin["left"]+pw}" y2="{sy(0):.1f}" stroke="#999" stroke-dasharray="4 4"/>')
    for i in range(6):
        x = margin["left"] + i * pw / 5
        val = xmin + i * (xmax - xmin) / 5
        body.append(f'<text x="{x:.1f}" y="{margin["top"]+ph+24}" text-anchor="middle" font-family="sans-serif" font-size="11">{val:.0f}</text>')
        y = margin["top"] + i * ph / 5
        yval = ymax - i * (ymax - ymin) / 5
        body.append(f'<text x="{margin["left"]-10}" y="{y+4:.1f}" text-anchor="end" font-family="sans-serif" font-size="11">{yval:.1f}</text>')
        body.append(f'<line x1="{margin["left"]}" y1="{y:.1f}" x2="{margin["left"]+pw}" y2="{y:.1f}" stroke="#eaeef2"/>')
    body.append(f'<text x="{width/2}" y="{height-22}" text-anchor="middle" font-family="sans-serif" font-size="13">DAC code</text>')
    body.append(f'<text x="18" y="{height/2}" transform="rotate(-90 18 {height/2})" text-anchor="middle" font-family="sans-serif" font-size="13">{ylabel}</text>')
    for idx, (label, rows) in enumerate(rows_by_label):
        pts = sorted((float(r[x_key]), float(r[y_key])) for r in rows)
        if len(pts) < 2:
            continue
        poly = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in pts)
        color = colors[idx % len(colors)]
        body.append(f'<polyline points="{poly}" fill="none" stroke="{color}" stroke-width="2"/>')
        body.append(f'<text x="{margin["left"]+12}" y="{margin["top"]+20+18*idx}" font-family="sans-serif" font-size="12" fill="{color}">{label}</text>')
    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">\n' + "\n".join(body) + "\n</svg>\n")


def write_svg_bar_plot(path, title, rows, x_key, y_key, ylabel):
    width, height = 920, 520
    margin = dict(left=92, right=30, top=58, bottom=92)
    vals = [(str(r[x_key]), float(r[y_key])) for r in rows]
    if not vals:
        return
    ymin, ymax = min(0.0, min(v for _, v in vals)), max(0.0, max(v for _, v in vals))
    if ymin == ymax:
        ymax += 1
    ypad = (ymax - ymin) * 0.08
    ymin -= ypad
    ymax += ypad
    pw = width - margin["left"] - margin["right"]
    ph = height - margin["top"] - margin["bottom"]
    def sy(y):
        return margin["top"] + (ymax - y) * ph / (ymax - ymin)
    zero = sy(0.0)
    bw = max(3, pw / len(vals) * 0.72)
    body = [
        '<rect width="100%" height="100%" fill="#fff"/>',
        f'<text x="{width/2}" y="32" text-anchor="middle" font-family="sans-serif" font-size="21" font-weight="700">{title}</text>',
        f'<line x1="{margin["left"]}" y1="{zero:.1f}" x2="{margin["left"]+pw}" y2="{zero:.1f}" stroke="#30363d"/>',
        f'<line x1="{margin["left"]}" y1="{margin["top"]}" x2="{margin["left"]}" y2="{margin["top"]+ph}" stroke="#30363d"/>',
    ]
    for i, (label, value) in enumerate(vals):
        cx = margin["left"] + (i + 0.5) * pw / len(vals)
        y = sy(value)
        top = min(y, zero)
        h = abs(y - zero)
        body.append(f'<rect x="{cx-bw/2:.1f}" y="{top:.1f}" width="{bw:.1f}" height="{h:.1f}" fill="#1f77b4"/>')
        body.append(f'<text x="{cx:.1f}" y="{height-58}" transform="rotate(-45 {cx:.1f} {height-58})" text-anchor="end" font-family="sans-serif" font-size="10">{label}</text>')
    body.append(f'<text x="18" y="{height/2}" transform="rotate(-90 18 {height/2})" text-anchor="middle" font-family="sans-serif" font-size="13">{ylabel}</text>')
    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">\n' + "\n".join(body) + "\n</svg>\n")


def write_plots(plot_dir, datasets, bit_weights, corner_summary, dynamic_rows):
    plot_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in datasets.items():
        typical = rows_by_corner(rows, "typical")
        write_svg_line_plot(plot_dir / f"{name}_transfer.svg", name.replace("_", " "), [("typical", typical)], y_key="vout_v", ylabel="Vout (V)")
        write_svg_line_plot(plot_dir / f"{name}_error.svg", name.replace("_", " "), [("typical", typical)], y_key="error_lsb", ylabel="Error (LSB)")
    ladder_typ = rows_by_corner(datasets["ladder_extracted_ideal_drivers"], "typical")
    steps = []
    ordered = sorted(ladder_typ, key=lambda r: int(r["code_dec"]))
    for a, b in zip(ordered, ordered[1:]):
        steps.append({"code_dec": int(b["code_dec"]), "step_lsb": (float(b["vout_v"]) - float(a["vout_v"])) / base.lsb_v(float(b["vdd_v"]))})
    write_svg_line_plot(plot_dir / "ladder_extracted_ideal_drivers_steps.svg", "Extracted ladder sampled steps", [("step", steps)], y_key="step_lsb", ylabel="Step (LSB)")
    write_svg_bar_plot(plot_dir / "ladder_extracted_bit_weights.svg", "Extracted ladder bit weights", bit_weights, "bit", "weight_lsb", "Weight (LSB)")
    ratio_rows = [{"bit": r["bit"], "ratio_to_ideal": r["ratio_to_ideal"]} for r in bit_weights]
    write_svg_bar_plot(plot_dir / "ladder_extracted_bit_weight_ratio.svg", "Bit weight / ideal", ratio_rows, "bit", "ratio_to_ideal", "Ratio")
    write_svg_bar_plot(plot_dir / "decomposition_corner_summary.svg", "Corner error @ 0x8000", corner_summary, "case_corner", "error_8000_lsb", "Error (LSB)")
    dyn80 = [r for r in dynamic_rows if float(r["sample_ns"]) == 80.0]
    write_svg_bar_plot(plot_dir / "decomposition_dynamic_major_carry.svg", "0x7fff -> 0x8000 error @ 80 ns", dyn80, "case", "total_error_lsb", "Error (LSB)")


def convert_svgs_to_png(plot_dir):
    converter = subprocess.run(["bash", "-lc", "command -v rsvg-convert"], stdout=subprocess.PIPE, text=True, check=False)
    if converter.returncode != 0:
        return []
    made = []
    for svg in sorted(plot_dir.glob("*.svg")):
        png = svg.with_suffix(".png")
        subprocess.run(["rsvg-convert", str(svg), "-o", str(png)], check=True)
        made.append(png)
    return made


def dynamic_deck(path, wave, case, normalized, ngspice_dir, r2r_pins, corner, res_lib, from_code, to_code, vdd, temp, runit=None):
    def value_for(bit, code, source_case):
        if source_case == "ladder":
            return vdd if ((code >> bit) & 1) else 0.0
        return base.raw_voltage(code, bit, vdd)
    transition_ns = 10.0
    end_ns = 100.0
    lines = [f"* Decomposition dynamic case={case} {hcode(from_code)}->{hcode(to_code)}"]
    lines += base.ngspice_header(ngspice_dir, normalized, corner, res_lib, vdd, temp)
    if case == "ladder":
        for bit in range(16):
            v0 = value_for(bit, from_code, case)
            v1 = value_for(bit, to_code, case)
            lines.append(f"Vs{bit} s{bit} 0 PWL(0n {v0:.9g} {transition_ns - 0.025:.6f}n {v0:.9g} {transition_ns + 0.025:.6f}n {v1:.9g})")
    else:
        source_case = "baseline" if case == "baseline" else "driver"
        bits = base.FORMAL_TO_BIT if case == "baseline" else list(range(16))
        for idx, bit in enumerate(bits):
            v0 = value_for(bit, from_code, source_case)
            v1 = value_for(bit, to_code, source_case)
            lines.append(f"Vraw{idx} raw{idx} 0 PWL(0n {v0:.9g} {transition_ns - 0.025:.6f}n {v0:.9g} {transition_ns + 0.025:.6f}n {v1:.9g})")
    lines += circuit_lines(case, r2r_pins, runit)
    lines += [
        ".control",
        "set filetype=ascii",
        "set wr_singlescale",
        "set wr_vecnames",
        f"tran 0.020000n {end_ns:.6f}n",
        f"wrdata {wave} time v(out)",
        "quit",
        ".endc",
        ".end",
        "",
    ]
    path.write_text("\n".join(lines))
    return transition_ns


def run_dynamic_case(root, gen_dir, normalized, ngspice_dir, r2r_pins, case, runit, target_v, vdd, temp):
    corner = "typical"
    res_lib = "res_typical"
    deck = gen_dir / "dynamic" / f"{case}_7fff_8000.spice"
    wave = (gen_dir / "dynamic" / f"{case}_7fff_8000.csv").resolve()
    log = gen_dir / "dynamic" / f"{case}_7fff_8000.log"
    deck.parent.mkdir(parents=True, exist_ok=True)
    t0 = dynamic_deck(deck, wave, case, normalized, ngspice_dir, r2r_pins, corner, res_lib, 0x7FFF, 0x8000, vdd, temp, runit)
    run(["ngspice", "-b", str(deck)], root, log=log, timeout=600)
    waves = base.read_wrdata(wave)
    rows = []
    for sample in SAMPLE_NS:
        vout = base.interp(waves, (t0 + sample) * 1e-9)
        rows.append(
            {
                "case": case,
                "transition": "0x7fff->0x8000",
                "sample_ns": sample,
                "vout_v": vout,
                "target_dc_v": target_v,
                "settling_error_lsb": (vout - target_v) / base.lsb_v(vdd),
                "total_error_lsb": (vout - base.ideal_v(0x8000, vdd)) / base.lsb_v(vdd),
            }
        )
    return rows


def write_extraction_status(work_dir, extracted, normalized, mapping):
    rows_by_raw = {row["raw_node"]: row for row in mapping["inverter_mapping"]}
    inv_rows = "\n".join(
        f"| {i} | `{raw}` | `{rows_by_raw[raw]['ladder_node']}` | S[{rows_by_raw[raw]['bit']}] |"
        for i, raw in enumerate(mapping["raw_formals"])
    )
    work_dir.joinpath("EXTRACTION_STATUS.md").write_text(
        "\n".join(
            [
                "# Extraction Status",
                "",
                f"- Extracted netlist: `{extracted}`",
                f"- Normalized netlist: `{normalized}`",
                "- Extraction source: reused existing `sim/_generated/extraction/klayout_lvs_1k/` netlists.",
                "- `poly_res`: `1k` from the existing extraction log and previous KLayout command.",
                "- Normalization: MOS primitives converted to GF180 ngspice subckt instances; high-R poly resistor records converted to `ppolyf_u_1k_6p0` instances.",
                "",
                "## Subckts",
                "",
                f"- `r2r_top` pins: `{' '.join(mapping['r2r_top_pins'])}`",
                f"- `r2r` pins: `{' '.join(mapping['r2r_pins'])}`",
                "- `r2r_top` contains one `r2r` instance and 16 physical `gf180mcu_fd_sc_mcu7t5v0__inv_4$1` inverter instances.",
                "",
                "## Raw/Input Mapping",
                "",
                "| Formal index | Raw formal | Post-inverter ladder node | Logical ladder bit |",
                "| ------------ | ---------- | ------------------------- | ------------------ |",
                inv_rows,
                "",
                f"Formal raw input to bit mapping: `{mapping['formal_to_bit']}`",
                "",
            ]
        )
    )


def write_bit_weight_report(work_dir, bit_rows, metrics_text):
    ordered = sorted(bit_rows, key=lambda r: abs(float(r["weight_lsb"])))
    by_strength = ", ".join(f"B{r['bit']}={float(r['weight_lsb']):.3f}LSB" for r in ordered)
    identity = all(abs(float(r["ratio_to_ideal"]) - 1.0) < 0.02 for r in bit_rows)
    msb = next(r for r in bit_rows if int(r["bit"]) == 15)
    lower_sum = sum(float(r["weight_lsb"]) for r in bit_rows if int(r["bit"]) < 15)
    text = [
        "# Extracted Ladder Bit-Weight Report",
        "",
        f"- B0/S0 behaves as LSB: {'YES' if abs(float(bit_rows[0]['weight_lsb']) - 1.0) < 0.1 else 'NO'}",
        f"- B15/S15 behaves as MSB: {'YES' if abs(float(msb['weight_lsb']) - 32768.0) < 500 else 'NO'}",
        f"- Weights approximately binary under formal labels: {'YES' if identity else 'NO'}",
        f"- MSB weight: `{float(msb['weight_lsb']):.6f} LSB`",
        f"- Sum of lower weights: `{lower_sum:.6f} LSB`",
        f"- MSB minus lower-sum: `{float(msb['weight_lsb']) - lower_sum:.6f} LSB`",
        "",
        "Weights ordered by measured strength:",
        "",
        by_strength,
        "",
        metrics_text,
        "",
    ]
    work_dir.joinpath("BIT_WEIGHT_REPORT.md").write_text("\n".join(text))


def main():
    parser = argparse.ArgumentParser(description="Decompose PolyWave extracted DAC error into ladder vs driver causes.")
    parser.add_argument("--mode", choices=["smoke", "full"], default="full")
    parser.add_argument("--out-dir", default="sim/_generated/error_decomposition")
    parser.add_argument("--work-dir", default="_codex_polywave_error_decomposition")
    parser.add_argument("--normalized", default="sim/_generated/extraction/klayout_lvs_1k/tt_um_odgrip_polywave_extracted.ngspice_pdkres.cir")
    parser.add_argument("--extracted", default="sim/_generated/extraction/klayout_lvs_1k/tt_um_odgrip_polywave_extracted.cir")
    parser.add_argument("--vdd", type=float, default=3.3)
    parser.add_argument("--temp", type=float, default=27.0)
    parser.add_argument("--nominal-runit", type=float, default=50000.0)
    args = parser.parse_args()

    root = base.repo_root()
    out_dir = root / args.out_dir
    work_dir = root / args.work_dir
    data_dir = work_dir / "data"
    plot_dir = work_dir / "plots"
    out_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    plot_dir.mkdir(parents=True, exist_ok=True)

    extracted = root / args.extracted
    normalized = root / args.normalized
    if not extracted.exists() or not normalized.exists():
        raise SystemExit("Required extracted/normalized netlist is missing; regenerate extraction before decomposition.")
    paths = base.pdk_paths()
    ngspice_dir = paths["ngspice"]
    mapping = base.discover_mapping(normalized)
    write_extraction_status(work_dir, extracted, normalized, mapping)
    r2r_pins = mapping["r2r_pins"]

    codes = code_list(args.mode)
    baseline_codes = BASELINE_CODES if args.mode == "smoke" else codes
    print(f"Running baseline, codes={len(baseline_codes)}")
    baseline_rows = samples_for_case(root, out_dir, normalized.resolve(), ngspice_dir, r2r_pins, "baseline", baseline_codes, ["typical"], args.vdd, args.temp)
    write_csv(data_dir / "baseline_full_extracted.csv", baseline_rows)

    print(f"Running Test A ladder-only, codes={len(codes)}")
    ladder_rows = samples_for_case(root, out_dir, normalized.resolve(), ngspice_dir, r2r_pins, "ladder", codes, ["typical"], args.vdd, args.temp, currents=True)
    write_csv(data_dir / "ladder_extracted_ideal_drivers.csv", ladder_rows)

    bit_codes = sorted(set(codes + [1 << bit for bit in range(16)]))
    missing_bit_codes = sorted(set([1 << bit for bit in range(16)]) - set(codes))
    if missing_bit_codes:
        extra = samples_for_case(root, out_dir, normalized.resolve(), ngspice_dir, r2r_pins, "ladder", missing_bit_codes, ["typical"], args.vdd, args.temp, currents=True)
        ladder_rows.extend(extra)
        write_csv(data_dir / "ladder_extracted_ideal_drivers.csv", sorted(ladder_rows, key=lambda r: (r["corner"], int(r["code_dec"]))))
    bit_rows = bit_weight_rows(ladder_rows, args.vdd)
    write_csv(data_dir / "ladder_extracted_bit_weights.csv", bit_rows)

    calibrated_runit, calibration_note = calibrate_runit_from_ladder(ladder_rows, args.nominal_runit, args.vdd)
    (work_dir / "RUNIT_CALIBRATION.txt").write_text(
        f"nominal_runit_ohm={args.nominal_runit:.9g}\ncalibrated_runit_ohm={calibrated_runit:.9g}\nmethod={calibration_note}\n"
    )
    print(f"B1 Runit={args.nominal_runit:.6g} ohm; B2 Runit={calibrated_runit:.6g} ohm")

    print(f"Running Test B1 real inv + nominal ideal R-2R, codes={len(codes)}")
    b1_rows = samples_for_case(root, out_dir, normalized.resolve(), ngspice_dir, r2r_pins, "driver_nominal", codes, ["typical"], args.vdd, args.temp, runit=args.nominal_runit)
    write_csv(data_dir / "inv4_real_ideal_r2r.csv", b1_rows)

    print(f"Running Test B2 real inv + calibrated ideal R-2R, codes={len(codes)}")
    b2_rows = samples_for_case(root, out_dir, normalized.resolve(), ngspice_dir, r2r_pins, "driver_equiv", codes, ["typical"], args.vdd, args.temp, runit=calibrated_runit)
    write_csv(data_dir / "inv4_real_equiv_r2r.csv", b2_rows)

    metrics = []
    datasets = {
        "baseline_full_extracted": baseline_rows,
        "ladder_extracted_ideal_drivers": ladder_rows,
        "inv4_real_ideal_r2r": b1_rows,
        "inv4_real_equiv_r2r": b2_rows,
    }
    for name, rows in datasets.items():
        typical = rows_by_corner(rows, "typical")
        metrics.append(metrics_for_rows(typical, name, args.vdd))
    write_csv(data_dir / "decomposition_metrics.csv", metrics)

    bit_metrics = next(m for m in metrics if m["label"] == "ladder_extracted_ideal_drivers")
    write_bit_weight_report(work_dir, bit_rows, f"Major carry metrics: `{bit_metrics['major_carry_steps']}`")

    print("Running targeted corner checks")
    corner_rows = []
    for case, runit in [("baseline", None), ("ladder", None), ("driver_equiv", calibrated_runit)]:
        rows = samples_for_case(root, out_dir, normalized.resolve(), ngspice_dir, r2r_pins, case, CORNER_CODES, TARGET_CORNERS, args.vdd, args.temp, runit=runit, currents=(case == "ladder"))
        for corner in TARGET_CORNERS:
            group = rows_by_corner(rows, corner)
            metric = metrics_for_rows(group, f"{case}_{corner}", args.vdd)
            row8000 = next(r for r in group if int(r["code_dec"]) == 0x8000)
            corner_rows.append(
                {
                    "case": case,
                    "corner": corner,
                    "case_corner": f"{case}_{corner}",
                    "monotonic": metric["sampled_monotonic"],
                    "error_8000_lsb": row8000["error_lsb"],
                    "major_carry_step_v": next(r for r in group if int(r["code_dec"]) == 0x8000)["vout_v"] - next(r for r in group if int(r["code_dec"]) == 0x7FFF)["vout_v"],
                    "worst_code": metric["worst_code"],
                    "worst_transition": metric["worst_transition"],
                }
            )
    write_csv(data_dir / "decomposition_corner_summary.csv", corner_rows)

    print("Running dynamic major-carry sanity")
    dynamic_rows = []
    targets = {
        "baseline": next(r for r in baseline_rows if int(r["code_dec"]) == 0x8000)["vout_v"],
        "ladder": next(r for r in ladder_rows if int(r["code_dec"]) == 0x8000)["vout_v"],
        "driver_equiv": next(r for r in b2_rows if int(r["code_dec"]) == 0x8000)["vout_v"],
    }
    for case, runit in [("baseline", None), ("ladder", None), ("driver_equiv", calibrated_runit)]:
        dynamic_rows.extend(run_dynamic_case(root, out_dir, normalized.resolve(), ngspice_dir, r2r_pins, case, runit, float(targets[case]), args.vdd, args.temp))
    write_csv(data_dir / "decomposition_dynamic.csv", dynamic_rows)

    write_plots(plot_dir, datasets, bit_rows, corner_rows, dynamic_rows)
    made = convert_svgs_to_png(plot_dir)
    print(f"Generated {len(list(plot_dir.glob('*.svg')))} SVG plots and {len(made)} PNG plots")
    print(f"Baseline @0x8000 LSB: {next(r for r in baseline_rows if int(r['code_dec']) == 0x8000)['error_lsb']:.3f}")
    print(f"Test A @0x8000 LSB: {next(r for r in ladder_rows if int(r['code_dec']) == 0x8000)['error_lsb']:.3f}")
    print(f"Test B2 @0x8000 LSB: {next(r for r in b2_rows if int(r['code_dec']) == 0x8000)['error_lsb']:.3f}")


if __name__ == "__main__":
    main()
