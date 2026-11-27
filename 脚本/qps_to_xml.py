#!/usr/bin/env python3
"""Turn a DP_TOOL .qps chart into a Top Star PatternFile XML."""

from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import decode_qps  # noqa: E402

# Editor playfield. Blue-line files store x,y as fractions of this size,
# and the segment length column is the pixel distance in that space.
FIELD_W = 640.0
FIELD_H = 384.0
# Official arrow notes travel 150 pixels at scale 1.
ARROW_PX = 150.0
LINES = ROOT / "BlueLine"
if not LINES.is_dir():
    LINES = ROOT.parent / "_dp_tool_extract" / "app" / "assets" / "BlueLine"

DIRS = (
    (0, 0, 1),
    (1, -1, 1),
    (2, -1, 0),
    (3, -1, -1),
    (4, 0, -1),
    (5, 1, -1),
    (6, 1, 0),
    (7, 1, 1),
)


def num_text(value):
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return text or "0"


def xml_attr(value):
    return (
        str(value)
        .replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
    )


def load_line(name):
    stem = name[:-4] if name.lower().endswith(".txt") else name
    path = LINES / f"{stem}.txt"
    if not path.is_file():
        matches = [item for item in LINES.glob("*.txt") if item.stem.lower() == stem.lower()]
        if not matches:
            raise ValueError(f"找不到蓝线形状 {stem}（{LINES}）")
        path = matches[0]
    points = []
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        points.append((float(parts[1]), float(parts[2]), float(parts[3])))
    if len(points) < 2:
        raise ValueError(f"蓝线形状 {stem} 没有足够的点")
    return points


def rotate(dx, dy, degree):
    """Clockwise from +X on the playfield. dx/dy are screen pixels, y down.

    0° points right and 90° points down. QPS stores this screen angle; the
    game's Euler angle is its negation, so a y-up rotation puts arrows and
    blue lines on the wrong side of the note.
    """
    rad = math.radians(degree)
    cos = math.cos(rad)
    sin = math.sin(rad)
    return dx * cos - dy * sin, dx * sin + dy * cos


def playfield_y(ty):
    """QPS stores y as a fraction of the 640-wide canvas, not of its 384 height.

    A note at the bottom of the editor is about 384/640, so passing ty through
    unchanged packs every note into the upper part of the game playfield.
    """
    return ty * FIELD_W / FIELD_H


def place(tx, ty, dx, dy):
    return tx / FIELD_W + dx / FIELD_W, playfield_y(ty) + dy / FIELD_H


def note_xml(tick, direction, x, y, attr, dur=None):
    text = (
        f'            <note tick="{int(tick)}" dir_idx="{int(direction)}" '
        f'x="{num_text(x)}" y="{num_text(y)}" attr="{attr}"'
    )
    if dur:
        text += f' dur="{int(dur)}"'
    return text + " />"


class Chart:
    def __init__(self, decoded):
        self.header = decoded["header"]
        self.notes = decoded["notes"]
        self.outside = 0
        self.counts = {"red": 0, "green": 0, "blue": 0, "arrow": 0}

    def position(self, tx, ty, dx, dy):
        x, y = place(tx, ty, dx, dy)
        if x < -0.02 or x > 1.02 or y < -0.02 or y > 1.02:
            self.outside += 1
        return x, y

    def expand(self, note):
        kind = note["type"]
        tick = int(round(note["start_ms"]))
        direction = int(note["dir"])
        tx = note["tx"]
        ty = note["ty"]
        if kind == "rg":
            dur = int(round(note["duration_ms"]))
            if dur > 0:
                self.counts["green"] += 1
                return [note_xml(tick, direction, tx / FIELD_W, playfield_y(ty), 0, dur)]
            self.counts["red"] += 1
            return [note_xml(tick, direction, tx / FIELD_W, playfield_y(ty), 0)]
        if kind == "arrow":
            self.counts["arrow"] += 1
            dist = ARROW_PX * note["scale"]
            dx, dy = rotate(dist, 0.0, note["degree"])
            x0, y0 = self.position(tx, ty, 0.0, 0.0)
            x1, y1 = self.position(tx, ty, dx, dy)
            end = tick + int(round(note["duration_ms"]))
            return [
                note_xml(tick, direction, x0, y0, 4),
                note_xml(end, direction, x1, y1, 5),
            ]
        if kind == "blue":
            self.counts["blue"] += 1
            shape = load_line(note["sampling_name"])
            x0, y0, _ = shape[0]
            dur = int(round(note["duration_ms"]))
            lines = []
            last = len(shape) - 1
            for index, (px, py, progress) in enumerate(shape):
                dx, dy = rotate((px - x0) * FIELD_W * note["scale"], (py - y0) * FIELD_H * note["scale"], note["degree"])
                x, y = self.position(tx, ty, dx, dy)
                if index == 0:
                    attr = 1
                    at = tick
                elif index == last:
                    attr = 3
                    at = tick + dur
                else:
                    attr = 2
                    at = tick + int(round(progress * dur))
                lines.append(note_xml(at, direction, x, y, attr))
            return lines
        raise ValueError(f"未知音符类型 {kind}")

    def xml(self):
        by_track = {}
        for note in self.notes:
            by_track.setdefault(int(note["track"]), []).append(note)
        last_tick = int(self.header["music_length_ms"])
        for note in self.notes:
            end = note["start_ms"] + max(note["duration_ms"], 0)
            last_tick = max(last_tick, int(round(end)))
        bpm = int(self.header["bpm"])
        audio = xml_attr(self.header["audio_file"] or "main.ogg")
        lines = [
            '<?xml version="1.0" encoding="UTF-8" standalone="no" ?>',
            "<root>",
            "    <!--Top Star PatternFile-->",
            "    <header>",
            '        <version Code="1" />',
            f'        <songinfo tick="{last_tick}" ms="{last_tick}" tps="1000" bpm="{bpm}" />',
            '        <type code="1" />',
            f'        <bg starttick="{int(self.header["mv_offset_ms"])}" />',
            "    </header>",
            "    <direction>",
        ]
        for idx, x, y in DIRS:
            lines.append(f'        <dir idx="{idx}" x="{x}" y="{y}" />')
        lines += [
            "    </direction>",
            "    <instrument>",
            f'        <ins name="{audio}" tick="{int(self.header["music_offset_ms"])}" />',
            "    </instrument>",
            "    <note_list>",
        ]
        if not by_track:
            by_track[0] = []
        for track in range(max(by_track) + 1):
            lines.append(f'        <track idx="{track}">')
            for note in sorted(by_track.get(track, []), key=lambda item: (item["start_ms"], item["idx"])):
                lines.extend(self.expand(note))
            lines.append("        </track>")
        lines += ["    </note_list>", "</root>", ""]
        return "\n".join(lines)


def convert(path, dest=None):
    path = Path(path)
    decoded = decode_qps.decode_qps(path.read_bytes())
    chart = Chart(decoded)
    text = chart.xml()
    dest = Path(dest) if dest else path.with_suffix(".xml")
    dest.write_text(text, encoding="utf-8", newline="\n")
    return dest, chart


def collect_qps(args):
    files = []
    if args and args[0] == "--dir":
        if len(args) < 2:
            raise SystemExit("用法: python qps_to_xml.py --dir <文件夹>")
        args = args[1:]
    for arg in args:
        path = Path(arg)
        if path.is_dir():
            files.extend(sorted(path.glob("*.qps")))
        elif path.suffix.lower() == ".qps":
            files.append(path)
        else:
            print(f"跳过 {path.name}")
    # One chart can still be written to an explicit xml path.
    if len(files) == 1 and len(args) == 2 and Path(args[1]).suffix.lower() == ".xml":
        return [(files[0], Path(args[1]))]
    return [(path, None) for path in files]


def main():
    args = sys.argv[1:]
    if not args:
        print("用法: python qps_to_xml.py <谱面.qps> [更多.qps 或文件夹]")
        print("      python qps_to_xml.py --dir <文件夹>")
        sys.exit(1)
    jobs = collect_qps(args)
    if not jobs:
        raise SystemExit("没有 qps")
    failed = 0
    for path, dest in jobs:
        try:
            out, chart = convert(path, dest)
        except Exception as exc:
            failed += 1
            print(f"{path.name} 失败: {exc}")
            continue
        _report(path, out, chart)
    print(f"完成 {len(jobs) - failed} 个，失败 {failed} 个")
    if failed:
        sys.exit(1)


def _report(src, dest, chart):
    counts = chart.counts
    print(
        f"{src.name} -> {dest.name}  "
        f"红 {counts['red']}  绿 {counts['green']}  蓝 {counts['blue']}  箭头 {counts['arrow']}"
        + (f"  画面外的点 {chart.outside}" if chart.outside else "")
    )


if __name__ == "__main__":
    main()
