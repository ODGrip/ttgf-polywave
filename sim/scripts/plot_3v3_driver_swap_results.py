#!/usr/bin/env python3
import argparse
import csv
import math
import subprocess
from pathlib import Path


SERIES = [
    ("baseline_5v_inv4", "baseline_5v_inv4.csv", "#30363d"),
    ("inv_6_x1", "driver_swap_static_samples_gf180mcu_as_sc_mcu7t3v3__inv_6_x1.csv", "#1f77b4"),
    ("inv_6_x64", "driver_swap_static_samples_gf180mcu_as_sc_mcu7t3v3__inv_6_x64.csv", "#d62728"),
]


def read_rows(path):
    with Path(path).open() as f:
        return list(csv.DictReader(f))


def points(path):
    rows = []
    for row in read_rows(path):
        rows.append((int(row["code_dec"]), float(row["error_lsb"])))
    return rows


def nice_range(values, include_zero=True):
    vals = list(values)
    if include_zero:
        vals.extend([0.0])
    lo = min(vals)
    hi = max(vals)
    if lo == hi:
        lo -= 1.0
        hi += 1.0
    pad = (hi - lo) * 0.08
    return lo - pad, hi + pad


def line_plot(path, title, series, ylabel):
    width, height = 1040, 560
    margin = {"left": 92, "right": 34, "top": 60, "bottom": 74}
    all_x = [x for _, pts, _ in series for x, _ in pts]
    all_y = [y for _, pts, _ in series for _, y in pts if math.isfinite(y)]
    xmin, xmax = min(all_x), max(all_x)
    ymin, ymax = nice_range(all_y)
    pw = width - margin["left"] - margin["right"]
    ph = height - margin["top"] - margin["bottom"]

    def sx(x):
        return margin["left"] + (x - xmin) * pw / (xmax - xmin)

    def sy(y):
        return margin["top"] + (ymax - y) * ph / (ymax - ymin)

    body = [
        '<rect width="100%" height="100%" fill="#fff"/>',
        f'<text x="{width/2}" y="34" text-anchor="middle" font-family="sans-serif" font-size="21" font-weight="700">{title}</text>',
        f'<line x1="{margin["left"]}" y1="{margin["top"]+ph}" x2="{margin["left"]+pw}" y2="{margin["top"]+ph}" stroke="#30363d"/>',
        f'<line x1="{margin["left"]}" y1="{margin["top"]}" x2="{margin["left"]}" y2="{margin["top"]+ph}" stroke="#30363d"/>',
        f'<text x="{width/2}" y="{height-20}" text-anchor="middle" font-family="sans-serif" font-size="13">DAC code</text>',
        f'<text x="20" y="{height/2}" transform="rotate(-90 20 {height/2})" text-anchor="middle" font-family="sans-serif" font-size="13">{ylabel}</text>',
    ]
    zero_y = sy(0.0)
    if margin["top"] <= zero_y <= margin["top"] + ph:
        body.append(f'<line x1="{margin["left"]}" y1="{zero_y:.1f}" x2="{margin["left"]+pw}" y2="{zero_y:.1f}" stroke="#9aa4ad" stroke-dasharray="4 4"/>')
    for i in range(5):
        frac = i / 4
        x = xmin + frac * (xmax - xmin)
        body.append(f'<text x="{sx(x):.1f}" y="{height-48}" text-anchor="middle" font-family="sans-serif" font-size="11">0x{int(round(x)):04x}</text>')
    for i in range(6):
        y = ymin + i * (ymax - ymin) / 5
        yy = sy(y)
        body.append(f'<line x1="{margin["left"]-4}" y1="{yy:.1f}" x2="{margin["left"]}" y2="{yy:.1f}" stroke="#30363d"/>')
        body.append(f'<text x="{margin["left"]-9}" y="{yy+4:.1f}" text-anchor="end" font-family="sans-serif" font-size="11">{y:.1f}</text>')
    for idx, (label, pts, color) in enumerate(series):
        poly = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in pts if math.isfinite(y))
        body.append(f'<polyline points="{poly}" fill="none" stroke="{color}" stroke-width="2.0"/>')
        body.append(f'<rect x="{margin["left"]+18}" y="{margin["top"]+18+idx*19}" width="14" height="3" fill="{color}"/>')
        body.append(f'<text x="{margin["left"]+40}" y="{margin["top"]+23+idx*19}" font-family="sans-serif" font-size="12">{label}</text>')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">\n' + "\n".join(body) + "\n</svg>\n")


def convert_svg(svg):
    converter = subprocess.run(["bash", "-lc", "command -v rsvg-convert"], stdout=subprocess.PIPE, text=True, check=False)
    if converter.returncode != 0:
        return False
    subprocess.run(["rsvg-convert", str(svg), "-o", str(Path(svg).with_suffix(".png"))], check=True)
    return True


def main():
    parser = argparse.ArgumentParser(description="Post-process 3.3V driver swap plots.")
    parser.add_argument("--work-dir", default="_codex_polywave_3v3_driver_swap")
    args = parser.parse_args()
    work = Path(args.work_dir)
    data = work / "data"
    plots = work / "plots"

    overlay = []
    for label, filename, color in SERIES:
        csv_path = data / filename
        if csv_path.exists():
            overlay.append((label, points(csv_path), color))
    if overlay:
        line_plot(plots / "driver_swap_error_overlay.svg", "Static error overlay", overlay, "Error (LSB)")
    baseline = data / "baseline_5v_inv4.csv"
    if baseline.exists():
        line_plot(plots / "baseline_5v_inv4_error.svg", "Baseline 5V driver static error", [("baseline_5v_inv4", points(baseline), "#30363d")], "Error (LSB)")
    for svg in plots.glob("*.svg"):
        convert_svg(svg)


if __name__ == "__main__":
    main()
