#!/usr/bin/env python3
import argparse
import csv
import fcntl
import math
import os
import re
import statistics
import subprocess
from bisect import bisect_left
from pathlib import Path

import run_extracted_r2r_from_gds as base


VDD = 3.3
TEMP = 27.0
BASELINE_CODES = [0x0000, 0x0001, 0x00FF, 0x0100, 0x7FFE, 0x7FFF, 0x8000, 0x8001, 0xBFFF, 0xC000, 0xFFFF]
CORNER_CODES = [0x00FF, 0x0100, 0x7FFF, 0x8000, 0x8001, 0xBFFF, 0xC000, 0xFFFF]
PVT_CODES = [0x7FFF, 0x8000, 0x8001]
MOS_CORNERS = ["typical", "ff", "ss", "fs", "sf"]
RES_LIB_FOR_CORNER = {"typical": "res_typical", "ff": "res_ff", "ss": "res_ss", "fs": "res_typical", "sf": "res_typical"}
PVT_VDDS = [3.0, 3.3, 3.6]
PVT_TEMPS = [-40.0, 27.0, 125.0]
SAMPLE_NS = [1.0, 5.0, 20.0, 80.0]
UNIT_CELLS = [
    "gf180mcu_as_sc_mcu7t3v3__inv_2",
    "gf180mcu_as_sc_mcu7t3v3__inv_4",
    "gf180mcu_as_sc_mcu7t3v3__inv_6",
    "gf180mcu_as_sc_mcu7t3v3__invz_2",
]
DIRECT_CANDIDATES = [
    "gf180mcu_as_sc_mcu7t3v3__inv_2",
    "gf180mcu_as_sc_mcu7t3v3__inv_4",
    "gf180mcu_as_sc_mcu7t3v3__inv_6",
]
OLD_CELL = "gf180mcu_fd_sc_mcu7t5v0__inv_4"


def split_home_path(*parts):
    return Path("/") / "home" / "riccardo" / Path(*parts)


def default_local_pdk_root():
    return split_home_path("Desktop", "test", "test8_as3v3_local_install", "local_pdk_root")


def hcode(code):
    return f"0x{code:04x}"


def sanitize(text):
    return re.sub(r"[^A-Za-z0-9_]+", "_", text)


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
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(proc.stdout)
    if proc.returncode != 0:
        raise SystemExit(f"Command failed ({proc.returncode}): {' '.join(map(str, cmd))}\n{proc.stdout[-4000:]}")
    return proc.stdout


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("")
        return
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    with Path(path).open() as f:
        return list(csv.DictReader(f))


def acquire_run_lock(work_dir):
    lock_path = work_dir / ".run.lock"
    lock = lock_path.open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise SystemExit(f"Another 3.3V driver-swap run is already active: {lock_path}") from exc
    lock.write(f"pid={os.getpid()}\n")
    lock.flush()
    return lock


def parse_lef_sizes(lef):
    sizes = {}
    pins = {}
    lines = Path(lef).read_text(errors="ignore").splitlines()
    i = 0
    while i < len(lines):
        parts = lines[i].split()
        if len(parts) >= 2 and parts[0] == "MACRO":
            name = parts[1]
            cell_pins = []
            size = None
            j = i + 1
            while j < len(lines):
                s = lines[j].strip()
                if s.startswith("SIZE "):
                    m = re.search(r"SIZE\s+([0-9.]+)\s+BY\s+([0-9.]+)", s)
                    if m:
                        size = (float(m.group(1)), float(m.group(2)))
                if s.startswith("PIN "):
                    cell_pins.append(s.split()[1])
                if s == f"END {name}":
                    break
                j += 1
            if size:
                sizes[name] = size
            pins[name] = cell_pins
            i = j
        i += 1
    return sizes, pins


def parse_spice_subckts(spice):
    subckts = {}
    for line in Path(spice).read_text(errors="ignore").splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[0].lower() == ".subckt":
            subckts[parts[1]] = parts[2:]
    return subckts


def local_paths(local_pdk_root):
    local_pdk_root = Path(local_pdk_root)
    local_gf180d = local_pdk_root / "gf180mcuD"
    lib = local_gf180d / "libs.ref" / "gf180mcu_as_sc_mcu7t3v3"
    old_lib = local_gf180d / "libs.ref" / "gf180mcu_fd_sc_mcu7t5v0"
    return {
        "local_pdk_root": local_pdk_root,
        "local_gf180d": local_gf180d,
        "as_lib": lib,
        "as_spice": lib / "spice" / "gf180mcu_as_sc_mcu7t3v3.spice",
        "as_cdl": lib / "cdl" / "gf180mcu_as_sc_mcu7t3v3.cdl",
        "as_lef": lib / "lef" / "gf180mcu_as_sc_mcu7t3v3.lef",
        "as_verilog": lib / "verilog" / "gf180mcu_as_sc_mcu7t3v3.v",
        "old_lef": old_lib / "lef" / "gf180mcu_fd_sc_mcu7t5v0.lef",
        "ngspice": local_gf180d / "libs.tech" / "ngspice",
        "design": local_gf180d / "libs.tech" / "ngspice" / "design.ngspice",
        "models": local_gf180d / "libs.tech" / "ngspice" / "sm141064.ngspice",
    }


def ngspice_header(paths, corner, res_lib, normalized, include_as=True, temp=TEMP):
    lines = [
        f".include {paths['design']}",
        f".lib {paths['models']} {corner}",
        f".lib {paths['models']} {res_lib}",
        f".include {normalized}",
    ]
    if include_as:
        lines.append(f".include {paths['as_spice']}")
    lines.append(f".temp {temp:g}")
    return lines


def source_lines_for_code(code, vdd=VDD):
    return [f"Vraw{idx} raw{idx} 0 {base.raw_voltage(code, bit, vdd):.9g}" for idx, bit in enumerate(base.FORMAL_TO_BIT)]


def xdut_line(case, wrapper_name=None):
    raw_nodes = " ".join(f"raw{idx}" for idx in range(16))
    if case == "baseline_5v_inv4":
        return f"Xdut 0 vdd 0 {raw_nodes} out r2r_top"
    return f"Xdut 0 vdd 0 {raw_nodes} out {wrapper_name}"


def r2r_instance_line(r2r_pins):
    nodes = []
    for pin in r2r_pins:
        if pin in {"VGND", "gf180mcu_gnd"}:
            nodes.append("vss")
        elif pin == "OUT":
            nodes.append("out")
        elif pin.startswith("S["):
            bit = int(pin[2:].strip("[]"))
            nodes.append(f"s{bit}")
        else:
            raise ValueError(f"Unhandled r2r pin {pin}")
    return "Xlad " + " ".join(nodes) + " r2r"


def wrapper_name_for(cell, parallel=1):
    return f"r2r_top_3v3_{cell.split('__')[-1]}_x{parallel}"


def write_wrapper(path, cell, parallel, r2r_pins):
    name = wrapper_name_for(cell, parallel)
    raw = " ".join(f"raw{idx}" for idx in range(16))
    lines = [f".subckt {name} vss vdd gnd {raw} out"]
    for idx, bit in enumerate(base.FORMAL_TO_BIT):
        for rep in range(parallel):
            lines.append(f"Xdrv{idx}_{rep} vdd vdd vss vss s{bit} raw{idx} {cell}")
    lines.append(r2r_instance_line(r2r_pins))
    lines.append(f".ends {name}")
    lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))
    return name


def parse_print_vout(text):
    for line in text.splitlines():
        if line.strip().lower().startswith("v(out)") and "=" in line:
            return float(line.split("=", 1)[1].strip().split()[0])
    raise RuntimeError("v(out) not found")


def write_op_deck(path, paths, normalized, case, code, corner, res_lib, wrapper_file=None, wrapper_name=None, vdd=VDD, temp=TEMP):
    lines = [f"* 3.3V driver swap OP case={case} code={hcode(code)}"]
    lines += ngspice_header(paths, corner, res_lib, normalized, include_as=(case != "baseline_5v_inv4"), temp=temp)
    if wrapper_file:
        lines.append(f".include {wrapper_file}")
    lines.append(f"VDD vdd 0 {vdd:.9g}")
    lines += source_lines_for_code(code, vdd)
    lines += [
        xdut_line(case, wrapper_name),
        ".control",
        "op",
        "print v(out)",
        "quit",
        ".endc",
        ".end",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))


def run_op(root, out_dir, paths, normalized, case, code, corner, res_lib, wrapper_file=None, wrapper_name=None, vdd=VDD, temp=TEMP):
    stem = f"{sanitize(case)}_{corner}_{str(vdd).replace('.', 'p')}v_{str(temp).replace('-', 'm').replace('.', 'p')}c_{code:04x}"
    deck = out_dir / "decks" / f"{stem}.spice"
    log = out_dir / "logs" / f"{stem}.log"
    write_op_deck(deck, paths, normalized, case, code, corner, res_lib, wrapper_file, wrapper_name, vdd, temp)
    text = run(["ngspice", "-b", str(deck)], root, log=log, timeout=240)
    return parse_print_vout(text)


def metrics_for_case(rows, label, vdd):
    samples = [
        {"code_dec": int(r["code_dec"]), "code": r["code"], "vout_v": float(r["vout_v"]), "error_lsb": float(r["error_lsb"])}
        for r in rows
    ]
    return base.metrics_for_samples(samples, vdd, label)


def step_info(rows, vdd):
    by_code = {int(r["code_dec"]): r for r in rows}
    r7 = by_code.get(0x7FFF)
    r8 = by_code.get(0x8000)
    r81 = by_code.get(0x8001)
    step_v = float(r8["vout_v"]) - float(r7["vout_v"]) if r7 and r8 else math.nan
    step_lsb = step_v / base.lsb_v(vdd) if math.isfinite(step_v) else math.nan
    local_monotonic = bool(r7 and r8 and r81 and float(r8["vout_v"]) >= float(r7["vout_v"]) - 1e-9 and float(r81["vout_v"]) >= float(r8["vout_v"]) - 1e-9)
    return r8, step_v, step_lsb, local_monotonic


def run_static_case(root, out_dir, data_dir, paths, normalized, case, codes, corner, res_lib, wrapper_file=None, wrapper_name=None, vdd=VDD, temp=TEMP, filename=None):
    rows = []
    for code in codes:
        vout = run_op(root, out_dir, paths, normalized, case, code, corner, res_lib, wrapper_file, wrapper_name, vdd, temp)
        ideal = base.ideal_v(code, vdd)
        rows.append(
            {
                "case": case,
                "corner": corner,
                "res_lib": res_lib,
                "vdd_v": vdd,
                "temp_c": temp,
                "code_dec": code,
                "code": hcode(code),
                "vout_v": vout,
                "ideal_v": ideal,
                "error_v": vout - ideal,
                "error_lsb": (vout - ideal) / base.lsb_v(vdd),
            }
        )
    if filename:
        write_csv(data_dir / filename, rows)
    return rows


def read_wrdata_multi(path):
    header = None
    rows = []
    with Path(path).open() as f:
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
                rows.append(dict(zip(header, nums)))
                continue
            rows.append({f"col{i}": v for i, v in enumerate(nums)})
    return rows


def unit_deck(path, wave, paths, cell, load_name, load_kind):
    lines = [f"* 3.3V inverter unit test {cell} {load_name}"]
    lines += ngspice_header(paths, "typical", "res_typical", Path("/dev/null"), include_as=False, temp=TEMP)[:3]
    lines += [
        f".include {paths['as_spice']}",
        f"VDD vdd 0 {VDD:.9g}",
        "Vin in 0 PULSE(0 3.3 2n 0.05n 0.05n 10n 20n)",
        f"Xinv vdd vdd 0 0 out in {cell}",
    ]
    if load_kind == "light":
        lines.append("Cload out 0 20f")
    else:
        lines += ["Rload out 0 100k", "Cload out 0 50f"]
    lines += [
        ".control",
        "set filetype=ascii",
        "set wr_singlescale",
        "set wr_vecnames",
        "tran 0.010n 50n",
        f"wrdata {wave} time v(in) v(out) i(vdd)",
        "quit",
        ".endc",
        ".end",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))


def interp_generic(rows, t, key):
    pts = [(row.get("time", row.get("col0")), row[key]) for row in rows if key in row and (row.get("time", row.get("col0")) is not None)]
    pts.sort()
    times = [p[0] for p in pts]
    idx = bisect_left(times, t)
    if idx <= 0:
        return pts[0][1]
    if idx >= len(pts):
        return pts[-1][1]
    t0, v0 = pts[idx - 1]
    t1, v1 = pts[idx]
    if t1 == t0:
        return v1
    return v0 + (t - t0) * (v1 - v0) / (t1 - t0)


def normalize_wave_rows(rows):
    out = []
    for row in rows:
        keys = {k.lower(): v for k, v in row.items()}
        if "time" in keys and "v(in)" in keys and "v(out)" in keys:
            out.append({"time": keys["time"], "vin": keys["v(in)"], "vout": keys["v(out)"], "ivdd": keys.get("vdd#branch", keys.get("i(vdd)", math.nan))})
        elif "col0" in keys:
            vals = [keys[k] for k in sorted(keys) if k.startswith("col")]
            if len(vals) >= 7:
                out.append({"time": vals[0], "vin": vals[2], "vout": vals[4], "ivdd": vals[6]})
    return out


def crossing_time(rows, key, threshold, start, end, rising=True):
    seg = [r for r in rows if start <= r["time"] <= end]
    for a, b in zip(seg, seg[1:]):
        va, vb = a[key], b[key]
        if rising and va <= threshold <= vb:
            return a["time"] + (threshold - va) * (b["time"] - a["time"]) / (vb - va)
        if not rising and va >= threshold >= vb:
            return a["time"] + (threshold - va) * (b["time"] - a["time"]) / (vb - va)
    return math.nan


def run_unit_tests(root, out_dir, data_dir, plot_dir, paths, cells):
    rows = []
    wave_series = []
    for cell in cells:
        for load_name, load_kind in [("light_cap", "light"), ("representative_rc", "repr")]:
            if cell.endswith("__invz_2"):
                rows.append(
                    {
                        "cell": cell,
                        "load": load_name,
                        "status": "FAIL_PIN_ORDER",
                        "voh_v": math.nan,
                        "vol_v": math.nan,
                        "rise_time_ns": math.nan,
                        "fall_time_ns": math.nan,
                        "tplh_ns": math.nan,
                        "tphl_ns": math.nan,
                        "peak_abs_ivdd_a": math.nan,
                        "notes": "tri-state inverter has EN pin and is not a direct drop-in final inverter",
                    }
                )
                continue
            stem = f"{sanitize(cell)}_{load_name}"
            deck = out_dir / "unit" / f"{stem}.spice"
            wave = (out_dir / "unit" / f"{stem}.csv").resolve()
            log = out_dir / "unit" / f"{stem}.log"
            status = "PASS"
            notes = ""
            try:
                unit_deck(deck, wave, paths, cell, load_name, load_kind)
                run(["ngspice", "-b", str(deck)], root, log=log, timeout=300)
                wr = normalize_wave_rows(read_wrdata_multi(wave))
                if not wr:
                    raise RuntimeError("no waveform rows")
                voh = statistics.mean(r["vout"] for r in wr if 32e-9 <= r["time"] <= 39e-9)
                vol = statistics.mean(r["vout"] for r in wr if 22e-9 <= r["time"] <= 29e-9)
                peak_i = max(abs(r.get("ivdd", 0.0)) for r in wr if math.isfinite(r.get("ivdd", math.nan)))
                t_in_r = crossing_time(wr, "vin", 1.65, 2e-9, 4e-9, True)
                t_out_f = crossing_time(wr, "vout", 1.65, 2e-9, 8e-9, False)
                t_in_f = crossing_time(wr, "vin", 1.65, 12e-9, 14e-9, False)
                t_out_r = crossing_time(wr, "vout", 1.65, 12e-9, 20e-9, True)
                tr10 = crossing_time(wr, "vout", 0.33, 12e-9, 25e-9, True)
                tr90 = crossing_time(wr, "vout", 2.97, 12e-9, 25e-9, True)
                tf90 = crossing_time(wr, "vout", 2.97, 2e-9, 12e-9, False)
                tf10 = crossing_time(wr, "vout", 0.33, 2e-9, 12e-9, False)
                rise = tr90 - tr10 if math.isfinite(tr10) and math.isfinite(tr90) else math.nan
                fall = tf10 - tf90 if math.isfinite(tf10) and math.isfinite(tf90) else math.nan
                tplh = t_out_r - t_in_f if math.isfinite(t_out_r) and math.isfinite(t_in_f) else math.nan
                tphl = t_out_f - t_in_r if math.isfinite(t_out_f) and math.isfinite(t_in_r) else math.nan
                if voh < 3.00 or vol > 0.12:
                    status = "FAIL_SWING"
                    notes = "output swing outside thresholds"
                wave_series.append((cell, load_name, wr[:: max(1, len(wr) // 400)]))
            except Exception as exc:
                status = "FAIL_MODEL"
                notes = str(exc)
                voh = vol = peak_i = rise = fall = tplh = tphl = math.nan
            rows.append(
                {
                    "cell": cell,
                    "load": load_name,
                    "status": status,
                    "voh_v": voh,
                    "vol_v": vol,
                    "rise_time_ns": rise * 1e9 if math.isfinite(rise) else math.nan,
                    "fall_time_ns": fall * 1e9 if math.isfinite(fall) else math.nan,
                    "tplh_ns": tplh * 1e9 if math.isfinite(tplh) else math.nan,
                    "tphl_ns": tphl * 1e9 if math.isfinite(tphl) else math.nan,
                    "peak_abs_ivdd_a": peak_i,
                    "notes": notes,
                }
            )
    write_csv(data_dir / "inv3v3_unit_metrics.csv", rows)
    plot_unit_waveforms(plot_dir / "inv3v3_unit_waveforms.svg", wave_series)
    convert_svg(plot_dir / "inv3v3_unit_waveforms.svg")
    return rows


def full_code_list():
    uniform = [round(i * 65535 / 256) for i in range(257)]
    return sorted(set(uniform + BASELINE_CODES))


def choose_best(summary_rows):
    variants = [r for r in summary_rows if r["case"] != "baseline_5v_inv4" and r["sweep"] == "full"]
    if not variants:
        variants = [r for r in summary_rows if r["case"] != "baseline_5v_inv4"]
    def key(row):
        monotonic_bonus = 0 if is_locally_monotonic(row) else 1
        return (monotonic_bonus, abs(float(row["error_8000_lsb"])), abs(float(row["major_carry_step_lsb"]) - 1.0), float(row["area_64_drivers_um2"]))
    return sorted(variants, key=key)[0]


def is_locally_monotonic(row):
    return row["sampled_monotonic"] == "PASS" and row["major_carry_local_monotonic"] == "True"


def selected_full_case_rows(critical_summary):
    variants = [r for r in critical_summary if r["case"] != "baseline_5v_inv4"]
    singles = [r for r in variants if int(r["parallel"]) == 1]
    best_single = choose_best(singles) if singles else choose_best(variants)
    monotonic = [r for r in variants if is_locally_monotonic(r)]
    if monotonic:
        best_parallel = sorted(
            monotonic,
            key=lambda r: (int(r["parallel"]), abs(float(r["error_8000_lsb"])), float(r["area_64_drivers_um2"])),
        )[0]
    else:
        best_parallel = choose_best(variants)
    selected = []
    for row in [best_single, best_parallel]:
        if row["case"] not in {r["case"] for r in selected}:
            selected.append(row)
    return selected


def summarize_static(case, rows, sweep, vdd, baseline_error=None, area=math.nan, parallel=1, cell=""):
    metric = metrics_for_case(rows, case, vdd)
    r8, step_v, step_lsb, local_mono = step_info(rows, vdd)
    error_8000 = float(r8["error_lsb"]) if r8 else math.nan
    improvement = abs(baseline_error) / abs(error_8000) if baseline_error not in (None, 0) and math.isfinite(error_8000) and abs(error_8000) > 1e-15 else math.inf
    return {
        "case": case,
        "cell": cell,
        "parallel": parallel,
        "sweep": sweep,
        "points": len(rows),
        "sampled_monotonic": metric["sampled_monotonic"],
        "major_carry_local_monotonic": str(local_mono),
        "error_8000_lsb": error_8000,
        "major_carry_step_v": step_v,
        "major_carry_step_lsb": step_lsb,
        "worst_code": metric["worst_code"],
        "worst_error_lsb": metric["worst_error_lsb"],
        "worst_transition": metric["worst_transition"],
        "worst_sampled_dnl_lsb": metric["worst_sampled_dnl_lsb"],
        "improvement_factor_vs_baseline": improvement,
        "area_64_drivers_um2": area,
    }


def run_static_sweeps(root, out_dir, data_dir, paths, normalized, wrappers, sizes, mode):
    codes = BASELINE_CODES
    summary = []
    baseline_rows = run_static_case(
        root,
        out_dir,
        data_dir,
        paths,
        normalized,
        "baseline_5v_inv4",
        codes,
        "typical",
        "res_typical",
        filename="baseline_5v_inv4.csv" if mode == "smoke" else "baseline_5v_inv4_critical.csv",
    )
    baseline_summary = summarize_static("baseline_5v_inv4", baseline_rows, "critical" if mode == "full" else "smoke", VDD)
    baseline_error = float(baseline_summary["error_8000_lsb"])
    summary.append(baseline_summary)

    for wrapper in wrappers:
        case = wrapper["case"]
        rows = run_static_case(
            root,
            out_dir,
            data_dir,
            paths,
            normalized,
            case,
            codes,
            "typical",
            "res_typical",
            wrapper["file"],
            wrapper["subckt"],
            filename=f"driver_swap_static_samples_{case}.csv" if mode == "smoke" else f"driver_swap_static_samples_{case}_critical.csv",
        )
        summary.append(
            summarize_static(
                case,
                rows,
                "critical" if mode == "full" else "smoke",
                VDD,
                baseline_error,
                area=wrapper["area_64_drivers_um2"],
                parallel=wrapper["parallel"],
                cell=wrapper["cell"],
            )
        )
    if mode == "full":
        critical_summary = list(summary)
        selected_rows = selected_full_case_rows(critical_summary)
        selected_cases = ["baseline_5v_inv4"] + [r["case"] for r in selected_rows]
        selected_cases = list(dict.fromkeys(selected_cases))
        write_csv(data_dir / "driver_swap_critical_summary.csv", critical_summary)
        write_csv(data_dir / "driver_swap_full_selected_cases.csv", selected_rows)
        full_codes = full_code_list()
        full_rows_by_case = {}
        for case in selected_cases:
            if case == "baseline_5v_inv4":
                rows = run_static_case(
                    root,
                    out_dir,
                    data_dir,
                    paths,
                    normalized,
                    case,
                    full_codes,
                    "typical",
                    "res_typical",
                    filename="baseline_5v_inv4.csv",
                )
                full_rows_by_case[case] = rows
                summary.append(summarize_static(case, rows, "full", VDD))
                continue
            wrapper = next(w for w in wrappers if w["case"] == case)
            rows = run_static_case(
                root,
                out_dir,
                data_dir,
                paths,
                normalized,
                case,
                full_codes,
                "typical",
                "res_typical",
                wrapper["file"],
                wrapper["subckt"],
                filename=f"driver_swap_static_samples_{case}.csv",
            )
            full_rows_by_case[case] = rows
            summary.append(
                summarize_static(
                    case,
                    rows,
                    "full",
                    VDD,
                    baseline_error,
                    area=wrapper["area_64_drivers_um2"],
                    parallel=wrapper["parallel"],
                    cell=wrapper["cell"],
                )
            )
    write_csv(data_dir / "driver_swap_static_summary.csv", summary)
    write_csv(data_dir / "driver_size_sweep.csv", summary)
    return summary


def run_corner_sweep(root, out_dir, data_dir, paths, normalized, selected):
    rows = []
    for item in selected:
        for corner in MOS_CORNERS:
            res_lib = RES_LIB_FOR_CORNER[corner]
            samples = run_static_case(
                root,
                out_dir,
                data_dir,
                paths,
                normalized,
                item["case"],
                CORNER_CODES,
                corner,
                res_lib,
                item.get("wrapper_file"),
                item.get("wrapper_name"),
            )
            metric = metrics_for_case(samples, f"{item['case']}_{corner}", VDD)
            r8, step_v, step_lsb, local_mono = step_info(samples, VDD)
            rows.append(
                {
                    "case": item["case"],
                    "corner": corner,
                    "res_lib": res_lib,
                    "sampled_monotonic": metric["sampled_monotonic"],
                    "major_carry_local_monotonic": str(local_mono),
                    "error_8000_lsb": float(r8["error_lsb"]),
                    "major_carry_step_lsb": step_lsb,
                    "major_carry_step_v": step_v,
                    "worst_code": metric["worst_code"],
                    "worst_error_lsb": metric["worst_error_lsb"],
                    "worst_transition": metric["worst_transition"],
                }
            )
    write_csv(data_dir / "driver_swap_corner_summary.csv", rows)
    return rows


def run_pvt(root, out_dir, data_dir, paths, normalized, selected):
    rows = []
    for item in selected:
        for corner in MOS_CORNERS:
            res_lib = RES_LIB_FOR_CORNER[corner]
            for vdd in PVT_VDDS:
                for temp in PVT_TEMPS:
                    samples = []
                    for code in PVT_CODES:
                        vout = run_op(
                            root,
                            out_dir,
                            paths,
                            normalized,
                            item["case"],
                            code,
                            corner,
                            res_lib,
                            item.get("wrapper_file"),
                            item.get("wrapper_name"),
                            vdd,
                            temp,
                        )
                        ideal = base.ideal_v(code, vdd)
                        samples.append(
                            {
                                "code_dec": code,
                                "code": hcode(code),
                                "vout_v": vout,
                                "error_lsb": (vout - ideal) / base.lsb_v(vdd),
                            }
                        )
                    r7 = next(r for r in samples if r["code_dec"] == 0x7FFF)
                    r8 = next(r for r in samples if r["code_dec"] == 0x8000)
                    r81 = next(r for r in samples if r["code_dec"] == 0x8001)
                    step_v = r8["vout_v"] - r7["vout_v"]
                    rows.append(
                        {
                            "case": item["case"],
                            "corner": corner,
                            "res_lib": res_lib,
                            "vdd_v": vdd,
                            "temp_c": temp,
                            "error_8000_lsb": r8["error_lsb"],
                            "major_carry_step_lsb": step_v / base.lsb_v(vdd),
                            "major_carry_step_v": step_v,
                            "local_monotonic": str(r8["vout_v"] >= r7["vout_v"] - 1e-9 and r81["vout_v"] >= r8["vout_v"] - 1e-9),
                            "worst_local_error_lsb": max(samples, key=lambda r: abs(r["error_lsb"]))["error_lsb"],
                        }
                    )
    write_csv(data_dir / "driver_swap_pvt_summary.csv", rows)
    return rows


def dynamic_deck(path, wave, paths, normalized, case, from_code, to_code, corner, res_lib, wrapper_file=None, wrapper_name=None, vdd=VDD, temp=TEMP):
    def pwl(bit):
        v0 = base.raw_voltage(from_code, bit, vdd)
        v1 = base.raw_voltage(to_code, bit, vdd)
        return f"0n {v0:.9g} 9.975n {v0:.9g} 10.025n {v1:.9g}"
    lines = [f"* 3.3V driver swap dynamic {case} {hcode(from_code)}->{hcode(to_code)}"]
    lines += ngspice_header(paths, corner, res_lib, normalized, include_as=(case != "baseline_5v_inv4"), temp=temp)
    if wrapper_file:
        lines.append(f".include {wrapper_file}")
    lines.append(f"VDD vdd 0 {vdd:.9g}")
    for idx, bit in enumerate(base.FORMAL_TO_BIT):
        lines.append(f"Vraw{idx} raw{idx} 0 PWL({pwl(bit)})")
    lines += [
        xdut_line(case, wrapper_name),
        ".control",
        "set filetype=ascii",
        "set wr_singlescale",
        "set wr_vecnames",
        "tran 0.020n 100n",
        f"wrdata {wave} time v(out)",
        "quit",
        ".endc",
        ".end",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))


def run_dynamic(root, out_dir, data_dir, paths, normalized, selected):
    rows = []
    transitions = [(0x7FFF, 0x8000), (0x0000, 0xFFFF), (0xFFFF, 0x0000)]
    for item in selected:
        for from_code, to_code in transitions:
            target = run_op(root, out_dir, paths, normalized, item["case"], to_code, "typical", "res_typical", item.get("wrapper_file"), item.get("wrapper_name"))
            stem = f"{sanitize(item['case'])}_{from_code:04x}_{to_code:04x}"
            deck = out_dir / "dynamic" / f"{stem}.spice"
            wave = (out_dir / "dynamic" / f"{stem}.csv").resolve()
            log = out_dir / "dynamic" / f"{stem}.log"
            dynamic_deck(deck, wave, paths, normalized, item["case"], from_code, to_code, "typical", "res_typical", item.get("wrapper_file"), item.get("wrapper_name"))
            run(["ngspice", "-b", str(deck)], root, log=log, timeout=600)
            wave_rows = base.read_wrdata(wave)
            for sample in SAMPLE_NS:
                vout = base.interp(wave_rows, (10.0 + sample) * 1e-9)
                rows.append(
                    {
                        "case": item["case"],
                        "transition": f"{hcode(from_code)}->{hcode(to_code)}",
                        "sample_ns": sample,
                        "vout_v": vout,
                        "target_dc_v": target,
                        "settling_error_lsb": (vout - target) / base.lsb_v(VDD),
                        "total_error_lsb": (vout - base.ideal_v(to_code, VDD)) / base.lsb_v(VDD),
                    }
                )
    write_csv(data_dir / "driver_swap_dynamic.csv", rows)
    return rows


def plot_lines(path, title, series, y_key="error_8000_lsb", x_key="label", ylabel="Error (LSB)"):
    width, height = 920, 520
    margin = {"left": 92, "right": 30, "top": 58, "bottom": 115}
    vals = [(str(r[x_key]), float(r[y_key])) for r in series if math.isfinite(float(r[y_key]))]
    if not vals:
        return
    ymin = min(0.0, min(v for _, v in vals))
    ymax = max(0.0, max(v for _, v in vals))
    if ymin == ymax:
        ymax += 1.0
    pad = (ymax - ymin) * 0.08
    ymin -= pad
    ymax += pad
    pw = width - margin["left"] - margin["right"]
    ph = height - margin["top"] - margin["bottom"]
    def sy(v):
        return margin["top"] + (ymax - v) * ph / (ymax - ymin)
    zero = sy(0)
    bw = max(8, pw / len(vals) * 0.7)
    body = [
        '<rect width="100%" height="100%" fill="#fff"/>',
        f'<text x="{width/2}" y="32" text-anchor="middle" font-family="sans-serif" font-size="21" font-weight="700">{title}</text>',
        f'<line x1="{margin["left"]}" y1="{zero:.1f}" x2="{margin["left"]+pw}" y2="{zero:.1f}" stroke="#30363d"/>',
        f'<line x1="{margin["left"]}" y1="{margin["top"]}" x2="{margin["left"]}" y2="{margin["top"]+ph}" stroke="#30363d"/>',
        f'<text x="18" y="{height/2}" transform="rotate(-90 18 {height/2})" text-anchor="middle" font-family="sans-serif" font-size="13">{ylabel}</text>',
    ]
    for i, (label, value) in enumerate(vals):
        cx = margin["left"] + (i + 0.5) * pw / len(vals)
        y = sy(value)
        body.append(f'<rect x="{cx-bw/2:.1f}" y="{min(y, zero):.1f}" width="{bw:.1f}" height="{abs(y-zero):.1f}" fill="#1f77b4"/>')
        body.append(f'<text x="{cx:.1f}" y="{height-74}" transform="rotate(-45 {cx:.1f} {height-74})" text-anchor="end" font-family="sans-serif" font-size="10">{label}</text>')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">\n' + "\n".join(body) + "\n</svg>\n")


def plot_unit_waveforms(path, series):
    width, height = 920, 520
    margin = {"left": 80, "right": 28, "top": 58, "bottom": 70}
    body = ['<rect width="100%" height="100%" fill="#fff"/>', f'<text x="{width/2}" y="32" text-anchor="middle" font-family="sans-serif" font-size="21" font-weight="700">3.3V inverter unit waveforms</text>']
    pw = width - margin["left"] - margin["right"]
    ph = height - margin["top"] - margin["bottom"]
    def sx(t):
        return margin["left"] + (t * 1e9) * pw / 50.0
    def sy(v):
        return margin["top"] + (3.5 - v) * ph / 3.5
    colors = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#17becf"]
    body.append(f'<line x1="{margin["left"]}" y1="{margin["top"]+ph}" x2="{margin["left"]+pw}" y2="{margin["top"]+ph}" stroke="#30363d"/>')
    body.append(f'<line x1="{margin["left"]}" y1="{margin["top"]}" x2="{margin["left"]}" y2="{margin["top"]+ph}" stroke="#30363d"/>')
    for idx, (cell, load, rows) in enumerate(series[:6]):
        pts = " ".join(f"{sx(r['time']):.1f},{sy(r['vout']):.1f}" for r in rows)
        color = colors[idx % len(colors)]
        body.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.8"/>')
        body.append(f'<text x="{margin["left"]+12}" y="{margin["top"]+18+16*idx}" font-family="sans-serif" font-size="11" fill="{color}">{cell.split("__")[-1]} {load}</text>')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">\n' + "\n".join(body) + "\n</svg>\n")


def convert_svg(svg):
    if not Path(svg).exists():
        return False
    converter = subprocess.run(["bash", "-lc", "command -v rsvg-convert"], stdout=subprocess.PIPE, text=True, check=False)
    if converter.returncode != 0:
        return False
    subprocess.run(["rsvg-convert", str(svg), "-o", str(Path(svg).with_suffix(".png"))], check=True)
    return True


def make_plots(plot_dir, data_dir):
    summary = read_csv(data_dir / "driver_swap_static_summary.csv")
    size_source = [r for r in summary if r["sweep"] in {"critical", "smoke"}]
    if not size_source:
        size_source = summary
    full_source = [r for r in summary if r["sweep"] == "full"]
    if not full_source:
        full_source = size_source
    size_rows = [{"label": r["case"].replace("gf180mcu_as_sc_mcu7t3v3__", ""), **r} for r in size_source]
    full_rows = [{"label": r["case"].replace("gf180mcu_as_sc_mcu7t3v3__", ""), **r} for r in full_source]
    plot_lines(plot_dir / "driver_swap_improvement_bar.svg", "Improvement factor vs 5V baseline", size_rows, "improvement_factor_vs_baseline", "label", "Improvement factor")
    plot_lines(plot_dir / "driver_swap_major_carry.svg", "Major-carry step", size_rows, "major_carry_step_lsb", "label", "Step (LSB)")
    plot_lines(plot_dir / "driver_size_vs_error.svg", "Driver size vs error @ 0x8000", size_rows, "error_8000_lsb", "label", "Error (LSB)")
    plot_lines(plot_dir / "driver_size_vs_major_carry_step.svg", "Driver size vs major-carry step", size_rows, "major_carry_step_lsb", "label", "Step (LSB)")
    plot_lines(plot_dir / "driver_swap_error_overlay.svg", "Full selected error @ 0x8000", full_rows, "error_8000_lsb", "label", "Error (LSB)")
    corner = read_csv(data_dir / "driver_swap_corner_summary.csv") if (data_dir / "driver_swap_corner_summary.csv").exists() else []
    for r in corner:
        r["label"] = f"{r['case']}_{r['corner']}".replace("gf180mcu_as_sc_mcu7t3v3__", "")
    plot_lines(plot_dir / "driver_swap_corner_error.svg", "Corner error @ 0x8000", corner, "error_8000_lsb", "label", "Error (LSB)")
    plot_lines(plot_dir / "driver_swap_corner_major_carry.svg", "Corner major-carry step", corner, "major_carry_step_lsb", "label", "Step (LSB)")
    pvt = read_csv(data_dir / "driver_swap_pvt_summary.csv") if (data_dir / "driver_swap_pvt_summary.csv").exists() else []
    worst = {}
    for r in pvt:
        key = r["case"]
        if key not in worst or abs(float(r["error_8000_lsb"])) > abs(float(worst[key]["error_8000_lsb"])):
            worst[key] = dict(r, label=key.replace("gf180mcu_as_sc_mcu7t3v3__", ""))
    plot_lines(plot_dir / "driver_swap_pvt_worst_case.svg", "Worst PVT error @ 0x8000", list(worst.values()), "error_8000_lsb", "label", "Error (LSB)")
    dynamic = read_csv(data_dir / "driver_swap_dynamic.csv") if (data_dir / "driver_swap_dynamic.csv").exists() else []
    dyn80 = [dict(r, label=f"{r['case']}_{r['transition']}_{r['sample_ns']}ns".replace("gf180mcu_as_sc_mcu7t3v3__", "")) for r in dynamic if float(r["sample_ns"]) == 80.0 and r["transition"] == "0x7fff->0x8000"]
    plot_lines(plot_dir / "driver_swap_dynamic_major_carry.svg", "Dynamic 0x7fff->0x8000 @80ns", dyn80, "total_error_lsb", "label", "Total error (LSB)")
    for svg in plot_dir.glob("*.svg"):
        convert_svg(svg)


def write_discovery_reports(work_dir, paths, subckts, sizes, lef_pins):
    rows = []
    for cell in UNIT_CELLS:
        suffix = cell.split("__")[-1].split("_")[-1]
        pins = subckts.get(cell, [])
        w, h = sizes.get(cell, (math.nan, math.nan))
        rows.append(
            {
                "Cell": cell,
                "View file": str(paths["as_spice"]),
                "Subckt name": cell if cell in subckts else "missing",
                "Pin order": " ".join(pins),
                "Drive/size suffix": suffix,
                "LEF size": f"{w:g} x {h:g} um" if math.isfinite(w) else "missing",
                "ngspice candidate?": "YES" if cell in DIRECT_CANDIDATES else "NO",
                "Notes": "direct inverter" if cell in DIRECT_CANDIDATES else "tri-state, not direct drop-in",
            }
        )
    table = ["| Cell | View file | Subckt name | Pin order | Drive/size suffix | LEF size | ngspice candidate? | Notes |", "| ---- | --------- | ----------- | --------- | ----------------- | -------- | -----------------: | ----- |"]
    for r in rows:
        table.append("| " + " | ".join(str(r[k]) for k in ["Cell", "View file", "Subckt name", "Pin order", "Drive/size suffix", "LEF size", "ngspice candidate?", "Notes"]) + " |")
    (work_dir / "3V3_LIBRARY_DISCOVERY.md").write_text(
        "\n".join(
            [
                "# 3.3V Library Discovery",
                "",
                f"- LOCAL_PDK_ROOT: `{paths['local_pdk_root']}`",
                f"- LOCAL_GF180D: `{paths['local_gf180d']}`",
                f"- AS_3V3_LIB: `{paths['as_lib']}`",
                f"- Spice view: `{paths['as_spice']}`",
                f"- CDL view: `{paths['as_cdl']}`",
                f"- LEF view: `{paths['as_lef']}`",
                f"- Verilog view: `{paths['as_verilog']}`",
                "",
                *table,
                "",
            ]
        )
    )
    (work_dir / "3V3_MODEL_STACK.md").write_text(
        "\n".join(
            [
                "# 3.3V Model Stack",
                "",
                f"- `design.ngspice`: `{paths['design']}`",
                f"- `sm141064.ngspice`: `{paths['models']}`",
                f"- Standard-cell spice: `{paths['as_spice']}`",
                "- MOS corners used: `typical`, `ff`, `ss`, `fs`, `sf`.",
                "- Resistor corners used: `res_typical`, `res_ff`, `res_ss`; `fs` and `sf` use `res_typical` for the ladder resistor corner unless otherwise stated.",
                "- The 3.3V cells instantiate `nfet_03v3` and `pfet_03v3` devices from the local model file.",
                "",
                "Smoke command:",
                "",
                "```sh",
                "LOCAL_PDK_ROOT=/home/riccardo/Desktop/test/test8_as3v3_local_install/local_pdk_root sim/scripts/run_3v3_driver_swap.py --mode smoke",
                "```",
                "",
            ]
        )
    )


def write_unit_report(work_dir, rows):
    table = ["| Cell | Load | Status | VOH | VOL | Rise ns | Fall ns | Notes |", "| ---- | ---- | ------ | --: | --: | ------: | ------: | ----- |"]
    for r in rows:
        table.append(
            f"| `{r['cell']}` | {r['load']} | {r['status']} | {float(r['voh_v']):.4g} | {float(r['vol_v']):.4g} | {float(r['rise_time_ns']):.4g} | {float(r['fall_time_ns']):.4g} | {r['notes']} |"
        )
    (work_dir / "3V3_INVERTER_UNIT_TEST.md").write_text(
        "\n".join(
            [
                "# 3.3V Inverter Unit Test",
                "",
                "Unit tests use VDD = 3.3 V, typical MOS/resistor models, 27 C, a 0 to 3.3 V pulse input, and two output loads.",
                "",
                *table,
                "",
                "Candidates used for DAC swap must pass both light and representative load tests and must be direct inverters, not tri-state cells.",
                "",
                "![Unit waveforms](plots/inv3v3_unit_waveforms.png)",
                "",
            ]
        )
    )


def write_area_reports(work_dir, data_dir, wrappers, old_size):
    rows = []
    ow, oh = old_size
    for wrapper in wrappers:
        w, h = wrapper["size"]
        rows.append(
            {
                "case": wrapper["case"],
                "cell": wrapper["cell"],
                "parallel": wrapper["parallel"],
                "cell_width_um": w,
                "cell_height_um": h,
                "single_driver_area_um2": w * h,
                "one_channel_16_driver_area_um2": w * h * 16 * wrapper["parallel"],
                "four_channel_64_driver_area_um2": w * h * 64 * wrapper["parallel"],
                "old_inv4_single_area_um2": ow * oh,
                "area_ratio_vs_old_inv4_64": (w * h * wrapper["parallel"]) / (ow * oh) if ow and oh else math.nan,
            }
        )
    write_csv(data_dir / "driver_swap_area_estimate.csv", rows)
    table = ["| Case | Parallel | 64-driver area um2 | Ratio vs old inv4 |", "| ---- | -------: | -----------------: | ----------------: |"]
    for r in rows:
        table.append(f"| `{r['case']}` | {r['parallel']} | {float(r['four_channel_64_driver_area_um2']):.3f} | {float(r['area_ratio_vs_old_inv4_64']):.3f} |")
    (work_dir / "DRIVER_SWAP_LAYOUT_FEASIBILITY.md").write_text(
        "\n".join(
            [
                "# Driver Swap Layout Feasibility",
                "",
                f"Old 5V `inv_4` LEF size used for comparison: `{ow:g} x {oh:g} um`.",
                "",
                *table,
                "",
                "These are standard-cell bounding-box estimates only. No layout was modified.",
                "",
            ]
        )
    )


def write_baseline_status(work_dir, extracted, normalized, mapping, baseline_summary):
    (work_dir / "EXTRACTED_DAC_BASELINE_STATUS.md").write_text(
        "\n".join(
            [
                "# Extracted DAC Baseline Status",
                "",
                f"- Extracted netlist: `{extracted}`",
                f"- Normalized netlist: `{normalized}`",
                "- `poly_res`: `1k` from the reused extraction.",
                f"- `r2r_top` pins: `{' '.join(mapping['r2r_top_pins'])}`",
                f"- `r2r` pins: `{' '.join(mapping['r2r_pins'])}`",
                f"- Raw formal pin to bit mapping: `{mapping['formal_to_bit']}`",
                "",
                "| Metric | Value |",
                "| ------ | ----- |",
                f"| baseline error at `0x8000` | `{float(baseline_summary['error_8000_lsb']):.3f} LSB` |",
                f"| baseline major-carry step | `{float(baseline_summary['major_carry_step_lsb']):.3f} LSB` |",
                f"| sampled monotonicity | {baseline_summary['sampled_monotonic']} |",
                f"| worst code | `{baseline_summary['worst_code']}` |",
                f"| worst transition | `{baseline_summary['worst_transition']}` |",
                "",
            ]
        )
    )


def main():
    parser = argparse.ArgumentParser(description="Virtual 3.3V driver swap study for PolyWave extracted R-2R DAC.")
    parser.add_argument("--mode", choices=["smoke", "full"], default="full")
    parser.add_argument("--out-dir", default="sim/_generated/driver_swap_3v3")
    parser.add_argument("--work-dir", default="_codex_polywave_3v3_driver_swap")
    parser.add_argument("--local-pdk-root", default=os.environ.get("LOCAL_PDK_ROOT", str(default_local_pdk_root())))
    parser.add_argument("--normalized", default="sim/_generated/extraction/klayout_lvs_1k/tt_um_odgrip_polywave_extracted.ngspice_pdkres.cir")
    parser.add_argument("--extracted", default="sim/_generated/extraction/klayout_lvs_1k/tt_um_odgrip_polywave_extracted.cir")
    args = parser.parse_args()

    root = base.repo_root()
    out_dir = root / args.out_dir
    work_dir = root / args.work_dir
    data_dir = work_dir / "data"
    plot_dir = work_dir / "plots"
    wrappers_dir = out_dir / "wrappers"
    for p in [out_dir, work_dir, data_dir, plot_dir, wrappers_dir]:
        p.mkdir(parents=True, exist_ok=True)
    run_lock = acquire_run_lock(work_dir)

    paths = local_paths(Path(args.local_pdk_root))
    required = ["as_lib", "as_spice", "as_lef", "design", "models"]
    missing = [key for key in required if not paths[key].exists()]
    if missing:
        raise SystemExit(f"Missing local PDK/library paths: {missing}")
    normalized = root / args.normalized
    extracted = root / args.extracted
    if not normalized.exists() or not extracted.exists():
        raise SystemExit("Missing extracted/normalized DAC netlist.")

    subckts = parse_spice_subckts(paths["as_spice"])
    sizes, lef_pins = parse_lef_sizes(paths["as_lef"])
    old_sizes, _ = parse_lef_sizes(paths["old_lef"])
    old_size = old_sizes.get(OLD_CELL, (math.nan, math.nan))
    write_discovery_reports(work_dir, paths, subckts, sizes, lef_pins)

    print("Running 3.3V inverter unit tests")
    unit_rows = run_unit_tests(root, out_dir, data_dir, plot_dir, paths, UNIT_CELLS)
    write_unit_report(work_dir, unit_rows)
    pass_cells = []
    for cell in DIRECT_CANDIDATES:
        cell_rows = [r for r in unit_rows if r["cell"] == cell]
        if cell_rows and all(r["status"] == "PASS" for r in cell_rows):
            pass_cells.append(cell)
    if not pass_cells:
        raise SystemExit("No direct 3.3V inverter candidate passed unit tests.")

    mapping = base.discover_mapping(normalized)
    r2r_pins = mapping["r2r_pins"]
    wrappers = []
    for cell in pass_cells:
        for parallel in [1]:
            subckt = wrapper_name_for(cell, parallel)
            path = wrappers_dir / f"{subckt}.subckt"
            write_wrapper(path, cell, parallel, r2r_pins)
            w, h = sizes[cell]
            wrappers.append(
                {
                    "case": f"{cell}_x{parallel}",
                    "cell": cell,
                    "parallel": parallel,
                    "subckt": subckt,
                    "file": path.resolve(),
                    "size": (w, h),
                    "area_64_drivers_um2": w * h * 64 * parallel,
                }
            )
    # Always include parallel variants for the strongest direct inverter.
    strongest = "gf180mcu_as_sc_mcu7t3v3__inv_6" if "gf180mcu_as_sc_mcu7t3v3__inv_6" in pass_cells else pass_cells[-1]
    for parallel in [2, 4, 8, 16, 32, 64]:
        subckt = wrapper_name_for(strongest, parallel)
        path = wrappers_dir / f"{subckt}.subckt"
        write_wrapper(path, strongest, parallel, r2r_pins)
        w, h = sizes[strongest]
        wrappers.append(
            {
                "case": f"{strongest}_x{parallel}",
                "cell": strongest,
                "parallel": parallel,
                "subckt": subckt,
                "file": path.resolve(),
                "size": (w, h),
                "area_64_drivers_um2": w * h * 64 * parallel,
            }
        )

    write_area_reports(work_dir, data_dir, wrappers, old_size)

    print("Running static sweeps")
    static_summary = run_static_sweeps(root, out_dir, data_dir, paths, normalized.resolve(), wrappers, sizes, args.mode)
    baseline_summary = next((r for r in static_summary if r["case"] == "baseline_5v_inv4" and r["sweep"] == "full"), None)
    if baseline_summary is None:
        baseline_summary = next(r for r in static_summary if r["case"] == "baseline_5v_inv4")
    write_baseline_status(work_dir, extracted, normalized, mapping, baseline_summary)
    if args.mode == "smoke":
        make_plots(plot_dir, data_dir)
        print(f"Baseline @0x8000: {float(baseline_summary['error_8000_lsb']):.3f} LSB")
        best = choose_best(static_summary)
        print(f"Best smoke candidate: {best['case']} @0x8000 {float(best['error_8000_lsb']):.3f} LSB step {float(best['major_carry_step_lsb']):.3f} LSB")
        return

    best = choose_best(static_summary)
    singles = [r for r in static_summary if r["case"] != "baseline_5v_inv4" and r["parallel"] == 1]
    best_single = choose_best(singles) if singles else best
    selected_cases = [
        {"case": "baseline_5v_inv4"},
    ]
    for row in [best_single, best]:
        if row["case"] not in {item["case"] for item in selected_cases}:
            wrapper = next(w for w in wrappers if w["case"] == row["case"])
            selected_cases.append({"case": row["case"], "wrapper_file": wrapper["file"], "wrapper_name": wrapper["subckt"]})

    print("Running corner sweep")
    run_corner_sweep(root, out_dir, data_dir, paths, normalized.resolve(), selected_cases)
    print("Running targeted PVT")
    run_pvt(root, out_dir, data_dir, paths, normalized.resolve(), selected_cases)
    print("Running dynamic checks")
    run_dynamic(root, out_dir, data_dir, paths, normalized.resolve(), selected_cases)
    make_plots(plot_dir, data_dir)
    print(f"Baseline @0x8000: {float(baseline_summary['error_8000_lsb']):.3f} LSB")
    print(f"Best candidate: {best['case']} @0x8000 {float(best['error_8000_lsb']):.3f} LSB step {float(best['major_carry_step_lsb']):.3f} LSB")


if __name__ == "__main__":
    main()
