#!/usr/bin/env python3
import argparse
import math
import os
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw


PALETTE = [
    (55, 126, 184, 92),
    (228, 26, 28, 92),
    (77, 175, 74, 92),
    (152, 78, 163, 92),
    (255, 127, 0, 92),
    (166, 86, 40, 92),
    (247, 129, 191, 92),
    (153, 153, 153, 92),
    (27, 158, 119, 92),
    (217, 95, 2, 92),
    (117, 112, 179, 92),
]


def repo_root():
    return Path(__file__).resolve().parents[2]


def run(cmd, cwd):
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise SystemExit(proc.stdout)
    return proc.stdout


def write_klayout_dump_script(path, gds, out):
    # KLayout renders text labels by default in screenshots. This dumper ignores
    # text shapes and emits only boxes, polygons, and paths for raster rendering.
    path.write_text(
        f"""
ly = RBA::Layout.new
ly.read("{gds}")
top = ly.top_cell
begin
  top.flatten(true)
rescue
  begin
    top.flatten(-1, true)
  rescue => e
    STDERR.puts("flatten failed: #{{e}}")
  end
end

File.open("{out}", "w") do |f|
  f.puts("DBU #{{ly.dbu}}")
  bb = top.bbox
  f.puts("BBOX #{{bb.left}} #{{bb.bottom}} #{{bb.right}} #{{bb.top}}")
  ly.layer_indices.each do |li|
    info = ly.get_info(li)
    top.shapes(li).each do |s|
      next if s.is_text?
      pts = nil
      if s.is_box?
        b = s.box
        pts = [[b.left, b.bottom], [b.right, b.bottom], [b.right, b.top], [b.left, b.top]]
      elsif s.is_polygon?
        p = s.polygon
        pts = p.each_point_hull.map {{ |pt| [pt.x, pt.y] }}
      elsif s.is_path?
        p = s.path.polygon
        pts = p.each_point_hull.map {{ |pt| [pt.x, pt.y] }}
      end
      next if pts.nil? || pts.length < 3
      coord = pts.map {{ |pt| "#{{pt[0]}},#{{pt[1]}}" }}.join(" ")
      f.puts("P #{{info.layer}} #{{info.datatype}} #{{coord}}")
    end
  end
end
""".lstrip()
    )


def dump_shapes(args, work):
    dump = work / "gds_polygons_no_text.txt"
    script = work / "dump_gds_polygons_no_text.rb"
    write_klayout_dump_script(script, Path(args.gds).resolve(), dump.resolve())
    if args.distrobox:
        cmd = [
            "distrobox",
            "enter",
            args.distrobox,
            "--",
            "bash",
            "-lc",
            f"cd {repo_root()} && klayout -b -r {script.resolve()}",
        ]
    else:
        cmd = ["klayout", "-b", "-r", str(script.resolve())]
    run(cmd, repo_root())
    return dump


def parse_dump(path):
    dbu = None
    bbox = None
    polys = []
    with path.open() as f:
        for line in f:
            parts = line.strip().split()
            if not parts:
                continue
            if parts[0] == "DBU":
                dbu = float(parts[1])
            elif parts[0] == "BBOX":
                bbox = tuple(int(v) for v in parts[1:5])
            elif parts[0] == "P":
                layer = int(parts[1])
                datatype = int(parts[2])
                pts = []
                for item in parts[3:]:
                    x, y = item.split(",")
                    pts.append((int(x), int(y)))
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                polys.append(
                    {
                        "layer": layer,
                        "datatype": datatype,
                        "points": pts,
                        "bbox": (min(xs), min(ys), max(xs), max(ys)),
                    }
                )
    if dbu is None or bbox is None:
        raise SystemExit("Invalid KLayout polygon dump")
    return dbu, bbox, polys


def merge_bbox(a, b):
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def expand_bbox(b, margin):
    return (b[0] - margin, b[1] - margin, b[2] + margin, b[3] + margin)


def clamp_bbox(b, limit):
    return (max(b[0], limit[0]), max(b[1], limit[1]), min(b[2], limit[2]), min(b[3], limit[3]))


def intersects(a, b):
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


def bbox_area(b):
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def layer_bbox(polys, layer, datatype=None):
    boxes = [p["bbox"] for p in polys if p["layer"] == layer and (datatype is None or p["datatype"] == datatype)]
    if not boxes:
        return None
    b = boxes[0]
    for item in boxes[1:]:
        b = merge_bbox(b, item)
    return b


def cluster_layer(polys, layer, datatype, merge_margin):
    boxes = [p["bbox"] for p in polys if p["layer"] == layer and p["datatype"] == datatype]
    clusters = []
    for box in boxes:
        eb = expand_bbox(box, merge_margin)
        merged = False
        for idx, cluster in enumerate(clusters):
            if intersects(eb, expand_bbox(cluster, merge_margin)):
                clusters[idx] = merge_bbox(cluster, box)
                merged = True
                break
        if not merged:
            clusters.append(box)
    changed = True
    while changed:
        changed = False
        out = []
        for box in clusters:
            placed = False
            for idx, cluster in enumerate(out):
                if intersects(expand_bbox(box, merge_margin), expand_bbox(cluster, merge_margin)):
                    out[idx] = merge_bbox(cluster, box)
                    placed = True
                    changed = True
                    break
            if not placed:
                out.append(box)
        clusters = out
    return sorted(clusters, key=bbox_area, reverse=True)


def color_for(layer, datatype):
    idx = abs(layer * 31 + datatype * 7) % len(PALETTE)
    return PALETTE[idx]


def render(path, polys, crop, width=1600):
    cw = crop[2] - crop[0]
    ch = crop[3] - crop[1]
    height = max(320, int(round(width * ch / cw)))
    height = min(height, 1800)
    scale = min(width / cw, height / ch)
    out_w = max(320, int(round(cw * scale)))
    out_h = max(320, int(round(ch * scale)))
    img = Image.new("RGBA", (out_w, out_h), (255, 255, 255, 255))

    def map_pt(pt):
        x = int(round((pt[0] - crop[0]) * scale))
        y = int(round((crop[3] - pt[1]) * scale))
        return x, y

    overlays = {}
    for poly in sorted(polys, key=lambda p: (p["layer"], p["datatype"])):
        if not intersects(poly["bbox"], crop):
            continue
        pts = [map_pt(p) for p in poly["points"]]
        if len(set(pts)) < 3:
            continue
        fill = color_for(poly["layer"], poly["datatype"])
        if fill not in overlays:
            overlay = Image.new("RGBA", img.size, (255, 255, 255, 0))
            overlays[fill] = (overlay, ImageDraw.Draw(overlay))
        draw = overlays[fill][1]
        draw.polygon(pts, fill=fill)
    for overlay, _draw in overlays.values():
        img = Image.alpha_composite(img, overlay)

    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, out_w - 1, out_h - 1], outline=(70, 70, 70, 255), width=2)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(path)


def write_manifest(path, dbu, top_bbox, resistor_bbox, channel_bbox, polys):
    layers = {}
    for poly in polys:
        key = (poly["layer"], poly["datatype"])
        layers.setdefault(key, 0)
        layers[key] += 1
    lines = [
        "# Layout Figure Manifest",
        "",
        "All figures were rendered from GDS polygons only. GDS text objects were",
        "explicitly ignored, so pin/name labels are not present in the images.",
        "",
        f"- DBU: `{dbu}` um",
        f"- top bbox dbu: `{top_bbox}`",
        f"- resistor marker bbox dbu: `{resistor_bbox}`",
        f"- selected channel/detail bbox dbu: `{channel_bbox}`",
        "",
        "Top layer/datatype polygon counts:",
        "",
        "| Layer | Datatype | Polygons |",
        "| ----: | -------: | -------: |",
    ]
    for (layer, datatype), count in sorted(layers.items(), key=lambda item: item[1], reverse=True)[:24]:
        lines.append(f"| {layer} | {datatype} | {count} |")
    path.write_text("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description="Render PolyWave GDS layout documentation figures without text labels.")
    parser.add_argument("--gds", default="gds/tt_um_odgrip_polywave.gds")
    parser.add_argument("--out-dir", default="docs/figures")
    parser.add_argument("--work-dir", default="sim/_generated/layout_figures")
    parser.add_argument("--distrobox", default="ubuntu_gf180_v1")
    args = parser.parse_args()

    work = Path(args.work_dir)
    work.mkdir(parents=True, exist_ok=True)
    dump = dump_shapes(args, work)
    dbu, top_bbox, polys = parse_dump(dump)

    resistor_bbox = layer_bbox(polys, 62, 0)
    if resistor_bbox is None:
        resistor_bbox = top_bbox
    resistor_margin = int(round(18.0 / dbu))
    resistor_crop = clamp_bbox(expand_bbox(resistor_bbox, resistor_margin), top_bbox)

    clusters = cluster_layer(polys, 62, 0, int(round(6.0 / dbu)))
    if clusters:
        channel_bbox = clusters[0]
    else:
        channel_bbox = resistor_bbox
    channel_crop = clamp_bbox(expand_bbox(channel_bbox, int(round(8.0 / dbu))), top_bbox)

    out_dir = Path(args.out_dir)
    render(out_dir / "layout_gds_overview.png", polys, top_bbox, width=1500)
    render(out_dir / "layout_r2r_driver_region.png", polys, resistor_crop, width=1500)
    render(out_dir / "layout_r2r_channel_detail.png", polys, channel_crop, width=1500)
    write_manifest(work / "layout_figure_manifest.md", dbu, top_bbox, resistor_bbox, channel_crop, polys)


if __name__ == "__main__":
    main()
