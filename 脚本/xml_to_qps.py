#!/usr/bin/env python3
"""Turn a Top Star PatternFile XML chart into a DP_TOOL .qps file."""

from __future__ import annotations

import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import decode_qps  # noqa: E402
import qps_to_xml  # noqa: E402

FIELD_W = qps_to_xml.FIELD_W
FIELD_H = qps_to_xml.FIELD_H
ARROW_PX = qps_to_xml.ARROW_PX
# Copied from a real DP_TOOL header. These four slots are not part of the AES key.
EXTRA_FIELDS = {10: 60, 12: 16, 14: 44, 16: 0}
# DP_TOOL stores six more integers here. decode_qps does not check them, and the
# original formula was never recovered, so new files write zeros.
EXACT_PX = 2.0


def num_text(value):
    value = float(value)
    if abs(value - round(value)) < 1e-8:
        return str(int(round(value)))
    return f"{value:.8f}".rstrip("0").rstrip(".")


def fifth_text(tick):
    tick = int(round(tick))
    whole, rem = divmod(tick, 5)
    if rem == 0:
        return str(whole)
    return f"{whole}.{rem * 2}"


def load_shapes():
    shapes = []
    folder = qps_to_xml.LINES
    if not folder.is_dir():
        return shapes
    for path in sorted(folder.glob("*.txt")):
        try:
            points = qps_to_xml.load_line(path.stem)
        except ValueError:
            continue
        x0, y0, _ = points[0]
        vectors = [
            ((px - x0) * FIELD_W, (py - y0) * FIELD_H, progress)
            for px, py, progress in points
        ]
        shapes.append((path.stem, vectors))
    return shapes


SHAPES = load_shapes()


def parse_xml(path):
    tree = ET.parse(path)
    root = tree.getroot()
    if root.find("note_list") is None:
        raise ValueError("不是 Top Star 铺面（没有 note_list）")
    song = root.find("./header/songinfo")
    bg = root.find("./header/bg")
    ins = root.find("./instrument/ins")
    length = 0
    bpm = 120
    if song is not None:
        if song.get("ms"):
            length = int(float(song.get("ms")))
        elif song.get("tick"):
            length = int(float(song.get("tick")))
        if song.get("bpm"):
            bpm = int(float(song.get("bpm")))
    music_offset = int(float(ins.get("tick"))) if ins is not None and ins.get("tick") else 0
    mv_offset = int(float(bg.get("starttick"))) if bg is not None and bg.get("starttick") else 0
    audio = ins.get("name") if ins is not None and ins.get("name") else "main.ogg"
    if "|||" in audio:
        raise ValueError("音频文件名里不能有 |||")
    tracks = []
    for track in root.findall("./note_list/track"):
        idx = int(track.get("idx", "0"))
        notes = []
        for note in track.findall("note"):
            item = {
                "tick": int(float(note.get("tick", "0"))),
                "dir": int(note.get("dir_idx", "0")),
                "x": float(note.get("x", "0")),
                "y": float(note.get("y", "0")),
                "attr": int(note.get("attr", "0")),
            }
            if note.get("dur") is not None:
                item["dur"] = int(float(note.get("dur")))
            notes.append(item)
            end = item["tick"] + item.get("dur", 0)
            length = max(length, end)
        tracks.append((idx, notes))
    return {
        "length": length,
        "bpm": bpm,
        "music_offset": music_offset,
        "mv_offset": mv_offset,
        "audio": audio,
        "tracks": tracks,
    }


def _closest(chains, note):
    def score(chain):
        last = chain[-1]
        dist = math.hypot(note["x"] - last["x"], note["y"] - last["y"])
        if note["dir"] != last["dir"]:
            dist += 10
        return dist

    return min(chains, key=score)


def collapse_track(notes, track):
    events = []
    arrows = []
    blues = []
    for note in notes:
        attr = note["attr"]
        if attr == 0:
            events.append(("rg", note))
        elif attr == 4:
            arrows.append(note)
        elif attr == 5:
            if not arrows:
                raise ValueError(f"轨道 {track} 在 {note['tick']} 出现没有起点的箭头")
            same = [item for item in arrows if item["dir"] == note["dir"]]
            start = (same or arrows)[0]
            arrows.remove(start)
            events.append(("arrow", start, note))
        elif attr == 1:
            blues.append([note])
        elif attr in (2, 3):
            if not blues:
                raise ValueError(f"轨道 {track} 在 {note['tick']} 出现没有起点的蓝线")
            chain = _closest(blues, note)
            chain.append(note)
            if attr == 3:
                blues.remove(chain)
                events.append(("blue", chain))
        else:
            raise ValueError(f"轨道 {track} 有未知 attr {attr}")
    if arrows or blues:
        raise ValueError(f"轨道 {track} 有没有收尾的箭头或蓝线")
    return events


def anchor_ty(note):
    return note["x"] * FIELD_W, note["y"] * FIELD_H / FIELD_W


def fit_blue(chain):
    observed = []
    x0, y0 = chain[0]["x"], chain[0]["y"]
    for note in chain:
        observed.append(((note["x"] - x0) * FIELD_W, (note["y"] - y0) * FIELD_H))
    same = [(name, vectors) for name, vectors in SHAPES if len(vectors) == len(chain)]
    best = None
    for name, vectors in same:
        denom = sum(sx * sx + sy * sy for sx, sy, _ in vectors)
        if denom < 1e-8:
            scale, degree, rms = 1.0, 0.0, 0.0
        else:
            real = 0.0
            imag = 0.0
            for (sx, sy, _), (ox, oy) in zip(vectors, observed):
                real += sx * ox + sy * oy
                imag += sx * oy - sy * ox
            scale = math.hypot(real, imag) / denom
            degree = math.degrees(math.atan2(imag, real))
            if degree < 0:
                degree += 360
            error = 0.0
            for (sx, sy, _), (ox, oy) in zip(vectors, observed):
                rx, ry = qps_to_xml.rotate(sx * scale, sy * scale, degree)
                error += (rx - ox) ** 2 + (ry - oy) ** 2
            rms = math.sqrt(error / len(observed))
        if best is None or rms < best[3]:
            best = (name, scale, degree, rms)
    if best is not None:
        return best
    return None


def chord_line(chain):
    """Place 01_line along the chain's start and end when no shape has the same point count."""
    start, end = chain[0], chain[-1]
    dx = (end["x"] - start["x"]) * FIELD_W
    dy = (end["y"] - start["y"]) * FIELD_H
    length = math.hypot(dx, dy)
    shape = next((vectors for name, vectors in SHAPES if name == "01_line"), None)
    if not shape:
        raise ValueError("找不到蓝线形状 01_line")
    base = math.hypot(shape[-1][0], shape[-1][1])
    scale = length / base if base else 1.0
    degree = math.degrees(math.atan2(dy, dx))
    if degree < 0:
        degree += 360
    return "01_line", scale, degree


def events_to_notes(chart):
    raw = []
    approx = 0
    for track, notes in chart["tracks"]:
        for event in collapse_track(notes, track):
            kind = event[0]
            if kind == "rg":
                note = event[1]
                tx, ty = anchor_ty(note)
                raw.append({
                    "type": 0,
                    "dir": note["dir"],
                    "track": track,
                    "start": note["tick"],
                    "dur": note.get("dur", 0),
                    "tx": tx,
                    "ty": ty,
                    "sample": "",
                    "scale": 1.0,
                    "degree": 0.0,
                })
            elif kind == "arrow":
                start, end = event[1], event[2]
                tx, ty = anchor_ty(start)
                dx = (end["x"] - start["x"]) * FIELD_W
                dy = (end["y"] - start["y"]) * FIELD_H
                degree = math.degrees(math.atan2(dy, dx))
                if degree < 0:
                    degree += 360
                raw.append({
                    "type": 1,
                    "dir": start["dir"],
                    "track": track,
                    "start": start["tick"],
                    "dur": end["tick"] - start["tick"],
                    "tx": tx,
                    "ty": ty,
                    "sample": "",
                    "scale": math.hypot(dx, dy) / ARROW_PX,
                    "degree": degree,
                })
            else:
                chain = event[1]
                fitted = fit_blue(chain)
                if fitted is None or fitted[3] > EXACT_PX:
                    name, scale, degree = chord_line(chain)
                    approx += 1
                else:
                    name, scale, degree, _rms = fitted
                tx, ty = anchor_ty(chain[0])
                raw.append({
                    "type": 2,
                    "dir": chain[0]["dir"],
                    "track": track,
                    "start": chain[0]["tick"],
                    "dur": chain[-1]["tick"] - chain[0]["tick"],
                    "tx": tx,
                    "ty": ty,
                    "sample": name,
                    "scale": scale,
                    "degree": degree,
                })
    raw.sort(key=lambda item: (item["start"], item["track"], item["type"]))
    for idx, note in enumerate(raw):
        note["idx"] = idx
    return raw, approx


def note_row(note):
    return [
        str(note["type"]),
        str(note["idx"]),
        str(note["dir"]),
        str(note["track"]),
        fifth_text(note["start"]),
        str(int(round(note["dur"])) + 250),
        num_text(note["tx"]),
        num_text(note["ty"]),
        note["sample"],
        num_text(note["scale"]),
        num_text(note["degree"]),
    ]


def build_qps(chart, notes, key_bytes=None):
    if key_bytes is None:
        # Any 12 bytes work. The reader rebuilds the AES key from these fields.
        key_bytes = [48, 37, 208, 113, 97, 151, 169, 93, 127, 149, 198, 98]
    if len(key_bytes) != 12:
        raise ValueError("key 必须是 12 字节")
    header = [""] * 27
    header[0] = str(int(chart["length"]))
    header[2] = str(int(chart["bpm"]))
    header[4] = str(int(chart["music_offset"]))
    header[6] = str(int(chart["mv_offset"]))
    header[8] = chart["audio"]
    for index, value in zip(decode_qps.KEY_INDEXES, key_bytes):
        header[index] = str(int(value) & 0xFF)
    for index, value in EXTRA_FIELDS.items():
        header[index] = str(value)
    for index in range(21, 27):
        header[index] = "0"
    rows = [",".join(note_row(note)) for note in notes]
    csv_text = "\n".join(rows)
    if rows:
        csv_text += "\n"
    key = decode_qps.derive_key(header)
    payload = decode_qps._crypto_decrypt(key, csv_text.encode("utf-8"))
    return "|||".join(header + [payload.hex()])


def counts_of(notes):
    counts = {"red": 0, "green": 0, "blue": 0, "arrow": 0}
    for note in notes:
        if note["type"] == 0:
            counts["green" if note["dur"] > 0 else "red"] += 1
        elif note["type"] == 1:
            counts["arrow"] += 1
        else:
            counts["blue"] += 1
    return counts


def convert(path, dest=None, key_bytes=None):
    path = Path(path)
    chart = parse_xml(path)
    notes, approx = events_to_notes(chart)
    text = build_qps(chart, notes, key_bytes)
    dest = Path(dest) if dest else path.with_suffix(".qps")
    dest.write_text(text, encoding="utf-8", newline="\n")
    return dest, counts_of(notes), approx


def collect_xml(args):
    files = []
    if args and args[0] == "--dir":
        if len(args) < 2:
            raise SystemExit("用法: python xml_to_qps.py --dir <文件夹>")
        args = args[1:]
    for arg in args:
        path = Path(arg)
        if path.is_dir():
            files.extend(sorted(path.glob("*.xml")))
        elif path.suffix.lower() == ".xml":
            files.append(path)
        else:
            print(f"跳过 {path.name}")
    if len(files) == 1 and len(args) == 2 and Path(args[1]).suffix.lower() == ".qps":
        return [(files[0], Path(args[1]))]
    return [(path, None) for path in files]


def main():
    args = sys.argv[1:]
    if not args:
        print("用法: python xml_to_qps.py <铺面.xml> [更多.xml 或文件夹]")
        print("      python xml_to_qps.py --dir <文件夹>")
        sys.exit(1)
    jobs = collect_xml(args)
    if not jobs:
        raise SystemExit("没有 xml")
    failed = 0
    for path, dest in jobs:
        try:
            out, counts, approx = convert(path, dest)
        except Exception as exc:
            failed += 1
            print(f"{path.name} 失败: {exc}")
            continue
        extra = f"  其中 {approx} 条蓝线按起终点近似" if approx else ""
        print(
            f"{path.name} -> {out.name}  "
            f"红 {counts['red']}  绿 {counts['green']}  蓝 {counts['blue']}  箭头 {counts['arrow']}"
            f"{extra}"
        )
    print(f"完成 {len(jobs) - failed} 个，失败 {failed} 个")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
