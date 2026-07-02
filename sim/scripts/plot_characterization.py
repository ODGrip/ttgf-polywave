#!/usr/bin/env python3
import csv
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
GEN = ROOT / "sim" / "_generated"
FIG = GEN / "figures"
DOC_FIG = ROOT / "docs" / "figures"
EXTRACT = GEN / "extraction" / "klayout_lvs_1k"
COLORS = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#17becf"]


def read_csv(path):
    with Path(path).open() as f:
        return list(csv.DictReader(f))


def fnum(value):
    try:
        return float(value)
    except Exception:
        return math.nan


def ensure_dirs():
    FIG.mkdir(parents=True, exist_ok=True)


def esc(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def write_svg(path, width, height, body):
    Path(path).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">\n'
        '<rect width="100%" height="100%" fill="#ffffff"/>\n'
        + body
        + "\n</svg>\n"
    )


def plot_lines(path, title, xlabel, ylabel, series, width=920, height=520, y_zero=False):
    margin = dict(left=86, right=28, top=58, bottom=70)
    xs = [x for _, _, pts in series for x, _ in pts if math.isfinite(x)]
    ys = [y for _, _, pts in series for _, y in pts if math.isfinite(y)]
    if not xs or not ys:
        return
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    if y_zero:
        ymin = min(ymin, 0.0)
        ymax = max(ymax, 0.0)
    if xmax == xmin:
        xmax += 1
    if ymax == ymin:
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

    body = []
    body.append(f'<text x="{width/2:.1f}" y="30" text-anchor="middle" font-family="sans-serif" font-size="22" font-weight="700">{esc(title)}</text>')
    body.append(f'<line x1="{margin["left"]}" y1="{margin["top"]+ph}" x2="{margin["left"]+pw}" y2="{margin["top"]+ph}" stroke="#30363d"/>')
    body.append(f'<line x1="{margin["left"]}" y1="{margin["top"]}" x2="{margin["left"]}" y2="{margin["top"]+ph}" stroke="#30363d"/>')
    for i in range(6):
        x = margin["left"] + i * pw / 5
        val = xmin + i * (xmax - xmin) / 5
        body.append(f'<line x1="{x:.1f}" y1="{margin["top"]+ph}" x2="{x:.1f}" y2="{margin["top"]+ph+5}" stroke="#30363d"/>')
        body.append(f'<text x="{x:.1f}" y="{margin["top"]+ph+22}" text-anchor="middle" font-family="sans-serif" font-size="11">{val:.0f}</text>')
    for i in range(6):
        y = margin["top"] + i * ph / 5
        val = ymax - i * (ymax - ymin) / 5
        body.append(f'<line x1="{margin["left"]-5}" y1="{y:.1f}" x2="{margin["left"]}" y2="{y:.1f}" stroke="#30363d"/>')
        body.append(f'<text x="{margin["left"]-10}" y="{y+4:.1f}" text-anchor="end" font-family="sans-serif" font-size="11">{val:.3g}</text>')
    if ymin < 0 < ymax:
        y0 = sy(0)
        body.append(f'<line x1="{margin["left"]}" y1="{y0:.1f}" x2="{margin["left"]+pw}" y2="{y0:.1f}" stroke="#8c959f" stroke-dasharray="4 4"/>')
    for idx, (label, color, pts) in enumerate(series):
        coords = " ".join(f"{sx(x):.2f},{sy(y):.2f}" for x, y in pts if math.isfinite(x) and math.isfinite(y))
        body.append(f'<polyline fill="none" stroke="{color}" stroke-width="2" points="{coords}"/>')
        lx = margin["left"] + 12 + idx * 145
        body.append(f'<rect x="{lx}" y="{height-32}" width="16" height="4" fill="{color}"/>')
        body.append(f'<text x="{lx+22}" y="{height-27}" font-family="sans-serif" font-size="12">{esc(label)}</text>')
    body.append(f'<text x="{width/2:.1f}" y="{height-18}" text-anchor="middle" font-family="sans-serif" font-size="13">{esc(xlabel)}</text>')
    body.append(f'<text transform="translate(18 {height/2:.1f}) rotate(-90)" text-anchor="middle" font-family="sans-serif" font-size="13">{esc(ylabel)}</text>')
    write_svg(path, width, height, "\n".join(body))


def plot_bars(path, title, ylabel, bars, width=880, height=500):
    margin = dict(left=90, right=30, top=60, bottom=80)
    vals = [v for _, v, _ in bars]
    ymin = min(0, min(vals))
    ymax = max(0, max(vals))
    if ymin == ymax:
        ymax += 1
    pad = (ymax - ymin) * 0.12
    ymin -= pad
    ymax += pad
    pw = width - margin["left"] - margin["right"]
    ph = height - margin["top"] - margin["bottom"]

    def sy(y):
        return margin["top"] + (ymax - y) * ph / (ymax - ymin)

    body = [f'<text x="{width/2:.1f}" y="30" text-anchor="middle" font-family="sans-serif" font-size="22" font-weight="700">{esc(title)}</text>']
    y0 = sy(0)
    body.append(f'<line x1="{margin["left"]}" y1="{y0:.1f}" x2="{margin["left"]+pw}" y2="{y0:.1f}" stroke="#30363d"/>')
    body.append(f'<line x1="{margin["left"]}" y1="{margin["top"]}" x2="{margin["left"]}" y2="{margin["top"]+ph}" stroke="#30363d"/>')
    bw = pw / max(1, len(bars)) * 0.65
    for idx, (label, val, color) in enumerate(bars):
        cx = margin["left"] + (idx + 0.5) * pw / len(bars)
        y = sy(val)
        top = min(y, y0)
        h = abs(y0 - y)
        body.append(f'<rect x="{cx-bw/2:.1f}" y="{top:.1f}" width="{bw:.1f}" height="{h:.1f}" fill="{color}"/>')
        body.append(f'<text x="{cx:.1f}" y="{height-50}" text-anchor="middle" font-family="sans-serif" font-size="12">{esc(label)}</text>')
        body.append(f'<text x="{cx:.1f}" y="{top-6:.1f}" text-anchor="middle" font-family="sans-serif" font-size="11">{val:.3g}</text>')
    body.append(f'<text transform="translate(20 {height/2:.1f}) rotate(-90)" text-anchor="middle" font-family="sans-serif" font-size="13">{esc(ylabel)}</text>')
    write_svg(path, width, height, "\n".join(body))


def plot_heatmap(path, title, rows, cols, values, width=940, height=540):
    margin = dict(left=150, right=30, top=70, bottom=70)
    cw = (width - margin["left"] - margin["right"]) / len(cols)
    ch = (height - margin["top"] - margin["bottom"]) / len(rows)
    vals = [abs(v) for v in values.values() if math.isfinite(v)]
    vmax = max(vals) if vals else 1
    body = [f'<text x="{width/2:.1f}" y="32" text-anchor="middle" font-family="sans-serif" font-size="22" font-weight="700">{esc(title)}</text>']
    for r, row in enumerate(rows):
        y = margin["top"] + r * ch
        body.append(f'<text x="{margin["left"]-8}" y="{y+ch/2+4:.1f}" text-anchor="end" font-family="sans-serif" font-size="12">{esc(row)}</text>')
        for c, col in enumerate(cols):
            x = margin["left"] + c * cw
            v = values.get((row, col), math.nan)
            intensity = 0 if not math.isfinite(v) else min(1, abs(v) / vmax)
            red = int(255)
            green = int(245 - 150 * intensity)
            blue = int(230 - 190 * intensity)
            body.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{cw:.1f}" height="{ch:.1f}" fill="rgb({red},{green},{blue})" stroke="#ffffff"/>')
            body.append(f'<text x="{x+cw/2:.1f}" y="{y+ch/2+4:.1f}" text-anchor="middle" font-family="sans-serif" font-size="11">{v:.1f}</text>')
    for c, col in enumerate(cols):
        x = margin["left"] + c * cw
        body.append(f'<text x="{x+cw/2:.1f}" y="{height-35}" text-anchor="middle" font-family="sans-serif" font-size="12">{esc(col)}</text>')
    write_svg(path, width, height, "\n".join(body))


def main():
    ensure_dirs()
    outputs = []

    digital = read_csv(GEN / "verilog" / "polywave_modes.csv")
    direct = [r for r in digital if r["test_name"] == "direct_ch0" and r["pass_fail"] == "PASS"]
    gen = [r for r in digital if r["test_name"].startswith("generated_")]
    freeze = [r for r in digital if r["test_name"] == "freeze_window"]
    outputs.append(FIG / "digital_direct_write.svg")
    plot_lines(outputs[-1], "Direct DAC writes, channel 0", "sample", "effective code", [("dac_0", COLORS[0], [(i, int(r["dac_0"], 16)) for i, r in enumerate(direct)])])
    outputs.append(FIG / "digital_generated_mode_overview.svg")
    plot_lines(outputs[-1], "Generated mode sampled DACs", "sample", "effective code", [
        ("dac_0", COLORS[0], [(i, int(r["dac_0"], 16)) for i, r in enumerate(gen[:120])]),
        ("dac_1", COLORS[1], [(i, int(r["dac_1"], 16)) for i, r in enumerate(gen[:120])]),
        ("dac_2", COLORS[2], [(i, int(r["dac_2"], 16)) for i, r in enumerate(gen[:120])]),
        ("dac_3", COLORS[3], [(i, int(r["dac_3"], 16)) for i, r in enumerate(gen[:120])]),
    ])
    outputs.append(FIG / "digital_freeze_behavior.svg")
    plot_lines(outputs[-1], "Freeze-window sampled outputs", "sample", "effective code", [
        ("dac_0", COLORS[0], [(i, int(r["dac_0"], 16)) for i, r in enumerate(freeze)]),
        ("dac_2", COLORS[2], [(i, int(r["dac_2"], 16)) for i, r in enumerate(freeze)]),
    ])
    outputs.append(FIG / "digital_raw_polarity.svg")
    plot_lines(outputs[-1], "Raw active-low bus vs effective code", "sample", "code", [
        ("effective dac_0", COLORS[0], [(i, int(r["dac_0"], 16)) for i, r in enumerate(direct[:25])]),
        ("raw R2R_Bn_0", COLORS[1], [(i, int(r["R2R_Bn_0"], 16)) for i, r in enumerate(direct[:25])]),
    ])

    static = read_csv(EXTRACT / "static" / "samples.csv")
    static_typ = sorted([r for r in static if r["corner"] == "typical"], key=lambda r: int(r["code_dec"]))
    outputs.append(FIG / "static_transfer_extracted_vs_ideal.svg")
    plot_lines(outputs[-1], "Extracted static transfer vs ideal", "code", "Vout (V)", [
        ("extracted typical", COLORS[0], [(int(r["code_dec"]), fnum(r["vout_v"])) for r in static_typ]),
        ("ideal", COLORS[1], [(int(r["code_dec"]), fnum(r["ideal_v"])) for r in static_typ]),
    ])
    outputs.append(FIG / "static_error_lsb.svg")
    plot_lines(outputs[-1], "Static error vs ideal", "code", "error (LSB)", [("typical", COLORS[1], [(int(r["code_dec"]), fnum(r["error_lsb"])) for r in static_typ])], y_zero=True)
    outputs.append(FIG / "static_zoom_00ff_0100.svg")
    zoom = [r for r in static_typ if 0x00E0 <= int(r["code_dec"]) <= 0x0120]
    plot_lines(outputs[-1], "Zoom around 0x00ff/0x0100", "code", "Vout (V)", [
        ("extracted", COLORS[0], [(int(r["code_dec"]), fnum(r["vout_v"])) for r in zoom]),
        ("ideal", COLORS[1], [(int(r["code_dec"]), fnum(r["ideal_v"])) for r in zoom]),
    ])
    outputs.append(FIG / "static_zoom_7fff_8000.svg")
    zoom = [r for r in static_typ if 0x7E00 <= int(r["code_dec"]) <= 0x8200]
    plot_lines(outputs[-1], "Zoom around 0x7fff/0x8000", "code", "Vout (V)", [
        ("extracted", COLORS[0], [(int(r["code_dec"]), fnum(r["vout_v"])) for r in zoom]),
        ("ideal", COLORS[1], [(int(r["code_dec"]), fnum(r["ideal_v"])) for r in zoom]),
    ])
    steps = []
    for a, b in zip(static_typ, static_typ[1:]):
        dc = int(b["code_dec"]) - int(a["code_dec"])
        if dc:
            dnl = (fnum(b["vout_v"]) - fnum(a["vout_v"])) / (3.3 / 65536.0 * dc) - 1.0
            steps.append((int(b["code_dec"]), dnl))
    outputs.append(FIG / "static_sampled_dnl.svg")
    plot_lines(outputs[-1], "Sampled DNL/step error", "code", "DNL (LSB)", [("sampled DNL", COLORS[4], steps)], y_zero=True)

    metrics = read_csv(EXTRACT / "static" / "metrics.csv")
    bars = [(r["label"].replace("static_", ""), fnum(r["worst_error_lsb"]), COLORS[i % len(COLORS)]) for i, r in enumerate(metrics)]
    outputs.append(FIG / "corner_worst_error_bar.svg")
    plot_bars(outputs[-1], "Worst static error by corner", "error (LSB)", bars)
    outputs.append(FIG / "corner_transfer_overlay.svg")
    series = []
    for i, corner in enumerate(["typical", "ff", "ss", "fs", "sf"]):
        rows = sorted([r for r in static if r["corner"] == corner], key=lambda r: int(r["code_dec"]))
        series.append((corner, COLORS[i], [(int(r["code_dec"]), fnum(r["vout_v"])) for r in rows]))
    plot_lines(outputs[-1], "Corner transfer overlay", "code", "Vout (V)", series)

    pvt = read_csv(EXTRACT / "pvt" / "summary.csv")
    rows = [f"{r['corner']} {float(r['vdd_v']):.1f}V" for r in pvt if float(r["temp_c"]) == -40.0]
    rows = list(dict.fromkeys(rows))
    cols = ["-40C", "27C", "125C"]
    values = {}
    for r in pvt:
        row = f"{r['corner']} {float(r['vdd_v']):.1f}V"
        col = f"{float(r['temp_c']):.0f}C"
        values[(row, col)] = fnum(r["midscale_error_lsb_norm_vdd"])
    outputs.append(FIG / "pvt_midscale_error_heatmap.svg")
    plot_heatmap(outputs[-1], "PVT midscale error (LSB normalized to VDD)", rows, cols, values)
    worst_bars = []
    for i, corner in enumerate(["typical", "ff", "ss", "fs", "sf"]):
        group = [r for r in pvt if r["corner"] == corner]
        worst = max(group, key=lambda r: abs(fnum(r["worst_error_lsb_norm_vdd"])))
        worst_bars.append((corner, fnum(worst["worst_error_lsb_norm_vdd"]), COLORS[i]))
    outputs.append(FIG / "pvt_worst_error_bar.svg")
    plot_bars(outputs[-1], "Worst PVT error by MOS corner", "error (LSB)", worst_bars)

    dyn_summary = read_csv(EXTRACT / "dynamic" / "summary.csv")
    outputs.append(FIG / "dynamic_80ns_settling_bar.svg")
    plot_bars(outputs[-1], "80 ns settling error vs extracted target", "settling error (LSB)", [
        (r["corner"], fnum(r["max_abs_settling_error_lsb_80ns"]), COLORS[i % len(COLORS)])
        for i, r in enumerate(dyn_summary)
    ])
    dyn = read_csv(EXTRACT / "dynamic" / "samples.csv")
    typical_dyn = [r for r in dyn if r["corner"] == "typical" and r["transition"] in {"0x0000->0xffff", "0x7fff->0x8000"}]
    outputs.append(FIG / "dynamic_settling_error_samples.svg")
    series = []
    for i, tr in enumerate(["0x0000->0xffff", "0x7fff->0x8000"]):
        rows2 = [r for r in typical_dyn if r["transition"] == tr]
        series.append((tr, COLORS[i], [(fnum(r["sample_ns"]), fnum(r["settling_error_lsb"])) for r in rows2]))
    plot_lines(outputs[-1], "Dynamic settling samples, typical", "time after transition (ns)", "settling error (LSB)", series, y_zero=True)

    mixed = read_csv(EXTRACT / "mixed_flow" / "samples.csv")
    outputs.append(FIG / "mixed_flow_direct_sequence.svg")
    plot_bars(outputs[-1], "Mixed-flow direct sequence total error", "error (LSB)", [
        (r["transition"], fnum(r["total_error_lsb"]), COLORS[i % len(COLORS)])
        for i, r in enumerate(mixed)
    ], width=980)

    print(f"Generated {len(outputs)} figures")
    for path in outputs:
        print(path)


if __name__ == "__main__":
    main()
