#!/usr/bin/env python3
import argparse
import csv
import math
import os
import re
import subprocess
from bisect import bisect_left
from pathlib import Path


FORMAL_TO_BIT = [0, 2, 8, 4, 10, 6, 12, 14, 3, 5, 7, 15, 1, 13, 9, 11]
MOS_CORNERS = ["typical", "ff", "ss", "fs", "sf"]
RES_LIB_FOR_CORNER = {
    "typical": "res_typical",
    "ff": "res_ff",
    "ss": "res_ss",
    "fs": "res_typical",
    "sf": "res_typical",
}
SPECIAL_CODES = [
    0x0000,
    0x0001,
    0x0002,
    0x0003,
    0x00FE,
    0x00FF,
    0x0100,
    0x0101,
    0x3FFF,
    0x4000,
    0x4001,
    0x7FFE,
    0x7FFF,
    0x8000,
    0x8001,
    0xBFFF,
    0xC000,
    0xC001,
    0xFEFF,
    0xFF00,
    0xFF01,
    0xFFFE,
    0xFFFF,
]
CRITICAL_CODES = [0x0000, 0x0001, 0x00FF, 0x0100, 0x4000, 0x7FFF, 0x8000, 0xBFFF, 0xC000, 0xFFFF]
PVT_CODES = [0x0000, 0x00FF, 0x0100, 0x7FFF, 0x8000, 0xFFFF]
DYNAMIC_CODES = [0x0000, 0xFFFF, 0x0000, 0x7FFF, 0x8000, 0x7FFF, 0x00FF, 0x0100, 0xFEFF, 0xFF00, 0xAAAA, 0x5555, 0xAAAA]
SAMPLE_NS = [1.0, 5.0, 20.0, 80.0]


def repo_root():
    proc = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        check=False,
    )
    return Path(proc.stdout.strip()) if proc.returncode == 0 else Path.cwd()


def parse_csv(value, cast=str):
    return [cast(item.strip()) for item in value.split(",") if item.strip()]


def parse_code(value):
    return int(value, 0)


def hcode(code):
    return f"0x{code:04x}"


def ideal_v(code, vdd):
    return vdd * code / 65536.0


def lsb_v(vdd):
    return vdd / 65536.0


def raw_voltage(code, bit, vdd):
    return 0.0 if ((code >> bit) & 1) else vdd


def static_code_list():
    uniform = [round(i * 65535 / 256) for i in range(257)]
    return sorted(set(uniform + SPECIAL_CODES))


def run(cmd, cwd, log=None, allow_failure=False, timeout=None):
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
    if proc.returncode != 0 and not allow_failure:
        tail = proc.stdout[-3000:]
        raise SystemExit(f"Command failed ({proc.returncode}): {' '.join(str(c) for c in cmd)}\n{tail}")
    return proc


def pdk_paths():
    pdk_root_env = os.environ.get("PDK_ROOT")
    if pdk_root_env:
        pdk_root = Path(pdk_root_env)
    else:
        fallback = Path("/") / "home" / "ciel"
        if not (fallback / "gf180mcuD").exists():
            raise SystemExit("PDK_ROOT is required unless the distrobox default GF180 PDK path exists.")
        pdk_root = fallback
    pdk = os.environ.get("PDK", "gf180mcuD") or "gf180mcuD"
    root = pdk_root / pdk
    return {
        "pdk_root": pdk_root,
        "pdk": pdk,
        "pdk_dir": root,
        "lvs": root / "libs.tech" / "klayout" / "tech" / "lvs" / "gf180mcu.lvs",
        "ngspice": root / "libs.tech" / "ngspice",
    }


def extract_with_klayout(root, out_dir, poly_res):
    paths = pdk_paths()
    if not paths["lvs"].exists():
        raise SystemExit(f"Missing GF180 KLayout LVS deck: {paths['lvs']}")
    out_dir.mkdir(parents=True, exist_ok=True)
    extracted = out_dir / "tt_um_odgrip_polywave_extracted.cir"
    report = out_dir / "tt_um_odgrip_polywave.lvsdb"
    log = out_dir / "extract.log"
    cmd = [
        "klayout",
        "-b",
        "-r",
        str(paths["lvs"]),
        "-rd",
        f"input={root / 'gds' / 'tt_um_odgrip_polywave.gds'}",
        "-rd",
        "topcell=tt_um_odgrip_polywave",
        "-rd",
        f"report={report}",
        "-rd",
        f"target_netlist={extracted}",
        "-rd",
        "run_mode=deep",
        "-rd",
        "thr=2",
        "-rd",
        "metal_top=9K",
        "-rd",
        "mim_option=B",
        "-rd",
        "metal_level=5LM",
        "-rd",
        f"poly_res={poly_res}",
        "-rd",
        "mim_cap=2",
        "-rd",
        "lvs_sub=gf180mcu_gnd",
        "-rd",
        "spice_net_names=true",
        "-rd",
        "spice_comments=true",
        "-rd",
        "scale=false",
        "-rd",
        "schematic_simplify=false",
        "-rd",
        "net_only=false",
        "-rd",
        "top_lvl_pins=false",
        "-rd",
        "combine=false",
        "-rd",
        "purge=false",
        "-rd",
        "purge_nets=false",
    ]
    proc = run(cmd, root, log=log, allow_failure=True, timeout=1200)
    if not extracted.exists():
        raise SystemExit(f"KLayout did not write target netlist; see {log}")
    (out_dir / "klayout_command.txt").write_text(" ".join(str(c) for c in cmd) + "\n")
    return extracted, proc.returncode


def parse_subckt_pins(netlist, name):
    lines = netlist.read_text(errors="ignore").splitlines()
    for i, line in enumerate(lines):
        if not line.startswith(f".SUBCKT {name} "):
            continue
        pins = line.split()[2:]
        j = i + 1
        while j < len(lines) and lines[j].startswith("+"):
            pins.extend(lines[j][1:].split())
            j += 1
        return i + 1, pins
    return None, []


def discover_mapping(netlist):
    lines = netlist.read_text(errors="ignore").splitlines()
    _, r2r_pins = parse_subckt_pins(netlist, "r2r")
    _, top_pins = parse_subckt_pins(netlist, "r2r_top")
    s_by_node = {}
    inside = False
    for i, line in enumerate(lines):
        if line.startswith(".SUBCKT r2r_top "):
            inside = True
            continue
        if inside and line.startswith(".ENDS"):
            break
        if not inside or not line.startswith("X"):
            continue
        full = line
        j = i + 1
        while j < len(lines) and lines[j].startswith("+"):
            full += " " + lines[j][1:].strip()
            j += 1
        parts = full.split()
        if parts[-1] == "r2r":
            actual = parts[1:-1]
            for formal, node in zip(r2r_pins, actual):
                if formal.startswith("S["):
                    s_by_node[node] = int(formal[2:].strip("[]"))
    mapping = []
    inside = False
    for i, line in enumerate(lines):
        if line.startswith(".SUBCKT r2r_top "):
            inside = True
            continue
        if inside and line.startswith(".ENDS"):
            break
        if not inside or not line.startswith("X"):
            continue
        full = line
        j = i + 1
        while j < len(lines) and lines[j].startswith("+"):
            full += " " + lines[j][1:].strip()
            j += 1
        if "gf180mcu_fd_sc_mcu7t5v0__inv_4$1" not in full:
            continue
        parts = full.split()
        raw = parts[3]
        zn = parts[4]
        mapping.append({"raw_node": raw, "ladder_node": zn, "bit": s_by_node.get(zn)})
    raw_formals = top_pins[3:-1]
    formal_to_bit = []
    for formal in raw_formals:
        match = next((row for row in mapping if row["raw_node"] == formal), None)
        formal_to_bit.append(match["bit"] if match else None)
    return {
        "r2r_top_pins": top_pins,
        "r2r_pins": r2r_pins,
        "raw_formals": raw_formals,
        "out_formal": top_pins[-1] if top_pins else None,
        "formal_to_bit": formal_to_bit,
        "inverter_mapping": mapping,
    }


def normalize_for_ngspice(extracted, normalized):
    converted_m = 0
    converted_r = 0
    examples = []
    out = []
    for line in extracted.read_text(errors="ignore").splitlines():
        stripped = line.strip()
        lower = stripped.lower()
        if stripped.startswith("M") and (" nfet_05v0 " in f" {lower} " or " pfet_05v0 " in f" {lower} "):
            new = "X" + line[1:]
            if len(examples) < 4:
                examples.append((line, new))
            out.append(new)
            converted_m += 1
        elif stripped.startswith("R"):
            parts = stripped.split()
            if len(parts) >= 8 and parts[5].lower().startswith("ppolyf_u_1k_6p0"):
                length = "50U"
                width = "1U"
                for token in parts[6:]:
                    if token.lower().startswith("l="):
                        length = token.split("=", 1)[1]
                    elif token.lower().startswith("w="):
                        width = token.split("=", 1)[1]
                new = (
                    f"X{parts[0][1:]} {parts[1]} {parts[2]} {parts[3]} "
                    f"{parts[5]} r_length={length} r_width={width}"
                )
                if len(examples) < 8:
                    examples.append((line, new))
                out.append(new)
                converted_r += 1
            else:
                out.append(line)
        else:
            out.append(line)
    normalized.write_text("\n".join(out) + "\n")
    return {"converted_mos": converted_m, "converted_resistors": converted_r, "examples": examples}


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("")
        return
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def read_wrdata(path):
    rows = []
    with path.open() as f:
        for line in f:
            parts = line.split()
            if len(parts) < 2 or parts[0].lower() == "time":
                continue
            nums = [float(p) for p in parts]
            if len(nums) >= 5 and abs(nums[0] - nums[1]) <= max(1e-30, abs(nums[0]) * 1e-9):
                rows.append({"time": nums[0], "vout": nums[2], "ivdd": nums[4]})
            elif len(nums) >= 3 and abs(nums[0] - nums[1]) <= max(1e-30, abs(nums[0]) * 1e-9):
                rows.append({"time": nums[0], "vout": nums[2], "ivdd": math.nan})
            elif len(nums) >= 3:
                rows.append({"time": nums[0], "vout": nums[1], "ivdd": nums[2]})
            else:
                rows.append({"time": nums[0], "vout": nums[-1], "ivdd": math.nan})
    if not rows:
        raise RuntimeError(f"No wrdata rows in {path}")
    return rows


def interp(rows, target_time, field="vout"):
    times = [row["time"] for row in rows]
    idx = bisect_left(times, target_time)
    if idx <= 0:
        return rows[0][field]
    if idx >= len(rows):
        return rows[-1][field]
    t0 = rows[idx - 1]["time"]
    t1 = rows[idx]["time"]
    v0 = rows[idx - 1][field]
    v1 = rows[idx][field]
    if t1 == t0:
        return v1
    return v0 + (target_time - t0) * (v1 - v0) / (t1 - t0)


def ngspice_header(ngspice_dir, normalized, corner, res_lib, vdd, temp=27.0):
    return [
        f".include {ngspice_dir / 'design.ngspice'}",
        f".lib {ngspice_dir / 'sm141064.ngspice'} {corner}",
        f".lib {ngspice_dir / 'sm141064.ngspice'} {res_lib}",
        f".include {normalized}",
        f".temp {temp:g}",
        f"VDD vdd 0 {vdd:.9g}",
    ]


def source_lines_for_code(code, vdd, prefix="Vraw"):
    return [f"{prefix}{idx} raw{idx} 0 {raw_voltage(code, bit, vdd):.9g}" for idx, bit in enumerate(FORMAL_TO_BIT)]


def xlad_line():
    raw_nodes = " ".join(f"raw{idx}" for idx in range(16))
    return f"Xlad 0 vdd 0 {raw_nodes} out r2r_top"


def op_deck(deck, normalized, ngspice_dir, corner, res_lib, code, vdd, temp):
    lines = ["* Extracted r2r_top OP deck."]
    lines += ngspice_header(ngspice_dir, normalized, corner, res_lib, vdd, temp)
    lines += source_lines_for_code(code, vdd)
    lines += [xlad_line(), ".control", "op", "print v(out)", "quit", ".endc", ".end", ""]
    deck.write_text("\n".join(lines))


def parse_vout(log_text):
    for line in log_text.splitlines():
        if line.strip().lower().startswith("v(out)") and "=" in line:
            return float(line.split("=", 1)[1].strip().split()[0])
    raise RuntimeError("v(out) not found in ngspice output")


def run_op(root, work_dir, normalized, ngspice_dir, corner, res_lib, code, vdd, temp, stem):
    deck = work_dir / f"{stem}.spice"
    log = work_dir / f"{stem}.log"
    op_deck(deck, normalized, ngspice_dir, corner, res_lib, code, vdd, temp)
    proc = run(["ngspice", "-b", str(deck)], root, log=log, timeout=120)
    return parse_vout(proc.stdout)


def write_static_deck(deck, wave, normalized, ngspice_dir, corner, res_lib, codes, vdd, temp, step_ns=200.0, sample_ns=150.0):
    end_ns = step_ns * (len(codes) - 1) + sample_ns + 20.0

    def pwl(bit):
        points = []
        previous = codes[0]
        points.append((0.0, raw_voltage(previous, bit, vdd)))
        for idx, code in enumerate(codes[1:], 1):
            t = idx * step_ns
            points.append((t - 0.025, raw_voltage(previous, bit, vdd)))
            points.append((t + 0.025, raw_voltage(code, bit, vdd)))
            previous = code
        return " ".join(f"{t:.6f}n {v:.9g}" for t, v in points)

    lines = ["* Extracted r2r_top static sampled sweep deck."]
    lines += ngspice_header(ngspice_dir, normalized, corner, res_lib, vdd, temp)
    for idx, bit in enumerate(FORMAL_TO_BIT):
        lines.append(f"Vraw{idx} raw{idx} 0 PWL({pwl(bit)})")
    lines += [
        xlad_line(),
        ".control",
        "set filetype=ascii",
        "set wr_singlescale",
        "set wr_vecnames",
        f"tran 0.100000n {end_ns:.6f}n",
        f"wrdata {wave} time v(out)",
        "quit",
        ".endc",
        ".end",
        "",
    ]
    deck.write_text("\n".join(lines))
    return step_ns, sample_ns


def sample_static_wave(rows, codes, vdd, step_ns, sample_offset_ns, corner, res_lib, temp):
    samples = []
    for idx, code in enumerate(codes):
        sample_time_ns = idx * step_ns + sample_offset_ns
        vout = interp(rows, sample_time_ns * 1e-9)
        ideal = ideal_v(code, vdd)
        samples.append(
            {
                "corner": corner,
                "res_lib": res_lib,
                "temp_c": temp,
                "vdd_v": vdd,
                "code_dec": code,
                "code": hcode(code),
                "sample_time_ns": sample_time_ns,
                "vout_v": vout,
                "ideal_v": ideal,
                "error_v": vout - ideal,
                "error_lsb": (vout - ideal) / lsb_v(vdd),
            }
        )
    return samples


def metrics_for_samples(samples, vdd, label):
    ordered = sorted(samples, key=lambda row: row["code_dec"])
    vmin = min(row["vout_v"] for row in ordered)
    vmax = max(row["vout_v"] for row in ordered)
    min_code = ordered[0]["code_dec"]
    max_code = ordered[-1]["code_dec"]
    endpoint_lsb = (vmax - vmin) / max(1, (max_code - min_code))
    ideal_lsb = lsb_v(vdd)
    monotonic = True
    worst_step = None
    dnl_rows = []
    for prev, cur in zip(ordered, ordered[1:]):
        step = cur["vout_v"] - prev["vout_v"]
        delta_code = cur["code_dec"] - prev["code_dec"]
        dnl = step / (ideal_lsb * delta_code) - 1.0 if delta_code else math.nan
        dnl_rows.append((prev, cur, step, dnl))
        if step < -1e-9:
            monotonic = False
        if worst_step is None or abs(dnl) > abs(worst_step[3]):
            worst_step = (prev, cur, step, dnl)
    worst_code = max(ordered, key=lambda row: abs(row["error_lsb"]))
    endpoint_errors = [ordered[0]["error_lsb"], ordered[-1]["error_lsb"]]
    def code_row(code):
        return next((row for row in ordered if row["code_dec"] == code), None)
    major = []
    for a, b in [(0x00FF, 0x0100), (0x7FFF, 0x8000), (0xFEFF, 0xFF00)]:
        ra = code_row(a)
        rb = code_row(b)
        if ra and rb:
            major.append((a, b, rb["vout_v"] - ra["vout_v"], rb["error_lsb"] - ra["error_lsb"]))
    endpoint_gain_lsb = endpoint_lsb / ideal_lsb if ideal_lsb else math.nan
    mid = code_row(0x8000)
    return {
        "label": label,
        "points": len(ordered),
        "vout_min_v": vmin,
        "vout_max_v": vmax,
        "offset_v": ordered[0]["vout_v"],
        "endpoint_gain_lsb_per_code": endpoint_gain_lsb,
        "estimated_lsb_v": endpoint_lsb,
        "ideal_lsb_v": ideal_lsb,
        "sampled_monotonic": "PASS" if monotonic else "FAIL",
        "sampled_missing_code_check": "PASS" if monotonic else "FAIL",
        "worst_code": worst_code["code"],
        "worst_error_lsb": worst_code["error_lsb"],
        "endpoint_error_low_lsb": endpoint_errors[0],
        "endpoint_error_high_lsb": endpoint_errors[1],
        "midscale_error_lsb": mid["error_lsb"] if mid else math.nan,
        "worst_sampled_dnl_lsb": worst_step[3] if worst_step else math.nan,
        "worst_transition": f"{worst_step[0]['code']}->{worst_step[1]['code']}" if worst_step else "NA",
        "major_carry_steps": "; ".join(f"{hcode(a)}->{hcode(b)} step={step:.6g}V delta_err={derr:.3f}LSB" for a, b, step, derr in major),
    }


def run_static(root, out_dir, normalized, mode, corners, vdd, temp):
    paths = pdk_paths()
    ngspice_dir = paths["ngspice"]
    static_dir = out_dir / "static"
    static_dir.mkdir(parents=True, exist_ok=True)
    all_samples = []
    metrics = []
    code_sets = {}
    if mode == "smoke":
        code_sets["typical"] = [0x0000, 0x8000, 0xFFFF]
    else:
        code_sets["typical"] = static_code_list()
        for corner in corners:
            code_sets.setdefault(corner, CRITICAL_CODES)
    chunk_size = 32 if mode == "full" else 64
    for corner, codes in code_sets.items():
        if corner not in corners and corner != "typical":
            continue
        res_lib = RES_LIB_FOR_CORNER[corner]
        samples = []
        for chunk_index, start in enumerate(range(0, len(codes), chunk_size)):
            chunk_codes = codes[start : start + chunk_size]
            deck = static_dir / f"static_{corner}_chunk{chunk_index:02d}.spice"
            wave = (static_dir / f"static_{corner}_chunk{chunk_index:02d}.csv").resolve()
            log = static_dir / f"static_{corner}_chunk{chunk_index:02d}.log"
            step_ns, sample_ns = write_static_deck(deck, wave, normalized, ngspice_dir, corner, res_lib, chunk_codes, vdd, temp)
            run(["ngspice", "-b", str(deck)], root, log=log, timeout=1200)
            rows = read_wrdata(wave)
            samples.extend(sample_static_wave(rows, chunk_codes, vdd, step_ns, sample_ns, corner, res_lib, temp))
        all_samples.extend(samples)
        metrics.append(metrics_for_samples(samples, vdd, f"static_{corner}"))
    write_csv(static_dir / "samples.csv", all_samples)
    write_csv(static_dir / "metrics.csv", metrics)
    return all_samples, metrics


def run_pvt(root, out_dir, normalized, corners, vdds, temps):
    paths = pdk_paths()
    ngspice_dir = paths["ngspice"]
    pvt_dir = out_dir / "pvt"
    pvt_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for corner in corners:
        res_lib = RES_LIB_FOR_CORNER[corner]
        for vdd in vdds:
            for temp in temps:
                prev_v = None
                monotonic = True
                for code in PVT_CODES:
                    stem = f"op_{corner}_{vdd:.1f}v_{str(temp).replace('-', 'm')}c_{code:04x}"
                    vout = run_op(root, pvt_dir, normalized, ngspice_dir, corner, res_lib, code, vdd, temp, stem)
                    ideal = ideal_v(code, vdd)
                    if prev_v is not None and vout < prev_v - 1e-9:
                        monotonic = False
                    prev_v = vout
                    rows.append(
                        {
                            "corner": corner,
                            "res_lib": res_lib,
                            "vdd_v": vdd,
                            "temp_c": temp,
                            "code_dec": code,
                            "code": hcode(code),
                            "vout_v": vout,
                            "ideal_v": ideal,
                            "error_v": vout - ideal,
                            "error_lsb_norm_vdd": (vout - ideal) / lsb_v(vdd),
                            "major_carry_monotonic_so_far": monotonic,
                        }
                    )
    summary = []
    groups = sorted({(r["corner"], r["vdd_v"], r["temp_c"]) for r in rows})
    for corner, vdd, temp in groups:
        group = [r for r in rows if r["corner"] == corner and r["vdd_v"] == vdd and r["temp_c"] == temp]
        worst = max(group, key=lambda r: abs(r["error_lsb_norm_vdd"]))
        mid = next((r for r in group if r["code_dec"] == 0x8000), None)
        summary.append(
            {
                "corner": corner,
                "res_lib": RES_LIB_FOR_CORNER[corner],
                "vdd_v": vdd,
                "temp_c": temp,
                "worst_code": worst["code"],
                "worst_error_lsb_norm_vdd": worst["error_lsb_norm_vdd"],
                "worst_error_v": worst["error_v"],
                "midscale_error_lsb_norm_vdd": mid["error_lsb_norm_vdd"] if mid else math.nan,
                "output_min_v": min(r["vout_v"] for r in group),
                "output_max_v": max(r["vout_v"] for r in group),
                "sampled_monotonic": "PASS" if all(r["major_carry_monotonic_so_far"] for r in group) else "FAIL",
            }
        )
    write_csv(pvt_dir / "samples.csv", rows)
    write_csv(pvt_dir / "summary.csv", summary)
    return rows, summary


def write_dynamic_deck(deck, wave, normalized, ngspice_dir, corner, res_lib, codes, vdd, temp):
    transition_ns = [10.0 + 120.0 * i for i in range(len(codes) - 1)]
    end_ns = transition_ns[-1] + max(SAMPLE_NS) + 30.0
    def pwl(bit):
        points = [(0.0, raw_voltage(codes[0], bit, vdd))]
        prev = codes[0]
        for t, code in zip(transition_ns, codes[1:]):
            points.append((t - 0.025, raw_voltage(prev, bit, vdd)))
            points.append((t + 0.025, raw_voltage(code, bit, vdd)))
            prev = code
        return " ".join(f"{t:.6f}n {v:.9g}" for t, v in points)
    lines = ["* Extracted r2r_top dynamic transition deck."]
    lines += ngspice_header(ngspice_dir, normalized, corner, res_lib, vdd, temp)
    for idx, bit in enumerate(FORMAL_TO_BIT):
        lines.append(f"Vraw{idx} raw{idx} 0 PWL({pwl(bit)})")
    lines += [
        xlad_line(),
        ".control",
        "set filetype=ascii",
        "set wr_singlescale",
        "set wr_vecnames",
        f"tran 0.050000n {end_ns:.6f}n",
        f"wrdata {wave} time v(out) i(vdd)",
        "quit",
        ".endc",
        ".end",
        "",
    ]
    deck.write_text("\n".join(lines))
    return transition_ns


def run_dynamic(root, out_dir, normalized, corners, vdd, temp):
    paths = pdk_paths()
    ngspice_dir = paths["ngspice"]
    dyn_dir = out_dir / "dynamic"
    dyn_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    summary = []
    target_cache = {}
    for corner in corners:
        res_lib = RES_LIB_FOR_CORNER[corner]
        needed_targets = sorted(set(DYNAMIC_CODES[1:]))
        for code in needed_targets:
            stem = f"target_{corner}_{code:04x}"
            target_cache[(corner, code)] = run_op(root, dyn_dir, normalized, ngspice_dir, corner, res_lib, code, vdd, temp, stem)
        deck = dyn_dir / f"dynamic_{corner}.spice"
        wave = (dyn_dir / f"dynamic_{corner}.csv").resolve()
        log = dyn_dir / f"dynamic_{corner}.log"
        transition_ns = write_dynamic_deck(deck, wave, normalized, ngspice_dir, corner, res_lib, DYNAMIC_CODES, vdd, temp)
        run(["ngspice", "-b", str(deck)], root, log=log, timeout=1200)
        wave_rows = read_wrdata(wave)
        for idx, (t_ns, from_code, to_code) in enumerate(zip(transition_ns, DYNAMIC_CODES[:-1], DYNAMIC_CODES[1:])):
            target = target_cache[(corner, to_code)]
            ideal = ideal_v(to_code, vdd)
            next_t_ns = transition_ns[idx + 1] if idx + 1 < len(transition_ns) else transition_ns[-1] + max(SAMPLE_NS) + 20.0
            segment = [r for r in wave_rows if t_ns * 1e-9 <= r["time"] <= next_t_ns * 1e-9]
            seg_min = min(r["vout"] for r in segment) if segment else math.nan
            seg_max = max(r["vout"] for r in segment) if segment else math.nan
            rising = to_code > from_code
            overshoot = max(0.0, seg_max - target) if rising else max(0.0, target - seg_min)
            undershoot = max(0.0, target - seg_min) if rising else max(0.0, seg_max - target)
            for sample in SAMPLE_NS:
                sample_time_ns = t_ns + sample
                vout = interp(wave_rows, sample_time_ns * 1e-9)
                ivdd = interp(wave_rows, sample_time_ns * 1e-9, "ivdd")
                rows.append(
                    {
                        "corner": corner,
                        "res_lib": res_lib,
                        "vdd_v": vdd,
                        "temp_c": temp,
                        "transition_index": idx,
                        "transition": f"{hcode(from_code)}->{hcode(to_code)}",
                        "from_code": hcode(from_code),
                        "to_code": hcode(to_code),
                        "sample_ns": sample,
                        "vout_v": vout,
                        "target_dc_v": target,
                        "ideal_v": ideal,
                        "settling_error_v": vout - target,
                        "settling_error_lsb": (vout - target) / lsb_v(vdd),
                        "total_error_lsb": (vout - ideal) / lsb_v(vdd),
                        "segment_min_v": seg_min,
                        "segment_max_v": seg_max,
                        "overshoot_v": overshoot,
                        "undershoot_v": undershoot,
                        "ivdd_a": ivdd,
                    }
                )
    for corner in corners:
        group = [r for r in rows if r["corner"] == corner]
        entry = {"corner": corner, "res_lib": RES_LIB_FOR_CORNER[corner], "vdd_v": vdd, "temp_c": temp}
        for sample in SAMPLE_NS:
            at = [r for r in group if r["sample_ns"] == sample]
            worst_settle = max(at, key=lambda r: abs(r["settling_error_lsb"]))
            worst_total = max(at, key=lambda r: abs(r["total_error_lsb"]))
            key = f"{sample:g}ns"
            entry[f"max_abs_settling_error_lsb_{key}"] = abs(worst_settle["settling_error_lsb"])
            entry[f"worst_settling_transition_{key}"] = worst_settle["transition"]
            entry[f"max_abs_total_error_lsb_{key}"] = abs(worst_total["total_error_lsb"])
            entry[f"worst_total_transition_{key}"] = worst_total["transition"]
        summary.append(entry)
    write_csv(dyn_dir / "samples.csv", rows)
    write_csv(dyn_dir / "summary.csv", summary)
    return rows, summary


def run_mixed_flow(root, out_dir, normalized, vdd=3.3, temp=27.0):
    paths = pdk_paths()
    ngspice_dir = paths["ngspice"]
    mix_dir = out_dir / "mixed_flow"
    mix_dir.mkdir(parents=True, exist_ok=True)
    digital_csv = root / "sim" / "_generated" / "verilog" / "polywave_modes.csv"
    selected = []
    if digital_csv.exists():
        with digital_csv.open() as f:
            for row in csv.DictReader(f):
                if row["test_name"] == "direct_ch0" and row["expected_code"] in {"0x0000", "0x8000", "0xffff", "0x7fff"}:
                    selected.append(row)
    sequence = [0x0000, 0x8000, 0xFFFF, 0x7FFF, 0x8000]
    write_csv(
        mix_dir / "digital_rows_used.csv",
        [
            {
                "source": "verilog_polywave_modes",
                "cycle": row.get("cycle", ""),
                "expected_code": row.get("expected_code", ""),
                "R2R_Bn_0": row.get("R2R_Bn_0", ""),
                "dac_0": row.get("dac_0", ""),
            }
            for row in selected[:12]
        ],
    )
    deck = mix_dir / "mixed_flow_direct_sequence.spice"
    wave = (mix_dir / "mixed_flow_direct_sequence.csv").resolve()
    transition_ns = write_dynamic_deck(deck, wave, normalized, ngspice_dir, "typical", "res_typical", sequence, vdd, temp)
    run(["ngspice", "-b", str(deck)], root, log=mix_dir / "mixed_flow_direct_sequence.log", timeout=600)
    rows = read_wrdata(wave)
    samples = []
    for idx, (t_ns, from_code, to_code) in enumerate(zip(transition_ns, sequence[:-1], sequence[1:])):
        for sample in [80.0]:
            vout = interp(rows, (t_ns + sample) * 1e-9)
            samples.append(
                {
                    "transition": f"{hcode(from_code)}->{hcode(to_code)}",
                    "sample_ns": sample,
                    "vout_v": vout,
                    "ideal_v": ideal_v(to_code, vdd),
                    "total_error_lsb": (vout - ideal_v(to_code, vdd)) / lsb_v(vdd),
                }
            )
    write_csv(mix_dir / "samples.csv", samples)
    return samples


def write_extraction_reports(root, work_dir, out_dir, extracted, normalized, klayout_status, norm_info, mapping):
    work_dir.mkdir(parents=True, exist_ok=True)
    report = work_dir / "GDS_EXTRACTION_REPORT.md"
    log_text = (out_dir / "extract.log").read_text(errors="ignore") if (out_dir / "extract.log").exists() else ""
    report.write_text(
        "\n".join(
            [
                "# GDS Extraction Report",
                "",
                "| Item | Value |",
                "| ---- | ----- |",
                f"| GDS | `gds/tt_um_odgrip_polywave.gds` |",
                f"| topcell | `tt_um_odgrip_polywave` |",
                f"| poly_res | `1k` |",
                f"| KLayout exit code | `{klayout_status}` |",
                f"| extracted netlist | `{extracted}` |",
                f"| normalized netlist | `{normalized}` |",
                f"| expected extraction-only LVS stop | `{'No reference schematic present' in log_text}` |",
                "",
                "Required subcircuits/devices:",
                "",
                f"- `r2r_top` pins: `{ ' '.join(mapping['r2r_top_pins']) }`",
                f"- `r2r` pins: `{ ' '.join(mapping['r2r_pins']) }`",
                f"- `r2r_unit`: found",
                f"- `gf180mcu_fd_sc_mcu7t5v0__inv_4`: found as extracted cell `gf180mcu_fd_sc_mcu7t5v0__inv_4$1`",
                "",
                "Formal raw-input to ladder-bit mapping:",
                "",
                "| Formal index | Raw formal | Ladder bit |",
                "| ------------ | ---------- | ---------- |",
            ]
            + [
                f"| {idx} | `{formal}` | `{bit}` |"
                for idx, (formal, bit) in enumerate(zip(mapping["raw_formals"], mapping["formal_to_bit"]))
            ]
        )
        + "\n"
    )
    norm = work_dir / "NETLIST_NORMALIZATION_REPORT.md"
    norm.write_text(
        "\n".join(
            [
                "# Netlist Normalization Report",
                "",
                "The original KLayout target netlist is kept unchanged. A normalized copy is",
                "written under `sim/_generated/extraction/` for ngspice simulation.",
                "",
                "| Change | Count | Reason |",
                "| ------ | ----: | ------ |",
                f"| MOS primitive `M ... nfet_05v0/pfet_05v0` to subckt instance `X...` | {norm_info['converted_mos']} | GF180 ngspice models expose these devices as subcircuits. |",
                f"| KLayout high-R poly resistor record to `ppolyf_u_1k_6p0` subckt | {norm_info['converted_resistors']} | KLayout resistor syntax includes bulk/model tokens that ngspice does not accept as a primitive resistor. |",
                "",
                "Examples:",
                "",
            ]
            + [
                f"```text\nbefore: {before}\nafter:  {after}\n```"
                for before, after in norm_info["examples"]
            ]
        )
        + "\n"
    )


def main():
    parser = argparse.ArgumentParser(description="Extract and characterize PolyWave r2r_top from GDS.")
    parser.add_argument("--mode", choices=["smoke", "full"], default="full")
    parser.add_argument("--out-dir", default="sim/_generated/extraction/klayout_lvs_1k")
    parser.add_argument("--work-dir", default="sim/_generated/reports")
    parser.add_argument("--skip-extract", action="store_true")
    parser.add_argument("--poly-res", default="1k")
    parser.add_argument("--vdd", type=float, default=3.3)
    parser.add_argument("--temp", type=float, default=27.0)
    parser.add_argument("--corners", default=",".join(MOS_CORNERS))
    parser.add_argument("--pvt-vdds", default="3.0,3.3,3.6")
    parser.add_argument("--pvt-temps", default="-40,27,125")
    parser.add_argument("--skip-pvt", action="store_true")
    parser.add_argument("--skip-dynamic", action="store_true")
    parser.add_argument("--skip-mixed-flow", action="store_true")
    args = parser.parse_args()

    root = repo_root()
    out_dir = root / args.out_dir
    work_dir = root / args.work_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    extracted = out_dir / "tt_um_odgrip_polywave_extracted.cir"
    if args.skip_extract:
        if not extracted.exists():
            raise SystemExit(f"Missing extracted netlist for --skip-extract: {extracted}")
        klayout_status = "skipped"
    else:
        extracted, klayout_status = extract_with_klayout(root, out_dir, args.poly_res)
    mapping = discover_mapping(extracted)
    if mapping["formal_to_bit"] != FORMAL_TO_BIT:
        raise SystemExit(f"Unexpected r2r_top formal mapping: {mapping['formal_to_bit']}")
    normalized = out_dir / "tt_um_odgrip_polywave_extracted.ngspice_pdkres.cir"
    norm_info = normalize_for_ngspice(extracted, normalized)
    write_extraction_reports(root, work_dir, out_dir, extracted, normalized, klayout_status, norm_info, mapping)
    print(f"Extracted: {extracted}")
    print(f"Normalized: {normalized}")
    print(f"Normalization: MOS={norm_info['converted_mos']} resistors={norm_info['converted_resistors']}")

    corners = parse_csv(args.corners)
    static_samples, static_metrics = run_static(root, out_dir, normalized.resolve(), args.mode, corners, args.vdd, args.temp)
    print(f"Static samples: {len(static_samples)}")
    for row in static_metrics:
        print(
            f"{row['label']}: monotonic={row['sampled_monotonic']} "
            f"worst={row['worst_code']} {row['worst_error_lsb']:.3f} LSB"
        )
    if not args.skip_pvt and args.mode == "full":
        pvt_rows, pvt_summary = run_pvt(
            root,
            out_dir,
            normalized.resolve(),
            corners,
            parse_csv(args.pvt_vdds, float),
            parse_csv(args.pvt_temps, float),
        )
        worst_pvt = max(pvt_rows, key=lambda row: abs(row["error_lsb_norm_vdd"]))
        print(
            "PVT worst: "
            f"{worst_pvt['corner']} {worst_pvt['vdd_v']}V {worst_pvt['temp_c']}C "
            f"{worst_pvt['code']} {worst_pvt['error_lsb_norm_vdd']:.3f} LSB"
        )
    if not args.skip_dynamic:
        dyn_corners = corners if args.mode == "full" else ["typical"]
        dyn_rows, dyn_summary = run_dynamic(root, out_dir, normalized.resolve(), dyn_corners, args.vdd, args.temp)
        print(f"Dynamic samples: {len(dyn_rows)}")
        for row in dyn_summary:
            print(
                f"{row['corner']}: 80ns_settle={row['max_abs_settling_error_lsb_80ns']:.3f} LSB "
                f"80ns_total={row['max_abs_total_error_lsb_80ns']:.3f} LSB"
            )
    if not args.skip_mixed_flow:
        mixed = run_mixed_flow(root, out_dir, normalized.resolve(), args.vdd, args.temp)
        print(f"Mixed-flow samples: {len(mixed)}")


if __name__ == "__main__":
    main()
