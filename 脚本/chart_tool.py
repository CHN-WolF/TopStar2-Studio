#!/usr/bin/env python3
"""TopStar2 Studio — Replace TopStar charts/audio/cover/metadata and write bundles or paks back."""

from __future__ import annotations

import base64
import ctypes
import json
import lzma
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import uuid
import zipfile
import zlib
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "_test_unpack"))

import extract_bundle as eb  # noqa: E402
import i18n  # noqa: E402
from i18n import t  # noqa: E402
import unpack_pak as up  # noqa: E402


# ---------------------------------------------------------------------------
# Core UnityWeb / Serialized / TopStar2 PAK Backend (100% preserved)
# ---------------------------------------------------------------------------


def align(pos, n):
    return (pos + n - 1) & ~(n - 1)


class Reader:
    def __init__(self, data, big_id):
        self.data = data
        self.p = 0
        self.big_id = big_id

    def i32(self):
        value = struct.unpack_from("<i", self.data, self.p)[0]
        self.p += 4
        return value

    def u8(self):
        value = self.data[self.p]
        self.p += 1
        return value

    def align4(self):
        self.p = align(self.p, 4)

    def pptr(self):
        self.i32()
        if self.big_id:
            value = struct.unpack_from("<q", self.data, self.p)[0]
            self.p += 8
        else:
            value = self.i32()
        return value

    def string(self):
        size = self.i32()
        raw = self.data[self.p:self.p + size]
        self.p += size
        self.align4()
        return raw

    def mono_base(self):
        self.pptr()
        self.u8()
        self.align4()
        self.pptr()
        self.string()


def parse_objects(data):
    pos = 0
    _, pos = eb.read_u32(data, pos, ">")
    file_size, pos = eb.read_u32(data, pos, ">")
    version, pos = eb.read_u32(data, pos, ">")
    data_offset, pos = eb.read_u32(data, pos, ">")
    if version != 9:
        raise ValueError(f"serialized version {version}, expected 9")
    little = data[pos] == 0
    pos += 4
    if not little:
        raise ValueError("big-endian serialized metadata is not supported")
    _, pos = eb.read_cstring(data, pos)
    _, pos = eb.read_i32(data, pos)
    type_count, pos = eb.read_i32(data, pos)
    for _ in range(type_count):
        _, pos = eb.read_i32(data, pos)
        pos = eb.skip_type_tree(data, pos)
    big_id, pos = eb.read_i32(data, pos)
    count_at = pos
    count, pos = eb.read_i32(data, pos)
    objects = []
    for _ in range(count):
        if big_id:
            path_id, pos = eb.read_i64(data, pos)
        else:
            path_id, pos = eb.read_i32(data, pos)
        start_field = pos
        rel, pos = eb.read_u32(data, pos)
        size_field = pos
        size, pos = eb.read_u32(data, pos)
        type_id, pos = eb.read_i32(data, pos)
        class_id, pos = eb.read_u16(data, pos)
        _, pos = eb.read_u16(data, pos)
        absolute = data_offset + rel
        objects.append({
            "path_id": path_id,
            "class_id": class_id,
            "type_id": type_id,
            "start_field": start_field,
            "size_field": size_field,
            "data": data[absolute:absolute + size],
        })
    return {
        "file_size": file_size,
        "data_offset": data_offset,
        "big_id": big_id,
        "count_at": count_at,
        "records_end": pos,
        "objects": objects,
        "meta": bytearray(data[:data_offset]),
    }


def rebuild_serialized(doc):
    meta = bytearray(doc["meta"])
    data_offset = doc["data_offset"]
    cursor = data_offset
    chunks = []
    for obj in doc["objects"]:
        if cursor % 8:
            pad = 8 - (cursor % 8)
            chunks.append(b"\x00" * pad)
            cursor += pad
        struct.pack_into("<I", meta, obj["start_field"], cursor - data_offset)
        struct.pack_into("<I", meta, obj["size_field"], len(obj["data"]))
        chunks.append(obj["data"])
        cursor += len(obj["data"])
    struct.pack_into(">I", meta, 4, cursor)
    return bytes(meta) + b"".join(chunks)


def add_text_asset(doc, name, script):
    sample = next(obj for obj in doc["objects"] if obj["class_id"] == 49)
    path_id = max(obj["path_id"] for obj in doc["objects"]) + 1
    data = pack_string(name) + pack_string(script) + b"\x00" * 4
    big_id = doc["big_id"]
    record = struct.pack("<q" if big_id else "<i", path_id)
    record += struct.pack("<IIiHH", 0, len(data), sample["type_id"], 49, 0)
    meta = bytearray(doc["meta"])
    at = doc["records_end"]
    meta[at:at] = record
    count = struct.unpack_from("<i", meta, doc["count_at"])[0] + 1
    struct.pack_into("<i", meta, doc["count_at"], count)
    old_meta_size = struct.unpack_from(">I", meta, 0)[0]
    new_meta_size = old_meta_size + len(record)
    data_offset = align(20 + new_meta_size, 16)
    if len(meta) < data_offset:
        meta += b"\x00" * (data_offset - len(meta))
    elif len(meta) > data_offset:
        del meta[data_offset:]
    struct.pack_into(">I", meta, 0, new_meta_size)
    struct.pack_into(">I", meta, 12, data_offset)
    doc["meta"] = meta
    doc["data_offset"] = data_offset
    doc["records_end"] = at + len(record)
    doc["objects"].append({
        "path_id": path_id,
        "class_id": 49,
        "type_id": sample["type_id"],
        "start_field": at + (8 if big_id else 4),
        "size_field": at + (12 if big_id else 8),
        "data": data,
    })
    return path_id


def set_chart_slot(data, big_id, index, path_id):
    reader = Reader(data, big_id)
    reader.mono_base()
    count = reader.i32()
    if index < 0 or index >= count:
        raise ValueError(t("没有这个难度"))
    for slot in range(count):
        at = reader.p
        current = reader.pptr()
        if slot != index:
            continue
        if current:
            raise ValueError(t("这个难度已经有谱面"))
        out = bytearray(data)
        struct.pack_into("<i", out, at, 0)
        if big_id:
            struct.pack_into("<q", out, at + 4, path_id)
        else:
            struct.pack_into("<i", out, at + 4, path_id)
        return bytes(out)
    raise ValueError(t("没有这个难度"))


def clear_chart_slot(data, big_id, index):
    """Turn one difficulty back into an empty slot. Official songs already use path id 0."""
    reader = Reader(data, big_id)
    reader.mono_base()
    count = reader.i32()
    if index < 0 or index >= count:
        raise ValueError(t("没有这个难度"))
    for slot in range(count):
        at = reader.p
        current = reader.pptr()
        if slot != index:
            continue
        if not current:
            raise ValueError(t("这个难度没有谱面"))
        out = bytearray(data)
        struct.pack_into("<i", out, at, 0)
        if big_id:
            struct.pack_into("<q", out, at + 4, 0)
        else:
            struct.pack_into("<i", out, at + 4, 0)
        return bytes(out)
    raise ValueError(t("没有这个难度"))


def add_bundle_asset(data, big_id, key, path_id):
    pos = 0
    _name, pos = eb.read_string(data, pos)
    head = data[:pos]
    count, pos = eb.read_i32(data, pos)
    preload_at = pos
    for _ in range(count):
        _, pos = eb.read_pptr(data, pos, big_id)
    preload = data[preload_at:pos]
    container_count, pos = eb.read_i32(data, pos)
    entries = []
    for _ in range(container_count):
        entry_at = pos
        entry_key, pos = eb.read_string(data, pos)
        _, pos = eb.read_i32(data, pos)
        _, pos = eb.read_i32(data, pos)
        _, pos = eb.read_pptr(data, pos, big_id)
        entries.append((entry_key, data[entry_at:pos]))
    tail = data[pos:]
    if any(entry_key == key for entry_key, _entry in entries):
        raise ValueError(t("已经有同名谱面"))
    pointer = struct.pack("<i", 0) + (struct.pack("<q", path_id) if big_id else struct.pack("<i", path_id))
    entries.append((key, pack_string(key) + struct.pack("<ii", count, 1) + pointer))
    entries.sort(key=lambda item: item[0])
    out = head + struct.pack("<i", count + 1) + preload + pointer
    out += struct.pack("<i", container_count + 1)
    for _entry_key, raw in entries:
        out += raw
    return out + tail


def remove_bundle_asset(data, big_id, path_id):
    """Drop one container entry. The preload table stays, so other assets keep their indexes."""
    pos = 0
    _name, pos = eb.read_string(data, pos)
    preload_count, pos = eb.read_i32(data, pos)
    for _ in range(preload_count):
        _, pos = eb.read_pptr(data, pos, big_id)
    preload_end = pos
    container_count, pos = eb.read_i32(data, pos)
    kept = []
    removed = False
    for _ in range(container_count):
        entry_at = pos
        _key, pos = eb.read_string(data, pos)
        _, pos = eb.read_i32(data, pos)
        _, pos = eb.read_i32(data, pos)
        current, pos = eb.read_pptr(data, pos, big_id)
        if current == path_id and not removed:
            removed = True
            continue
        kept.append(data[entry_at:pos])
    if not removed:
        raise ValueError(t("谱面不在包里"))
    out = data[:preload_end] + struct.pack("<i", len(kept))
    for raw in kept:
        out += raw
    return out + data[pos:]


def unpack_bundles(paths):
    """Write only the .assetbundle from each pak into a sibling upack folder."""
    written = []
    errors = []
    for path in paths:
        pak = Path(path)
        try:
            written.extend(up.unpack_pak(pak, pak.parent / "upack"))
        except Exception as exc:
            errors.append(f"{pak.name}: {exc}")
    return written, errors


def format_size(size):
    size = int(size or 0)
    if size <= 0:
        return "—"
    if size >= 1024 * 1024:
        text = f"{size / (1024 * 1024):.1f}".rstrip("0").rstrip(".")
        return t("{size} MB", size=text)
    if size >= 1024:
        text = f"{size / 1024:.1f}".rstrip("0").rstrip(".")
        return t("{size} KB", size=text)
    return t("{size} 字节", size=size)


def _audio_suffix(audio):
    if audio.startswith(b"OggS"):
        return ".ogg"
    if audio.startswith(b"RIFF"):
        return ".wav"
    return None


def _valid_ffplay_exe(path: Path, expected_size: int | None = None) -> bool:
    try:
        if not path.is_file():
            return False
        size = path.stat().st_size
        if expected_size is not None:
            if size != expected_size:
                return False
        elif size < 1024 * 1024:
            return False
        with path.open("rb") as fh:
            return fh.read(2) == b"MZ"
    except OSError:
        return False


def _extract_ffplay_from_zip(archive: Path, target: Path, expected_size: int) -> Path | None:
    tmp_path = target.with_name(f"{target.name}.tmp.{os.getpid()}")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive, "r") as zf:
            with zf.open("ffplay.exe", "r") as src, tmp_path.open("wb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
        os.replace(tmp_path, target)
        if _valid_ffplay_exe(target, expected_size=expected_size):
            return target
    except (OSError, zipfile.BadZipFile, KeyError):
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
    return None


def _ensure_bundled_ffplay(program_dir: Path) -> Path | None:
    bundled = program_dir / "ffplay.exe"
    archive = program_dir / "ffplay.zip"
    if archive.is_file():
        try:
            with zipfile.ZipFile(archive, "r") as zf:
                expected_size = zf.getinfo("ffplay.exe").file_size
        except (OSError, zipfile.BadZipFile, KeyError):
            expected_size = None
        if expected_size is not None:
            if _valid_ffplay_exe(bundled, expected_size=expected_size):
                return bundled
            extracted = _extract_ffplay_from_zip(archive, bundled, expected_size)
            if extracted is not None:
                return extracted
            fallback = Path(tempfile.gettempdir()) / "topstar_preview" / "ffplay.exe"
            if _valid_ffplay_exe(fallback, expected_size=expected_size):
                return fallback
            extracted = _extract_ffplay_from_zip(archive, fallback, expected_size)
            if extracted is not None:
                return extracted
    if _valid_ffplay_exe(bundled):
        return bundled
    return None


def find_ffplay():
    bundled = _ensure_bundled_ffplay(ROOT.parent / "程序")
    if bundled is not None:
        return str(bundled)
    found = shutil.which("ffplay")
    if found:
        return found
    for candidate in (Path(r"D:\ffmpeg\bin\ffplay.exe"), Path(r"C:\ffmpeg\bin\ffplay.exe")):
        if _valid_ffplay_exe(candidate):
            return str(candidate)
    return None


def replace_script(obj_data, script):
    name, _pos = eb.read_string(obj_data, 0)
    out = struct.pack("<i", len(name)) + name
    out += b"\x00" * ((4 - len(out) % 4) % 4)
    out += struct.pack("<i", len(script)) + script
    out += b"\x00" * ((4 - len(out) % 4) % 4)
    # Official charts keep four trailing bytes. The type tree reads them.
    return out + b"\x00" * 4


def load_unityweb(blob):
    pos = 0
    signature, pos = eb.read_cstring(blob, pos)
    if signature != "UnityWeb":
        raise ValueError(t("不是 UnityWeb assetbundle"))
    version, pos = eb.read_u32(blob, pos, ">")
    player, pos = eb.read_cstring(blob, pos)
    engine, pos = eb.read_cstring(blob, pos)
    if version != 3:
        raise ValueError(f"UnityWeb version {version} is not supported")
    serialized = eb.decompress_unityweb(blob)
    raw = lzma.decompress(_compressed_body(blob))
    _count, j = eb.read_i32(raw, 0, ">")
    cab_name, _j = eb.read_cstring(raw, j)
    return {
        "player": player,
        "engine": engine,
        "cab_name": cab_name,
        "serialized": serialized,
        "doc": parse_objects(serialized),
    }


def _compressed_body(blob):
    pos = 0
    _, pos = eb.read_cstring(blob, pos)
    _, pos = eb.read_u32(blob, pos, ">")
    _, pos = eb.read_cstring(blob, pos)
    _, pos = eb.read_cstring(blob, pos)
    _, pos = eb.read_u32(blob, pos, ">")
    header_size, pos = eb.read_u32(blob, pos, ">")
    _, pos = eb.read_u32(blob, pos, ">")
    level_count, pos = eb.read_i32(blob, pos, ">")
    pos += 8 * (level_count - 1)
    compressed_size, _pos = eb.read_u32(blob, pos, ">")
    return blob[header_size:header_size + compressed_size]


def save_unityweb(bundle):
    cab = bundle["cab_name"].encode("ascii") + b"\x00"
    directory = struct.pack(">i", 1) + cab + struct.pack(">II", 0, len(bundle["serialized"]))
    directory += b"\x00" * ((4 - len(directory) % 4) % 4)
    offset = len(directory)
    directory = struct.pack(">i", 1) + cab + struct.pack(">II", offset, len(bundle["serialized"]))
    directory += b"\x00" * ((4 - len(directory) % 4) % 4)
    uncompressed = directory + bundle["serialized"]
    compressed = compress_unity_lzma(uncompressed)
    prefix = b"UnityWeb\x00" + struct.pack(">I", 3)
    prefix += bundle["player"].encode("ascii") + b"\x00"
    prefix += bundle["engine"].encode("ascii") + b"\x00"
    header_size = align(len(prefix) + 32, 4)
    total = header_size + len(compressed)
    header = prefix
    header += struct.pack(">I", total)
    header += struct.pack(">I", header_size)
    header += struct.pack(">I", 1)
    header += struct.pack(">i", 1)
    header += struct.pack(">I", len(compressed))
    header += struct.pack(">I", len(uncompressed))
    header += struct.pack(">I", total)
    header += struct.pack(">I", len(directory))
    header += b"\x00" * (header_size - len(header))
    return header + compressed


def lzma_exe():
    for candidate in (ROOT / "lzma.exe", ROOT.parent / "程序" / "lzma.exe"):
        if candidate.is_file():
            return candidate
    raise RuntimeError(t("缺少 lzma.exe，不能打出游戏能读的包"))


def compress_unity_lzma(data):
    """Unity 4.6 rejects a stream that ends with an end marker. lzma.exe writes the real size and no marker."""
    exe = lzma_exe()
    with tempfile.TemporaryDirectory() as folder:
        src = Path(folder) / "in.bin"
        dst = Path(folder) / "out.lzma"
        src.write_bytes(data)
        proc = subprocess.run(
            [str(exe), "e", str(src), str(dst), "-d19"],
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0 or not dst.is_file():
            detail = proc.stderr.decode("utf-8", "replace").strip()
            raise RuntimeError(detail or t("lzma 压缩失败"))
        return dst.read_bytes()


def pkzip_encrypt(data, password):
    k0, k1, k2 = 0x12345678, 0x23456789, 0x34567890
    for b in password:
        k0 = (k0 >> 8) ^ up._CRC[(k0 ^ b) & 255]
        k1 = ((k1 + (k0 & 255)) * 134775813 + 1) & 0xFFFFFFFF
        k2 = (k2 >> 8) ^ up._CRC[(k2 ^ (k1 >> 24)) & 255]
    out = bytearray()
    for b in data:
        t_val = (k2 | 2) & 0xFFFF
        c = b ^ (((t_val * (t_val ^ 1)) >> 8) & 255)
        out.append(c)
        k0 = (k0 >> 8) ^ up._CRC[(k0 ^ b) & 255]
        k1 = ((k1 + (k0 & 255)) * 134775813 + 1) & 0xFFFFFFFF
        k2 = (k2 >> 8) ^ up._CRC[(k2 ^ (k1 >> 24)) & 255]
    return bytes(out)


def build_pak(bundle_bytes, entry_name, dos_time=0x4A8C6E93):
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad

    compressor = zlib.compressobj(9, zlib.DEFLATED, -15)
    deflated = compressor.compress(bundle_bytes) + compressor.flush()
    crc = zlib.crc32(bundle_bytes) & 0xFFFFFFFF
    check = (dos_time >> 8) & 0xFF
    header = bytes(11) + bytes([check])
    encrypted = pkzip_encrypt(header + deflated, up.ZIP_PW)
    name = entry_name.encode("utf-8")
    extra = struct.pack("<HHQQ", 1, 16, len(bundle_bytes), len(encrypted))
    local = struct.pack(
        "<IHHHHHIIIHH",
        0x04034B50, 45, 9, 8, dos_time & 0xFFFF, (dos_time >> 16) & 0xFFFF,
        crc, 0xFFFFFFFF, 0xFFFFFFFF, len(name), len(extra),
    ) + name + extra + encrypted
    # Mono's SharpZipLib treats these entries as Zip64 and reads 8-byte sizes.
    descriptor = struct.pack("<IIQQ", 0x08074B50, crc, len(encrypted), len(bundle_bytes))
    cd = struct.pack(
        "<IHHHHHHIIIHHHHHII",
        0x02014B50, 51, 45, 9, 8, dos_time & 0xFFFF, (dos_time >> 16) & 0xFFFF,
        crc, 0xFFFFFFFF, 0xFFFFFFFF, len(name), len(extra), 0, 0, 0, 0, 0,
    ) + name + extra
    eocd = struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, 1, 1, len(cd), len(local) + len(descriptor), 0)
    zip_bytes = local + descriptor + cd + eocd
    return AES.new(up.aes_key(), AES.MODE_ECB).encrypt(pad(zip_bytes, 16))


def container_map(doc):
    bundle = next(obj for obj in doc["objects"] if obj["class_id"] == 142)
    return dict(eb.container_paths(bundle["data"], doc["big_id"]))


def set_asset_name(data, new_name):
    _name, pos = eb.read_string(data, 0)
    return pack_string(new_name) + data[pos:]


def rewrite_container_keys(data, big_id, names_by_id):
    """Replace AssetBundle container keys. names_by_id maps path id to raw name bytes."""
    pos = 0
    _, pos = eb.read_string(data, pos)
    count, pos = eb.read_i32(data, pos)
    for _ in range(count):
        _, pos = eb.read_pptr(data, pos, big_id)
    preload_end = pos
    count, pos = eb.read_i32(data, pos)
    entries = []
    changed = False
    for _ in range(count):
        key, pos = eb.read_string(data, pos)
        key_end = pos
        _, pos = eb.read_i32(data, pos)
        _, pos = eb.read_i32(data, pos)
        path_id, pos = eb.read_pptr(data, pos, big_id)
        new_name = names_by_id.get(path_id, key)
        if new_name != key:
            changed = True
        entries.append((new_name, data[key_end:pos]))
    if not changed:
        return data
    entries.sort(key=lambda item: item[0])
    out = data[:preload_end] + struct.pack("<i", count)
    for key, rest in entries:
        out += pack_string(key) + rest
    return out + data[pos:]


def gameobject_name_span(data):
    count = struct.unpack_from("<i", data, 0)[0]
    pos = 4 + count * 12 + 4
    _name, end = eb.read_string(data, pos)
    return _name, pos, end


def set_gameobject_name(data, new_name):
    name, pos, end = gameobject_name_span(data)
    if name == new_name:
        return data
    return data[:pos] + pack_string(new_name) + data[end:]


def text_of(obj):
    _name, pos = eb.read_string(obj["data"], 0)
    script, _pos = eb.read_string(obj["data"], pos)
    return script


def object_map(doc):
    return {obj["path_id"]: obj for obj in doc["objects"]}


def read_playing(obj, big_id):
    reader = Reader(obj["data"], big_id)
    reader.mono_base()
    count = reader.i32()
    charts = [reader.pptr() for _ in range(count)]
    music = reader.pptr()
    return charts, music


def pack_string(raw):
    out = struct.pack("<i", len(raw)) + raw
    return out + b"\x00" * ((4 - len(out) % 4) % 4)


def text_of_bytes(raw):
    return raw.decode("utf-8", "replace")


def parse_preview(data, big_id):
    reader = Reader(data, big_id)
    reader.mono_base()
    head = data[:reader.p]
    song_id = reader.string()
    song_name = reader.string()
    singer = reader.string()
    fixed_at = reader.p
    reader.pptr()
    reader.i32()
    fixed = data[fixed_at:reader.p]
    star_count = reader.i32()
    stars = [reader.i32() for _ in range(star_count)]
    score_count = reader.i32()
    reader.p += 4 * score_count
    music = reader.pptr()
    reader.i32()
    for _ in range(3):
        count = reader.i32()
        reader.p += 4 * count
    diff_count = reader.i32()
    bpms = []
    diff_pos = []
    for _ in range(diff_count):
        diff_pos.append(reader.p)
        bpms.append(reader.i32())
        reader.p += 16
    return {
        "head": head,
        "song_id": song_id,
        "song_name": song_name,
        "singer": singer,
        "fixed": fixed,
        "stars": stars,
        "music": music,
        "bpms": bpms,
        "tail": data[reader.p:],
        "diff_pos": diff_pos,
    }


def level_from_star(star):
    """The select screen prints the stored star plus one."""
    if star in (None, -1):
        return None
    star = int(star)
    if star < 0:
        return None
    return star + 1


def star_from_level(level):
    level = int(level)
    if level < 1:
        raise ValueError(t("星级从 1 开始"))
    return level - 1


def rewrite_preview(data, big_id, song_id, song_name, singer, stars, bpms):
    reader = Reader(data, big_id)
    reader.mono_base()
    head = data[:reader.p]
    reader.string()
    reader.string()
    reader.string()
    fixed_at = reader.p
    reader.pptr()
    reader.i32()
    fixed = data[fixed_at:reader.p]
    star_count = reader.i32()
    reader.p += 4 * star_count
    after_stars = reader.p
    score_count = reader.i32()
    reader.p += 4 * score_count
    reader.pptr()
    reader.i32()
    for _ in range(3):
        count = reader.i32()
        reader.p += 4 * count
    diff_count_at = reader.p
    diff_count = reader.i32()
    middle = data[after_stars:diff_count_at]
    diffs = []
    for index in range(diff_count):
        bpm = reader.i32()
        rest = data[reader.p:reader.p + 16]
        reader.p += 16
        if index < len(bpms) and bpms[index] is not None:
            bpm = int(bpms[index])
        diffs.append(struct.pack("<i", bpm) + rest)
    tail = data[reader.p:]
    stars = [int(star) for star in stars]
    if len(stars) < star_count:
        stars = stars + [-1] * (star_count - len(stars))
    # The select screen indexes stars[0..2] for every song. A short array throws
    # while building the list. star < 0 keeps that difficulty from listing the song.
    while len(stars) < 3:
        stars.append(-1)
    # The same screen reads difficultyInfos[difficulty] with no bounds check.
    # A listed difficulty (star >= 0) needs its own entry or the list stops drawing.
    needed = 0
    for index, star in enumerate(stars):
        if star >= 0:
            needed = index + 1
    while len(diffs) < needed:
        if diffs:
            diffs.append(diffs[-1])
        else:
            diffs.append(struct.pack("<i", 0) + b"\x00" * 16)
    star_count = len(stars)
    out = head + pack_string(song_id) + pack_string(song_name) + pack_string(singer) + fixed
    out += struct.pack("<i", star_count)
    out += b"".join(struct.pack("<i", int(star)) for star in stars)
    out += middle + struct.pack("<i", len(diffs)) + b"".join(diffs) + tail
    return out


def replace_audio(obj_data, audio):
    for sig in (b"OggS", b"RIFF"):
        at = obj_data.find(sig)
        if at < 4:
            continue
        size = struct.unpack_from("<i", obj_data, at - 4)[0]
        if size <= 0 or at + size > len(obj_data):
            continue
        out = obj_data[:at - 4] + struct.pack("<i", len(audio)) + audio
        return out + b"\x00" * ((4 - len(out) % 4) % 4)
    raise ValueError(t("音频对象里没有 Ogg 或 Wav 数据"))


def texture_info(obj_data):
    """Unity Texture2D. Format 5 stores bottom-up pixels as A,R,G,B."""
    name, pos = eb.read_string(obj_data, 0)
    if pos + 16 > len(obj_data):
        raise ValueError(t("封面对象太短"))
    width, height, complete, fmt = struct.unpack_from("<iiii", obj_data, pos)
    if width <= 0 or height <= 0:
        raise ValueError(t("封面尺寸无效"))
    image_len = width * height * 4 if fmt == 5 else complete
    image_at = None
    for at in range(pos + 16, len(obj_data) - 4, 4):
        size = struct.unpack_from("<i", obj_data, at)[0]
        if size == image_len and at + 4 + size <= len(obj_data) and len(obj_data) - (at + 4 + size) < 16:
            image_at = at + 4
            break
    if image_at is None:
        raise ValueError(t("封面里没有像素数据"))
    return {
        "name": name,
        "width": width,
        "height": height,
        "format": fmt,
        "image_at": image_at,
        "image_len": image_len,
    }


def _paeth(left, up, upper_left):
    estimate = left + up - upper_left
    left_distance = abs(estimate - left)
    up_distance = abs(estimate - up)
    upper_left_distance = abs(estimate - upper_left)
    if left_distance <= up_distance and left_distance <= upper_left_distance:
        return left
    if up_distance <= upper_left_distance:
        return up
    return upper_left


def decode_png(data):
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(t("请选择 PNG 图片"))
    pos = 8
    header = None
    parts = []
    while pos + 8 <= len(data):
        length = int.from_bytes(data[pos:pos + 4], "big")
        kind = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            header = chunk
        elif kind == b"IDAT":
            parts.append(chunk)
        elif kind == b"IEND":
            break
    if header is None or not parts:
        raise ValueError(t("这张 PNG 不完整"))
    width, height, bit_depth, color, _comp, _filt, interlace = struct.unpack(">IIBBBBB", header)
    if bit_depth != 8 or interlace != 0 or color not in (2, 6):
        raise ValueError(t("请使用 24 位或 32 位、不交错的 PNG"))
    channels = 4 if color == 6 else 3
    stride = width * channels
    raw = zlib.decompress(b"".join(parts))
    expected = height * (1 + stride)
    if len(raw) < expected:
        raise ValueError(t("这张 PNG 的像素不完整"))
    rows = []
    cursor = 0
    previous = bytearray(stride)
    for _y in range(height):
        filter_type = raw[cursor]
        cursor += 1
        scan = bytearray(raw[cursor:cursor + stride])
        cursor += stride
        recon = bytearray(stride)
        for x in range(stride):
            left = recon[x - channels] if x >= channels else 0
            up = previous[x]
            upper_left = previous[x - channels] if x >= channels else 0
            if filter_type == 0:
                value = scan[x]
            elif filter_type == 1:
                value = (scan[x] + left) & 255
            elif filter_type == 2:
                value = (scan[x] + up) & 255
            elif filter_type == 3:
                value = (scan[x] + ((left + up) // 2)) & 255
            elif filter_type == 4:
                value = (scan[x] + _paeth(left, up, upper_left)) & 255
            else:
                raise ValueError(t("这张 PNG 的扫描行无法读取"))
            recon[x] = value
        previous = recon
        if channels == 3:
            rgba = bytearray(width * 4)
            for x in range(width):
                rgba[x * 4:x * 4 + 3] = recon[x * 3:x * 3 + 3]
                rgba[x * 4 + 3] = 255
            rows.append(rgba)
        else:
            rows.append(recon)
    return width, height, b"".join(rows)


def encode_png(width, height, rgba):
    if len(rgba) != width * height * 4:
        raise ValueError(t("封面像素数量不对"))
    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)
        raw += rgba[y * stride:(y + 1) * stride]

    def chunk(kind, payload):
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )


def texture_rgba(obj_data):
    info = texture_info(obj_data)
    if info["format"] != 5:
        raise ValueError(t(
            "这张封面是压缩格式（{width}×{height}），只能替换 32 位未压缩封面",
            width=info["width"],
            height=info["height"],
        ))
    pixels = obj_data[info["image_at"]:info["image_at"] + info["image_len"]]
    width, height = info["width"], info["height"]
    rgba = bytearray(width * height * 4)
    for y in range(height):
        src = (height - 1 - y) * width * 4
        dst = y * width * 4
        for _x in range(width):
            alpha, red, green, blue = pixels[src:src + 4]
            rgba[dst:dst + 4] = bytes((red, green, blue, alpha))
            src += 4
            dst += 4
    return info, bytes(rgba)


def replace_texture(obj_data, png):
    info, _current = texture_rgba(obj_data)
    width, height, rgba = decode_png(png)
    if (width, height) != (info["width"], info["height"]):
        raise ValueError(t(
            "封面必须是 {width}×{height} 的 PNG，这张是 {got_width}×{got_height}",
            width=info["width"],
            height=info["height"],
            got_width=width,
            got_height=height,
        ))
    argb = bytearray(info["image_len"])
    for y in range(height):
        src = (height - 1 - y) * width * 4
        dst = y * width * 4
        for _x in range(width):
            red, green, blue, alpha = rgba[src:src + 4]
            argb[dst:dst + 4] = bytes((alpha, red, green, blue))
            src += 4
            dst += 4
    start = info["image_at"]
    return obj_data[:start] + bytes(argb) + obj_data[start + info["image_len"]:]


def set_chart_bpm(script, bpm):
    text = script.decode("utf-8")
    updated, count = re.subn(
        r'(<songinfo\b[^>]*\bbpm=")[^"]*(")',
        rf"\g<1>{int(bpm)}\2",
        text,
        count=1,
    )
    if count != 1:
        raise ValueError(t("谱面里没有 bpm 属性"))
    return updated.encode("utf-8")


def bpm_of(script):
    text = script.decode("utf-8", "replace")
    marker = 'bpm="'
    at = text.find(marker)
    if at < 0:
        return ""
    end = text.find('"', at + len(marker))
    return text[at + len(marker):end]


def load_source(path):
    path = Path(path)
    raw = path.read_bytes()
    if raw.startswith(b"UnityWeb"):
        return path.name, raw, 0x4A8C6E93, False
    zip_bytes = up.decrypt_pak(raw)
    dos_time = struct.unpack_from("<I", zip_bytes, 10)[0]
    entries = up.extract_entries(zip_bytes, up.ZIP_PW)
    name, data = entries[0]
    return name, data, dos_time, True


def sibling_preview(path):
    path = Path(path)
    stem = path.stem
    if stem.startswith("preview_"):
        other = path.with_name(stem[len("preview_"):] + path.suffix)
    else:
        other = path.with_name("preview_" + path.name)
    return other if other.is_file() else None


class PackedBundle:
    def __init__(self, path):
        self.path = Path(path)
        self.entry_name, blob, self.dos_time, self.from_pak = load_source(path)
        self.bundle = load_unityweb(blob)
        self.doc = self.bundle["doc"]
        self.names = {path_id: name for name, path_id in container_map(self.doc).items()}
        self.dirty = False

    def commit(self):
        self.bundle["serialized"] = rebuild_serialized(self.doc)
        self.doc = parse_objects(self.bundle["serialized"])
        self.bundle["doc"] = self.doc
        self.names = {path_id: name for name, path_id in container_map(self.doc).items()}

    def bundle_bytes(self):
        self.commit()
        # Unity refuses to load two bundles that still carry the donor song's id.
        self.bundle["cab_name"] = "CAB-" + uuid.uuid4().hex
        return save_unityweb(self.bundle)

    def pak_bytes(self, entry_name=None):
        return build_pak(self.bundle_bytes(), entry_name or self.entry_name, self.dos_time)

    def mono(self):
        return next(obj for obj in self.doc["objects"] if obj["class_id"] == 114)


class Song:
    def __init__(self, path):
        opened = PackedBundle(path)
        preview_names = set(opened.names.values())
        if opened.path.stem.startswith("preview_") or "previewmusicinfo" in preview_names:
            self.preview = opened
            main_path = sibling_preview(opened.path)
            if main_path is None:
                raise ValueError(t("这是预览包，旁边没有正式曲 pak / assetbundle"))
            self.main = PackedBundle(main_path)
        else:
            self.main = opened
            self.preview = None
            other = sibling_preview(opened.path)
            if other is not None:
                try:
                    self.preview = PackedBundle(other)
                except Exception:
                    self.preview = None
        self.opened = opened
        self.path = self.main.path
        mono = self.main.mono()
        self.chart_ids, self.music_id = read_playing(mono, self.main.doc["big_id"])
        self.song_id = self.path.stem.encode("utf-8")
        self.song_name = self.song_id
        self.singer = b""
        self.stars = []
        self.preview_music_id = 0
        self.preview_bpms = []
        self._read_preview()
        self.can_replace_preview = bool(
            self.preview is not None and self.preview.from_pak and self.preview_music_id
        )
        self.replaced = set()
        self.added = set()
        self.deleted = set()

    def song_file_stem(self):
        raw = self._show(self.song_id).strip()
        safe = "".join(ch for ch in raw if ch not in '\\/:*?"<>|')
        if safe:
            return safe
        stem = self.main.path.stem
        if stem.startswith("preview_"):
            stem = stem[len("preview_"):]
        return stem

    def _read_preview(self):
        if self.preview is None:
            return
        info = parse_preview(self.preview.mono()["data"], self.preview.doc["big_id"])
        self.song_id = info["song_id"]
        self.song_name = info["song_name"]
        self.singer = info["singer"]
        self.stars = info["stars"]
        self.preview_music_id = info["music"]
        self.preview_bpms = info["bpms"]

    def _show(self, raw):
        return text_of_bytes(raw) if isinstance(raw, (bytes, bytearray)) else str(raw)

    def rows(self):
        by_id = object_map(self.main.doc)
        rows = []
        for index, path_id in enumerate(self.chart_ids):
            star = self.stars[index] if index < len(self.stars) else None
            if not path_id or path_id not in by_id:
                rows.append({"index": index, "path_id": 0, "name": "", "star": star, "size": 0, "bpm": ""})
                continue
            script = text_of(by_id[path_id])
            rows.append({
                "index": index,
                "path_id": path_id,
                "name": self.main.names.get(path_id, str(path_id)),
                "star": star,
                "size": len(script),
                "bpm": bpm_of(script),
            })
        return rows

    def add_chart(self, index, name, script):
        if index < 0 or index >= len(self.chart_ids) or self.chart_ids[index]:
            raise ValueError(t("这个难度不是空的"))
        cleaned = name.strip()
        if not cleaned or "/" in cleaned or "\\" in cleaned:
            raise ValueError(t("谱面名字不能为空，也不能包含路径"))
        if cleaned in self.main.names.values():
            raise ValueError(t("已经有叫 {name} 的文件", name=cleaned))
        raw = cleaned.encode("utf-8")
        path_id = add_text_asset(self.main.doc, raw, script)
        mono = self.main.mono()
        mono["data"] = set_chart_slot(mono["data"], self.main.doc["big_id"], index, path_id)
        bundle = next(obj for obj in self.main.doc["objects"] if obj["class_id"] == 142)
        bundle["data"] = add_bundle_asset(bundle["data"], self.main.doc["big_id"], raw, path_id)
        self.chart_ids[index] = path_id
        self.added.add(path_id)
        self.deleted.discard(index)
        self.main.dirty = True
        self.main.commit()

    def delete_chart(self, index):
        if index < 0 or index >= len(self.chart_ids) or not self.chart_ids[index]:
            raise ValueError(t("这个难度没有谱面"))
        path_id = self.chart_ids[index]
        mono = self.main.mono()
        mono["data"] = clear_chart_slot(mono["data"], self.main.doc["big_id"], index)
        bundle = next(obj for obj in self.main.doc["objects"] if obj["class_id"] == 142)
        bundle["data"] = remove_bundle_asset(bundle["data"], self.main.doc["big_id"], path_id)
        self.chart_ids[index] = 0
        self.replaced.discard(path_id)
        self.added.discard(path_id)
        self.deleted.add(index)
        self.main.dirty = True
        self.main.commit()
        if self.preview is None:
            return
        # star < 0 is how an official song stays out of a difficulty it has no chart for.
        stars = [int(star) for star in self.stars]
        while len(stars) < max(3, len(self.chart_ids)):
            stars.append(-1)
        stars[index] = -1
        self.apply_info(self.song_id, self.song_name, self.singer, stars, [])

    def replace(self, path_id, script):
        obj = object_map(self.main.doc)[path_id]
        obj["data"] = replace_script(obj["data"], script)
        self.replaced.add(path_id)
        self.main.dirty = True
        self.main.commit()

    def replace_main_audio(self, audio):
        obj = object_map(self.main.doc)[self.music_id]
        obj["data"] = replace_audio(obj["data"], audio)
        self.main.dirty = True
        self.main.commit()

    def rename_charts(self, names):
        current = dict(self.main.names)
        finals = dict(current)
        for path_id, name in names.items():
            if path_id not in current:
                raise ValueError(t("没有这个谱面"))
            cleaned = name.strip()
            if not cleaned or "/" in cleaned or "\\" in cleaned:
                raise ValueError(t("谱面名字不能为空，也不能包含路径"))
            finals[path_id] = cleaned
        if finals == current:
            return
        if len(set(finals.values())) != len(finals):
            raise ValueError(t("谱面名字重复"))
        bundle = next(obj for obj in self.main.doc["objects"] if obj["class_id"] == 142)
        raw_names = {path_id: name.encode("utf-8") for path_id, name in finals.items() if name != current.get(path_id)}
        bundle["data"] = rewrite_container_keys(bundle["data"], self.main.doc["big_id"], raw_names)
        for path_id, raw in raw_names.items():
            chart = object_map(self.main.doc)[path_id]
            chart["data"] = set_asset_name(chart["data"], raw)
        self.main.dirty = True
        self.main.commit()

    def replace_preview_audio(self, audio):
        if not self.can_replace_preview or not self.preview_music_id:
            raise ValueError(t("旁边没有 preview pak，不能替换预览音频"))
        obj = object_map(self.preview.doc)[self.preview_music_id]
        obj["data"] = replace_audio(obj["data"], audio)
        self.preview.dirty = True
        self.preview.commit()
        self._read_preview()

    def cover_object(self):
        if self.preview is None:
            raise ValueError(t("旁边没有预览包，封面在 preview 里"))
        textures = [obj for obj in self.preview.doc["objects"] if obj["class_id"] == 28]
        for obj in textures:
            name, _pos = eb.read_string(obj["data"], 0)
            if name == b"song_info":
                return obj
        if textures:
            return textures[0]
        raise ValueError(t("预览包里没有封面"))

    def cover_label(self):
        try:
            info = texture_info(self.cover_object()["data"])
        except ValueError:
            return ""
        return f"{info['width']}×{info['height']}"

    def export_cover_png(self):
        _info, rgba = texture_rgba(self.cover_object()["data"])
        info = texture_info(self.cover_object()["data"])
        return encode_png(info["width"], info["height"], rgba)

    def replace_cover(self, png):
        obj = self.cover_object()
        obj["data"] = replace_texture(obj["data"], png)
        self.preview.dirty = True
        self.preview.commit()

    def _rename_root(self, packed, go_name, key_name):
        go = next(obj for obj in packed.doc["objects"] if obj["class_id"] == 1)
        renamed = set_gameobject_name(go["data"], go_name)
        key_text = key_name.decode("utf-8")
        if renamed == go["data"] and packed.names.get(go["path_id"]) == key_text:
            return
        go["data"] = renamed
        bundle = next(obj for obj in packed.doc["objects"] if obj["class_id"] == 142)
        bundle["data"] = rewrite_container_keys(
            bundle["data"], packed.doc["big_id"], {go["path_id"]: key_name}
        )
        packed.dirty = True
        packed.commit()

    def sync_names(self):
        """Point the bundle root at the song id. The game loads that object."""
        raw = self.song_id if isinstance(self.song_id, (bytes, bytearray)) else str(self.song_id).encode("utf-8")
        if not raw:
            return
        key = raw.decode("utf-8", "replace").lower().encode("utf-8")
        self._rename_root(self.main, bytes(raw), key)
        if self.preview is not None:
            self._rename_root(self.preview, b"preview_" + bytes(raw), b"preview_" + key)

    def apply_info(self, song_id, song_name, singer, stars, bpms):
        if self.preview is None:
            raise ValueError(t("旁边没有预览包，歌曲信息写在 preview 里"))
        stored_stars = [int(star) for star in stars]
        listed = max((index + 1 for index, star in enumerate(stored_stars) if star >= 0), default=0)
        info_changed = (
            song_id != self.song_id
            or song_name != self.song_name
            or singer != self.singer
            or stored_stars != [int(star) for star in self.stars]
            or listed > len(self.preview_bpms)
        )
        if info_changed:
            info_obj = self.preview.mono()
            info_obj["data"] = rewrite_preview(
                info_obj["data"], self.preview.doc["big_id"], song_id, song_name, singer, stars, []
            )
            self.preview.dirty = True
            self.preview.commit()
            self._read_preview()
        self.sync_names()
        for index, path_id in enumerate(self.chart_ids):
            if not path_id or index >= len(bpms) or bpms[index] is None:
                continue
            chart = object_map(self.main.doc)[path_id]
            chart["data"] = replace_script(chart["data"], set_chart_bpm(text_of(chart), bpms[index]))
            self.main.dirty = True
        if self.main.dirty:
            self.main.commit()

    def audio_bytes(self, which):
        if which == "main":
            return eb.source_bytes(object_map(self.main.doc)[self.music_id]["data"], 83) or b""
        if self.preview is None or not self.preview_music_id:
            return b""
        return eb.source_bytes(object_map(self.preview.doc)[self.preview_music_id]["data"], 83) or b""

    def audio_size(self, which):
        return len(self.audio_bytes(which))

    def save_pair(self, chosen, as_pak):
        self.sync_names()
        chosen = Path(chosen)
        ext = ".pak" if as_pak else ".assetbundle"
        folder = chosen.parent
        song = self.song_file_stem()
        written = []
        blob = self.main.pak_bytes(chosen.stem + ".assetbundle") if as_pak else self.main.bundle_bytes()
        chosen.write_bytes(blob)
        written.append(chosen)
        if self.preview is not None and self.preview.dirty:
            preview_path = folder / f"preview_{song}{ext}"
            blob = self.preview.pak_bytes(preview_path.stem + ".assetbundle") if as_pak else self.preview.bundle_bytes()
            preview_path.write_bytes(blob)
            written.append(preview_path)
        return written


# ---------------------------------------------------------------------------
# UI Preferences Persistence (ui_config.json) & Windows Helpers
# ---------------------------------------------------------------------------


def _config_path() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "ui_config.json"
    return ROOT / "ui_config.json"


def load_ui_config() -> dict[str, str]:
    default_lang = "zh" if i18n._display_language_is_chinese() else "en"
    cfg = {"theme": "light", "lang": default_lang}
    path = _config_path()
    try:
        if path.is_file():
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                if raw.get("theme") in ("light", "dark"):
                    cfg["theme"] = raw["theme"]
                if raw.get("lang") in ("zh", "en"):
                    cfg["lang"] = raw["lang"]
    except Exception:
        pass
    return cfg


def save_ui_config(cfg: dict[str, str]) -> None:
    path = _config_path()
    try:
        path.write_text(
            json.dumps({"theme": cfg["theme"], "lang": cfg["lang"]}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass


def _apply_windows_dwm_style(window, dark: bool) -> None:
    """Apply subtle Windows 11 rounded corners and sync native surface color with theme."""
    if sys.platform != "win32" or window is None:
        return
    native = getattr(window, "native", None)
    if native is None:
        return
    try:
        hwnd = int(native.Handle.ToInt64())
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        dwm.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        # DWMWA_USE_IMMERSIVE_DARK_MODE (20) & DWMWA_WINDOW_CORNER_PREFERENCE (33 = DWMWCP_ROUND = 2)
        dark_val = ctypes.c_int(1 if dark else 0)
        round_val = ctypes.c_int(2)
        dwm(hwnd, 20, ctypes.byref(dark_val), 4)
        dwm(hwnd, 33, ctypes.byref(round_val), 4)
    except Exception:
        pass
    try:
        from System import Func, Object
        from System.Drawing import ColorTranslator

        bg_hex = "#0E0F11" if dark else "#F2F2EE"

        def _set_bg():
            native.BackColor = ColorTranslator.FromHtml(bg_hex)
            if hasattr(native, "browser") and getattr(native.browser, "webview", None) is not None:
                native.browser.webview.DefaultBackgroundColor = ColorTranslator.FromHtml(bg_hex)
            return None

        if getattr(native, "InvokeRequired", False):
            native.Invoke(Func[Object](_set_bg))
        else:
            _set_bg()
    except Exception:
        pass


def _first_dialog_path(result) -> str | None:
    if not result:
        return None
    if isinstance(result, str):
        return result
    if isinstance(result, (list, tuple)) and len(result) > 0:
        return str(result[0])
    return None


# ---------------------------------------------------------------------------
# PyWebView API Bridge (Thread-Safe, Non-Blocking, Native Dialogs & DnD)
# ---------------------------------------------------------------------------


class Api:
    """Exposed to JavaScript via window.pywebview.api. Private attrs start with '_'."""

    def __init__(self, config: dict[str, str]):
        self._config = dict(config)
        self._window = None
        self._song: Song | None = None
        self._lock = threading.RLock()
        self._busy = False
        self._player = None
        self._playing_which: str | None = None
        self._is_maximized = False
        self._edit_rev = 0
        self._saved_rev = 0
        self._last_dir = str(ROOT.parent)
        self._cover_cache_key: tuple[int, int] | None = None
        self._cover_cache_url: str = ""
        self._picker_lock = threading.Lock()
        self._picker_event: threading.Event | None = None
        self._picker_req_id: str | None = None
        self._picker_result: dict | None = None

    def _attach_window(self, window) -> None:
        self._window = window

    def _emit(self, event_name: str, payload: dict) -> None:
        win = self._window
        if win is None:
            return
        try:
            name_js = json.dumps(event_name, ensure_ascii=False)
            data_js = json.dumps(payload, ensure_ascii=False)
            win.run_js(f"window.__onBackendEvent && window.__onBackendEvent({name_js}, {data_js});")
        except Exception:
            pass

    def _emit_toast(self, kind: str, title: str, detail: str = "") -> None:
        self._emit("toast", {"type": kind, "title": title, "detail": detail})

    def _emit_busy(self, active: bool, label: str = "") -> None:
        self._busy = active
        self._emit("busy", {"active": active, "label": label})

    def _emit_state(self, select_index: int | None = None) -> None:
        payload = self._build_state()
        if select_index is not None:
            payload["selectIndex"] = select_index
        self._emit("state", payload)

    @staticmethod
    def _parse_file_types(file_types: tuple[str, ...]) -> list[dict]:
        parsed: list[dict] = []
        for raw in file_types or ():
            label = str(raw).strip()
            if not label:
                continue
            exts: list[str] = []
            m = re.search(r"\(([^()]+)\)", label)
            if m:
                tokens = [tok.strip().lower() for tok in m.group(1).split(";") if tok.strip()]
                if any(tok in ("*.*", "*") for tok in tokens):
                    exts = []
                else:
                    for tok in tokens:
                        if tok.startswith("*."):
                            exts.append(tok[1:])
                        elif tok.startswith("."):
                            exts.append(tok)
            parsed.append({"label": label, "exts": exts})
        if not parsed:
            parsed.append({"label": f"{t('全部')} (*.*)", "exts": []})
        return parsed

    @staticmethod
    def _list_windows_drives() -> list[dict]:
        drives: list[dict] = []
        if sys.platform != "win32":
            return [{"letter": "/", "path": "/", "label": "/"}]
        try:
            k32 = ctypes.windll.kernel32
            mask = int(k32.GetLogicalDrives())
            for i in range(26):
                if not (mask & (1 << i)):
                    continue
                letter = chr(ord("A") + i)
                root = f"{letter}:\\"
                dtype = int(k32.GetDriveTypeW(root))
                if dtype not in (2, 3, 4, 6):
                    continue
                vol_name = ""
                if dtype in (2, 3, 6):
                    try:
                        buf = ctypes.create_unicode_buffer(128)
                        if k32.GetVolumeInformationW(root, buf, 128, None, None, None, None, 0):
                            vol_name = buf.value.strip()
                    except Exception:
                        vol_name = ""
                drives.append({
                    "letter": f"{letter}:",
                    "path": root,
                    "label": vol_name,
                    "driveType": dtype,
                })
        except Exception:
            pass
        return drives

    @staticmethod
    def _get_user_shell_folder(reg_name: str, fallback: Path) -> Path:
        if sys.platform == "win32":
            try:
                import winreg

                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
                ) as key:
                    raw, _ = winreg.QueryValueEx(key, reg_name)
                    if raw:
                        expanded = Path(os.path.expandvars(str(raw)))
                        if expanded.is_dir():
                            return expanded
            except Exception:
                pass
        return fallback

    def browse_fs(
        self,
        path: str | None = None,
        exts: list[str] | None = None,
        mode: str = "open",
    ) -> dict:
        """Browse local folders & filtered files for the built-in WebUI picker."""
        drives = self._list_windows_drives()
        ext_set = {str(e).lower() for e in (exts or []) if str(e).strip()}

        places: list[dict] = []
        seen_places: set[str] = set()

        def _add_place(key_label: str, p: Path | None) -> None:
            if p is None:
                return
            try:
                rp = p.resolve()
                if not rp.is_dir():
                    return
                low = str(rp).lower()
                if low in seen_places:
                    return
                seen_places.add(low)
                places.append({"labelKey": key_label, "path": str(rp)})
            except OSError:
                pass

        for cand_music in (
            ROOT.parent / "TopStar2" / "Music",
            ROOT.parent.parent / "TopStar2" / "Music",
        ):
            if cand_music.is_dir():
                _add_place("TopStar2 曲库", cand_music)
                break
        if self._last_dir and os.path.isdir(self._last_dir):
            _add_place("当前目录", Path(self._last_dir))
        _add_place("工具所在目录", ROOT.parent)
        home = Path.home()
        _add_place("桌面", self._get_user_shell_folder("Desktop", home / "Desktop"))
        _add_place(
            "下载",
            self._get_user_shell_folder("{374DE290-123F-4565-9164-39C4925E467B}", home / "Downloads"),
        )
        _add_place("文档", self._get_user_shell_folder("Personal", home / "Documents"))

        raw = (path or "").strip()
        if raw == "__computer__":
            return {
                "ok": True,
                "isComputer": True,
                "path": "",
                "parent": "",
                "breadcrumbs": [],
                "places": places,
                "drives": drives,
                "entries": [
                    {
                        "name": f"{d['label']} ({d['letter']})" if d["label"] else d["letter"],
                        "path": d["path"],
                        "isDir": True,
                        "isDrive": True,
                        "sizeText": "",
                        "ext": "",
                    }
                    for d in drives
                ],
                "errorCode": "",
            }

        target: Path | None = None
        if raw:
            cand = Path(raw)
            if cand.is_dir():
                target = cand.resolve()
            elif cand.is_file() and cand.parent.is_dir():
                target = cand.parent.resolve()
            else:
                return {"ok": False, "code": "not_found", "path": raw}
        else:
            if self._last_dir and os.path.isdir(self._last_dir):
                target = Path(self._last_dir).resolve()
            elif ROOT.parent.is_dir():
                target = ROOT.parent.resolve()
            elif drives:
                target = Path(drives[0]["path"])
            else:
                target = home

        skip_names = {
            "$recycle.bin",
            "system volume information",
            "config.msi",
            "recovery",
            "msocache",
            "$windows.~bt",
            "$windows.~ws",
        }
        folder_entries: list[dict] = []
        file_entries: list[dict] = []
        error_code = ""
        try:
            with os.scandir(target) as it:
                for entry in it:
                    name = entry.name
                    if not name or name.lower() in skip_names or name.startswith("."):
                        continue
                    try:
                        is_dir = entry.is_dir(follow_symlinks=True)
                    except OSError:
                        continue
                    if is_dir:
                        folder_entries.append({
                            "name": name,
                            "path": entry.path,
                            "isDir": True,
                            "isDrive": False,
                            "sizeText": "",
                            "ext": "",
                        })
                    elif mode != "folder":
                        ext = Path(name).suffix.lower()
                        if ext_set and ext not in ext_set:
                            continue
                        try:
                            sz = entry.stat().st_size
                            sz_text = format_size(sz)
                        except OSError:
                            sz_text = ""
                        file_entries.append({
                            "name": name,
                            "path": entry.path,
                            "isDir": False,
                            "isDrive": False,
                            "sizeText": sz_text,
                            "ext": ext.lstrip(".").upper(),
                        })
        except PermissionError:
            error_code = "access_denied"
        except OSError:
            error_code = "read_error"

        folder_entries.sort(key=lambda e: e["name"].lower())
        file_entries.sort(key=lambda e: e["name"].lower())

        breadcrumbs: list[dict] = []
        parts = target.parts
        if parts:
            acc = Path(parts[0])
            breadcrumbs.append({"label": parts[0].rstrip("\\") or parts[0], "path": str(acc)})
            for part in parts[1:]:
                acc = acc / part
                breadcrumbs.append({"label": part, "path": str(acc)})

        parent_str = str(target.parent) if target.parent != target else "__computer__"
        return {
            "ok": True,
            "isComputer": False,
            "path": str(target),
            "parent": parent_str,
            "breadcrumbs": breadcrumbs,
            "places": places,
            "drives": drives,
            "entries": folder_entries + file_entries,
            "errorCode": error_code,
        }

    def check_save_target(self, directory: str, filename: str, default_ext: str = "") -> dict:
        """Resolve save path and report whether the target file already exists."""
        d_str = (directory or "").strip()
        f_str = (filename or "").strip()
        if not d_str or d_str == "__computer__" or not os.path.isdir(d_str):
            return {"ok": False, "code": "not_dir"}
        if not f_str or any(ch in f_str for ch in '\\/:*?"<>|'):
            return {"ok": False, "code": "invalid_name"}
        p = Path(d_str) / f_str
        if default_ext and not p.suffix:
            ext = default_ext if default_ext.startswith(".") else "." + default_ext
            p = Path(str(p) + ext)
        return {
            "ok": True,
            "path": str(p.resolve()),
            "filename": p.name,
            "exists": p.is_file(),
        }

    def resolve_file_picker(self, req_id: str, payload: dict | None = None) -> dict:
        """Complete a pending in-app file/folder picker request."""
        if not req_id or req_id != self._picker_req_id:
            return {"ok": False}
        self._picker_result = dict(payload or {})
        ev = self._picker_event
        if ev is not None:
            ev.set()
        return {"ok": True}

    def _open_native_file_dialog(
        self,
        dialog_type: int,
        directory: str = "",
        allow_multiple: bool = False,
        save_filename: str = "",
        file_types: tuple[str, ...] = (),
    ):
        win = self._window
        if win is None:
            return None
        chosen_dir = directory or self._last_dir
        if not chosen_dir or not os.path.isdir(chosen_dir):
            chosen_dir = str(ROOT.parent)

        def _invoke_dialog():
            return win.create_file_dialog(
                dialog_type,
                directory=chosen_dir,
                allow_multiple=allow_multiple,
                save_filename=save_filename,
                file_types=file_types,
            )

        native = getattr(win, "native", None)
        if native is not None and getattr(native, "InvokeRequired", False):
            try:
                from System import Action

                done = threading.Event()
                box = [None]

                def _sta_call():
                    try:
                        if not getattr(native, "IsDisposed", False):
                            box[0] = _invoke_dialog()
                    finally:
                        done.set()

                native.BeginInvoke(Action(_sta_call))
                done.wait()
                return box[0]
            except Exception:
                pass
        return _invoke_dialog()

    def _open_file_dialog(
        self,
        dialog_type: int,
        directory: str = "",
        allow_multiple: bool = False,
        save_filename: str = "",
        file_types: tuple[str, ...] = (),
    ):
        """Open smooth built-in WebUI file/folder picker (bypasses Windows 10 1000Hz drag lag)."""
        win = self._window
        if win is None:
            return None
        chosen_dir = directory or self._last_dir
        if not chosen_dir or not os.path.isdir(chosen_dir):
            chosen_dir = str(ROOT.parent)

        save_enum = self._dialog_enum("SAVE")
        folder_enum = self._dialog_enum("FOLDER")
        if dialog_type == save_enum:
            mode = "save"
        elif dialog_type == folder_enum:
            mode = "folder"
        else:
            mode = "open"

        if not self._picker_lock.acquire(blocking=False):
            return None

        use_native = False
        chosen_path: str | None = None
        try:
            req_id = uuid.uuid4().hex
            ev = threading.Event()
            self._picker_req_id = req_id
            self._picker_event = ev
            self._picker_result = None

            self._emit("file_picker_open", {
                "reqId": req_id,
                "mode": mode,
                "directory": chosen_dir,
                "saveFilename": save_filename or "",
                "filters": self._parse_file_types(file_types),
            })
            ev.wait()
            res = self._picker_result or {}
            if res.get("useNative"):
                use_native = True
            elif not res.get("cancelled") and res.get("path"):
                chosen_path = str(res["path"])
        finally:
            self._picker_event = None
            self._picker_req_id = None
            self._picker_result = None
            self._picker_lock.release()

        if use_native:
            return self._open_native_file_dialog(
                dialog_type,
                directory=chosen_dir,
                allow_multiple=allow_multiple,
                save_filename=save_filename,
                file_types=file_types,
            )
        if chosen_path:
            return (chosen_path,)
        return None

    def _dialog_enum(self, name: str) -> int:
        import webview

        fd = getattr(webview, "FileDialog", None)
        if fd is not None and hasattr(fd, name):
            return getattr(fd, name)
        return getattr(webview, f"{name}_DIALOG")

    def _cover_data_url(self, song: Song) -> str:
        if not song.cover_label():
            return ""
        try:
            obj = song.cover_object()
            key = (id(song), hash(obj["data"]))
            if self._cover_cache_key == key and self._cover_cache_url:
                return self._cover_cache_url
            png = song.export_cover_png()
            url = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
            self._cover_cache_key = key
            self._cover_cache_url = url
            return url
        except Exception:
            return ""

    def _build_state(self) -> dict:
        with self._lock:
            song = self._song
            if song is None:
                return {
                    "loaded": False,
                    "sourceName": "",
                    "sourcePath": "",
                    "fromPak": False,
                    "hasPreview": False,
                    "canReplacePreview": False,
                    "hasCover": False,
                    "coverLabel": "",
                    "coverUrl": "",
                    "songId": "",
                    "songName": "",
                    "singer": "",
                    "mainAudioSize": "",
                    "previewAudioSize": "",
                    "isDirty": False,
                    "rows": [],
                    "playing": self._playing_which,
                }
            cover_label = song.cover_label()
            raw_rows = song.rows()
            rows_out = []
            for row in raw_rows:
                idx = row["index"]
                path_id = row["path_id"]
                level = level_from_star(row["star"])
                if path_id:
                    if path_id in song.replaced:
                        status = "replaced"
                    elif path_id in song.added:
                        status = "added"
                    else:
                        status = "normal"
                else:
                    status = "deleted" if idx in song.deleted else "empty"
                rows_out.append({
                    "index": idx,
                    "pathId": path_id,
                    "name": row["name"],
                    "level": "" if level is None else str(level),
                    "starRaw": -1 if row["star"] in (None, -1) else int(row["star"]),
                    "bpm": "" if not row["bpm"] else str(row["bpm"]),
                    "size": row["size"],
                    "sizeText": format_size(row["size"]),
                    "status": status,
                })
            has_pak = any(
                b is not None and b.from_pak for b in (song.main, song.preview)
            )
            return {
                "loaded": True,
                "sourceName": song.path.name,
                "sourcePath": str(song.path),
                "fromPak": bool(song.main.from_pak),
                "canUnpack": has_pak,
                "hasPreview": song.preview is not None,
                "canReplacePreview": bool(song.can_replace_preview),
                "hasCover": bool(cover_label),
                "coverLabel": cover_label,
                "coverUrl": self._cover_data_url(song) if cover_label else "",
                "songId": song._show(song.song_id),
                "songName": song._show(song.song_name),
                "singer": song._show(song.singer),
                "mainAudioSize": format_size(song.audio_size("main")),
                "previewAudioSize": format_size(song.audio_size("preview")) if song.can_replace_preview else "",
                "isDirty": self._edit_rev != self._saved_rev,
                "rows": rows_out,
                "playing": self._playing_which,
            }

    # --- Lifecycle & Preferences ---

    def get_initial_state(self) -> dict:
        return {
            "theme": self._config["theme"],
            "lang": self._config["lang"],
            "translations": i18n.get_translations(self._config["lang"]),
            "state": self._build_state(),
            "maximized": self._is_maximized,
        }

    def set_theme(self, theme: str) -> dict:
        if theme not in ("light", "dark"):
            theme = "light"
        self._config["theme"] = theme
        save_ui_config(self._config)
        _apply_windows_dwm_style(self._window, dark=(theme == "dark"))
        return {"ok": True, "theme": theme}

    def set_language(self, lang: str) -> dict:
        if lang not in ("zh", "en"):
            lang = "zh"
        self._config["lang"] = lang
        i18n.set_chinese(lang == "zh")
        save_ui_config(self._config)
        if self._window is not None:
            try:
                self._window.set_title(t("TopStar2 Studio"))
            except Exception:
                pass
        return {
            "ok": True,
            "lang": lang,
            "translations": i18n.get_translations(lang),
            "state": self._build_state(),
        }

    # --- Frameless Window Controls ---

    def win_minimize(self) -> None:
        if self._window is not None:
            self._window.minimize()

    def win_toggle_maximize(self) -> dict:
        win = self._window
        if win is None:
            return {"maximized": False}
        native = getattr(win, "native", None)
        if self._is_maximized:
            win.restore()
            self._is_maximized = False
        else:
            # Keep frameless maximized window above Windows taskbar on single & multi-monitor setups
            if native is not None:
                try:
                    import System.Windows.Forms as WinForms
                    from System import Func, Object
                    from System.Drawing import Rectangle

                    def _set_bounds():
                        scr = WinForms.Screen.FromHandle(native.Handle)
                        wa = scr.WorkingArea
                        bd = scr.Bounds
                        native.MaximizedBounds = Rectangle(
                            wa.X - bd.X, wa.Y - bd.Y, wa.Width, wa.Height
                        )
                        return None

                    if getattr(native, "InvokeRequired", False):
                        native.Invoke(Func[Object](_set_bounds))
                    else:
                        _set_bounds()
                except Exception:
                    pass
            win.maximize()
            self._is_maximized = True
        return {"maximized": self._is_maximized}

    def win_close(self) -> None:
        ev = self._picker_event
        if ev is not None:
            self._picker_result = {"cancelled": True}
            ev.set()
        self.stop_audio()
        if self._window is not None:
            self._window.destroy()

    def get_window_rect(self) -> dict:
        win = self._window
        if win is None:
            return {"x": 0, "y": 0, "width": 1020, "height": 700, "maximized": False}
        return {
            "x": int(win.x),
            "y": int(win.y),
            "width": int(win.width),
            "height": int(win.height),
            "maximized": self._is_maximized,
        }

    def set_window_rect(self, x: int, y: int, width: int, height: int) -> None:
        win = self._window
        if win is None or self._is_maximized:
            return
        min_w, min_h = 1020, 660
        width = max(min_w, int(width))
        height = max(min_h, int(height))
        x = int(x)
        y = int(y)
        native = getattr(win, "native", None)
        if sys.platform == "win32" and native is not None:
            try:
                scale = float(getattr(native, "_scale", 1.0))
                hwnd = int(native.Handle.ToInt64())
                SWP_NOZORDER = 0x0004
                SWP_NOACTIVATE = 0x0010
                ctypes.windll.user32.SetWindowPos(
                    hwnd,
                    None,
                    int(round(x * scale)),
                    int(round(y * scale)),
                    int(round(width * scale)),
                    int(round(height * scale)),
                    SWP_NOZORDER | SWP_NOACTIVATE,
                )
                return
            except Exception:
                pass
        win.move(x, y)
        win.resize(width, height)

    # --- Drag & Drop + Open Song ---

    def _choose_dropped_path(self, paths: list[str]) -> str | None:
        chosen = None
        for path in paths:
            name = Path(path).name.lower()
            if not name.endswith((".pak", ".assetbundle")):
                continue
            if not name.startswith("preview_"):
                return path
            if chosen is None:
                chosen = path
        return chosen

    def _on_dom_drop(self, event: dict) -> None:
        """Bound to window.dom.document.events.drop; extracts real Windows paths via pywebviewFullPath."""
        self._emit("drop_end", {})
        if not isinstance(event, dict):
            return
        dt = event.get("dataTransfer") or {}
        files = dt.get("files") or []
        paths = [
            f["pywebviewFullPath"]
            for f in files
            if isinstance(f, dict) and f.get("pywebviewFullPath")
        ]
        if not paths:
            return
        chosen = self._choose_dropped_path(paths)
        if chosen is None:
            self._emit_toast("error", t("打不开"), t("请把 pak 或 assetbundle 拖进来。"))
            return
        with self._lock:
            has_loaded = self._song is not None
        if has_loaded:
            self._emit("drop_pack_request", {"path": chosen})
        else:
            self._load_song_async(chosen)

    def _open_dropped(self, paths: list[str]) -> None:
        chosen = self._choose_dropped_path(paths)
        if chosen is None:
            self._emit_toast("error", t("打不开"), t("请把 pak 或 assetbundle 拖进来。"))
            return
        self._load_song_async(chosen)

    def load_dropped_path(self, path: str) -> dict:
        if self._busy or not path:
            return {"ok": False}
        self._load_song_async(path)
        return {"ok": True}

    def open_file(self) -> dict:
        if self._busy:
            return {"ok": False}
        result = self._open_file_dialog(
            self._dialog_enum("OPEN"),
            file_types=(
                "TopStar (*.pak;*.assetbundle)",
                f"{t('全部')} (*.*)",
            ),
        )
        path = _first_dialog_path(result)
        if not path:
            return {"ok": False, "cancelled": True}
        self._load_song_async(path)
        return {"ok": True}

    def _load_song_async(self, path: str) -> None:
        if self._busy:
            return

        def _worker():
            self._emit_busy(True, t("加载中…"))
            try:
                self.stop_audio()
                song = Song(path)
                with self._lock:
                    self._song = song
                    self._edit_rev = 0
                    self._saved_rev = 0
                    self._cover_cache_key = None
                    self._cover_cache_url = ""
                    self._last_dir = str(song.path.parent)
                self._emit("audio_reset", {})
                self._emit_state(select_index=0 if song.rows() else None)
                self._emit_toast("success", t("曲包已加载"), song.path.name)
            except Exception as exc:
                self._emit_toast("error", t("打不开"), str(exc))
            finally:
                self._emit_busy(False)

        threading.Thread(target=_worker, daemon=True).start()

    # --- Unpack PAK ---

    def unpack_paks(self) -> dict:
        if self._busy:
            return {"ok": False}
        with self._lock:
            song = self._song
            if song is None:
                self._emit_toast("error", t("还没有打开"), t("先打开要解包的 pak。"))
                return {"ok": False}
            paths = []
            for bundle in (song.main, song.preview):
                if bundle is None or not bundle.from_pak:
                    continue
                if bundle.path not in paths:
                    paths.append(bundle.path)
        if not paths:
            self._emit_toast("error", t("不用解包"), t("当前打开的已经是 assetbundle。"))
            return {"ok": False}

        def _worker():
            self._emit_busy(True, t("解包中…"))
            try:
                written, errors = unpack_bundles(paths)
                lines = [str(p) for p in written]
                if errors:
                    if lines:
                        lines.append("")
                    lines.extend(errors)
                if not lines:
                    self._emit_toast("error", t("没有解出来"), t("没有写出 assetbundle。"))
                    return
                if errors:
                    self._emit_toast("error", t("有的包没解开"), "\n".join(lines))
                else:
                    self._emit_toast("success", t("解包完成"), "\n".join(lines))
            except Exception as exc:
                self._emit_toast("error", t("有的包没解开"), str(exc))
            finally:
                self._emit_busy(False)

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True}

    # --- Song Metadata & Difficulty Inline Editing ---

    def _bytes_from_field(self, song: Song, current, text: str) -> bytes:
        if text == song._show(current):
            return current if isinstance(current, (bytes, bytearray)) else text.encode("utf-8")
        return text.encode("utf-8")

    def _parse_draft_levels(self, song: Song, draft: dict):
        rows = song.rows()
        draft_levels = draft.get("levels") or []
        names = []
        stars = []
        bpms = []
        for i, row in enumerate(rows):
            entry = draft_levels[i] if i < len(draft_levels) and isinstance(draft_levels[i], dict) else {}
            name_text = str(entry.get("name", row["name"] or "")).strip()
            level_default = "" if level_from_star(row["star"]) is None else str(level_from_star(row["star"]))
            star_text = str(entry.get("level", level_default)).strip()
            bpm_text = str(entry.get("bpm", row["bpm"] or "")).strip()
            names.append(name_text)
            try:
                if star_text:
                    stars.append(star_from_level(star_text))
                elif row["path_id"]:
                    stars.append(-1 if row["star"] in (None, -1) else int(row["star"]))
                else:
                    stars.append(-1)
                bpms.append(int(bpm_text) if bpm_text else None)
            except ValueError as exc:
                if str(exc) == t("星级从 1 开始"):
                    raise
                raise ValueError(t("星级和 BPM 要填整数")) from exc
        return names, stars, bpms

    def _has_pending_info(self, song: Song, draft: dict) -> bool:
        song_id_text = str(draft.get("songId", song._show(song.song_id)))
        song_name_text = str(draft.get("songName", song._show(song.song_name)))
        singer_text = str(draft.get("singer", song._show(song.singer)))
        if song_id_text != song._show(song.song_id):
            return True
        if song_name_text != song._show(song.song_name):
            return True
        if singer_text != song._show(song.singer):
            return True
        names, stars, bpms = self._parse_draft_levels(song, draft)
        for row, name, star, bpm in zip(song.rows(), names, stars, bpms):
            shown = -1 if row["star"] in (None, -1) else int(row["star"])
            bpm_changed = bpm is not None and str(bpm) != str(row["bpm"])
            if row["path_id"] and name != row["name"]:
                return True
            if star != shown or bpm_changed:
                return True
        return False

    def _apply_info_locked(self, song: Song, draft: dict) -> None:
        song_id_text = str(draft.get("songId", song._show(song.song_id)))
        song_name_text = str(draft.get("songName", song._show(song.song_name)))
        singer_text = str(draft.get("singer", song._show(song.singer)))
        names, stars, bpms = self._parse_draft_levels(song, draft)
        rows = song.rows()
        meta = (
            song_id_text != song._show(song.song_id)
            or song_name_text != song._show(song.song_name)
            or singer_text != song._show(song.singer)
        )
        for row, star, bpm in zip(rows, stars, bpms):
            if not row["path_id"]:
                continue
            shown = -1 if row["star"] in (None, -1) else int(row["star"])
            bpm_changed = bpm is not None and str(bpm) != str(row["bpm"])
            if star != shown or bpm_changed:
                meta = True
        listed = max((index + 1 for index, star in enumerate(stars) if star >= 0), default=0)
        if song.preview is not None and listed > len(song.preview_bpms):
            meta = True
        if meta and song.preview is None:
            raise ValueError(t("旁边没有预览包，歌曲信息写在 preview 里"))

        rename_map = {
            row["path_id"]: name
            for row, name in zip(rows, names)
            if row["path_id"] and name
        }
        before_dirty = song.main.dirty or (song.preview.dirty if song.preview else False)
        song.rename_charts(rename_map)
        if meta:
            song.apply_info(
                self._bytes_from_field(song, song.song_id, song_id_text),
                self._bytes_from_field(song, song.song_name, song_name_text),
                self._bytes_from_field(song, song.singer, singer_text),
                stars,
                bpms,
            )
        after_dirty = song.main.dirty or (song.preview.dirty if song.preview else False)
        if after_dirty or before_dirty or meta:
            self._edit_rev += 1

    def apply_info(self, draft: dict) -> dict:
        if self._busy:
            return {"ok": False}
        with self._lock:
            song = self._song
            if song is None:
                return {"ok": False}
            try:
                self._apply_info_locked(song, draft or {})
            except Exception as exc:
                self._emit_toast("error", t("没有写上"), str(exc))
                return {"ok": False, "error": str(exc)}
            state = self._build_state()
        self._emit_toast("success", t("歌曲信息已应用"))
        return {"ok": True, "state": state}

    # --- Audio Data (HTML5 WebView2 Player with Play/Pause/Seek) & ffplay Fallback ---

    def get_audio_data(self, which: str) -> dict:
        if which not in ("main", "preview"):
            return {"ok": False}
        with self._lock:
            song = self._song
            if song is None:
                return {"ok": False}
            audio = song.audio_bytes(which)
        if not audio:
            self._emit_toast("error", t("没有音频"), t("这个包里没有这段音频。"))
            return {"ok": False}
        suffix = _audio_suffix(audio)
        if suffix is None:
            self._emit_toast("error", t("不能播放"), t("这段音频不是 Ogg 或 Wav。"))
            return {"ok": False}
        mime = "audio/ogg" if suffix == ".ogg" else "audio/wav"
        self.stop_audio(emit=False)
        return {
            "ok": True,
            "which": which,
            "mime": mime,
            "data": base64.b64encode(audio).decode("ascii"),
        }

    def play_audio(self, which: str) -> dict:
        if which not in ("main", "preview"):
            return {"ok": False}
        with self._lock:
            song = self._song
            if song is None:
                return {"ok": False}
            audio = song.audio_bytes(which)
        exe = find_ffplay()
        if not exe:
            self._emit_toast("error", t("不能播放"), t("程序目录里没有 ffplay，没法预览音频。"))
            return {"ok": False}
        if not audio:
            self._emit_toast("error", t("没有音频"), t("这个包里没有这段音频。"))
            return {"ok": False}
        suffix = _audio_suffix(audio)
        if suffix is None:
            self._emit_toast("error", t("不能播放"), t("这段音频不是 Ogg 或 Wav。"))
            return {"ok": False}

        self.stop_audio(emit=False)
        try:
            folder = Path(tempfile.gettempdir()) / "topstar_preview"
            folder.mkdir(exist_ok=True)
            path = folder / f"{which}_{uuid.uuid4().hex[:8]}{suffix}"
            path.write_bytes(audio)
            proc = subprocess.Popen(
                [exe, "-nodisp", "-autoexit", "-loglevel", "quiet", str(path)],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception as exc:
            self._emit_toast("error", t("不能播放"), str(exc))
            return {"ok": False}

        self._player = proc
        self._playing_which = which
        self._emit("audio", {"playing": which})

        def _watch():
            try:
                proc.wait()
            except Exception:
                pass
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            if self._player is proc:
                self._player = None
                self._playing_which = None
                self._emit("audio", {"playing": None})

        threading.Thread(target=_watch, daemon=True).start()
        return {"ok": True, "playing": which}

    def stop_audio(self, emit: bool = True) -> dict:
        player = self._player
        self._player = None
        self._playing_which = None
        if player is not None and player.poll() is None:
            try:
                player.terminate()
            except Exception:
                pass
        if emit:
            self._emit("audio", {"playing": None})
        return {"ok": True, "playing": None}

    # --- Extract Chart / Audio / Cover ---

    def extract_chart(self, index: int | None) -> dict:
        if self._busy:
            return {"ok": False}
        with self._lock:
            song = self._song
            if song is None:
                self._emit_toast("error", t("还没有打开"), t("先打开 pak。"))
                return {"ok": False}
            rows = song.rows()
            if index is None or not (0 <= index < len(rows)):
                self._emit_toast("error", t("没有选中"), t("先在列表里选中一个难度。"))
                return {"ok": False}
            row = rows[index]
            if not row["path_id"]:
                self._emit_toast("error", t("没有谱面"), t("这个难度是空的，没有可以提取的谱面。"))
                return {"ok": False}
            script = text_of(object_map(song.main.doc)[row["path_id"]])
            name = row["name"] or f"{row['index'] + 1}"
            safe = "".join(ch for ch in name if ch not in '\\/:*?"<>|') or f"{row['index'] + 1}"
            initial_name = f"{song.song_file_stem()}_{safe}.xml"

        result = self._open_file_dialog(
            self._dialog_enum("SAVE"),
            save_filename=initial_name,
            file_types=(f"{t('谱面')} (*.xml)", f"{t('全部')} (*.*)"),
        )
        out_path = _first_dialog_path(result)
        if not out_path:
            return {"ok": False, "cancelled": True}
        if not Path(out_path).suffix:
            out_path += ".xml"
        self._last_dir = str(Path(out_path).parent)

        def _worker():
            try:
                Path(out_path).write_bytes(script)
                self._emit_toast("success", t("已提取"), out_path)
            except Exception as exc:
                self._emit_toast("error", t("提取失败"), str(exc))

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True}

    def extract_audio(self, which: str) -> dict:
        if self._busy or which not in ("main", "preview"):
            return {"ok": False}
        with self._lock:
            song = self._song
            if song is None:
                self._emit_toast("error", t("还没有打开"), t("先打开 pak。"))
                return {"ok": False}
            audio = song.audio_bytes(which)
            stem = song.song_file_stem()
        if not audio:
            self._emit_toast("error", t("没有音频"), t("这个包里没有这段音频。"))
            return {"ok": False}
        suffix = _audio_suffix(audio)
        if suffix is None:
            self._emit_toast("error", t("不能提取"), t("这段音频不是 Ogg 或 Wav。"))
            return {"ok": False}
        default_name = stem + suffix if which == "main" else stem + t("_预览") + suffix

        result = self._open_file_dialog(
            self._dialog_enum("SAVE"),
            save_filename=default_name,
            file_types=(f"{t('音频')} (*.ogg;*.wav)", f"{t('全部')} (*.*)"),
        )
        out_path = _first_dialog_path(result)
        if not out_path:
            return {"ok": False, "cancelled": True}
        if not Path(out_path).suffix:
            out_path += suffix
        self._last_dir = str(Path(out_path).parent)

        def _worker():
            try:
                Path(out_path).write_bytes(audio)
                self._emit_toast("success", t("已提取"), out_path)
            except Exception as exc:
                self._emit_toast("error", t("提取失败"), str(exc))

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True}

    def export_cover(self) -> dict:
        if self._busy:
            return {"ok": False}
        with self._lock:
            song = self._song
            if song is None:
                return {"ok": False}
            initial_name = song.song_file_stem() + t("_封面.png")
            try:
                png_bytes = song.export_cover_png()
            except Exception as exc:
                self._emit_toast("error", t("提取失败"), str(exc))
                return {"ok": False}

        result = self._open_file_dialog(
            self._dialog_enum("SAVE"),
            save_filename=initial_name,
            file_types=("PNG (*.png)", f"{t('全部')} (*.*)"),
        )
        out_path = _first_dialog_path(result)
        if not out_path:
            return {"ok": False, "cancelled": True}
        if not Path(out_path).suffix:
            out_path += ".png"
        self._last_dir = str(Path(out_path).parent)

        def _worker():
            try:
                Path(out_path).write_bytes(png_bytes)
                self._emit_toast("success", t("已提取"), out_path)
            except Exception as exc:
                self._emit_toast("error", t("提取失败"), str(exc))

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True}

    # --- Replace / Add / Delete Chart ---

    def pick_replace_chart(self, index: int | None, draft: dict | None = None) -> dict:
        if self._busy:
            return {"ok": False}
        with self._lock:
            song = self._song
            if song is None:
                self._emit_toast("error", t("还没有打开"), t("先打开 pak。"))
                return {"ok": False}
            rows = song.rows()
            if index is None or not (0 <= index < len(rows)):
                self._emit_toast("error", t("没有选中"), t("先在列表里选中一个难度。"))
                return {"ok": False}

        result = self._open_file_dialog(
            self._dialog_enum("OPEN"),
            file_types=(f"{t('谱面')} (*.xml;*.txt)", f"{t('全部')} (*.*)"),
        )
        path = _first_dialog_path(result)
        if not path:
            return {"ok": False, "cancelled": True}
        self._last_dir = str(Path(path).parent)
        try:
            script = Path(path).read_bytes()
        except Exception as exc:
            self._emit_toast("error", t("替换失败"), str(exc))
            return {"ok": False}

        trimmed = script.lstrip()
        if not trimmed.startswith(b"<?xml") and not trimmed.startswith(b"<root"):
            return {
                "ok": True,
                "needsConfirm": True,
                "path": path,
                "filename": Path(path).name,
                "index": index,
            }

        self._apply_replace_chart_async(index, path, draft or {})
        return {"ok": True, "needsConfirm": False}

    def confirm_replace_chart(self, index: int, path: str, draft: dict | None = None) -> dict:
        if self._busy:
            return {"ok": False}
        self._apply_replace_chart_async(index, path, draft or {})
        return {"ok": True}

    def _apply_replace_chart_async(self, index: int, path: str, draft: dict) -> None:
        def _worker():
            self._emit_busy(True, t("加载中…"))
            try:
                script = Path(path).read_bytes()
                with self._lock:
                    song = self._song
                    if song is None:
                        return
                    rows = song.rows()
                    if not (0 <= index < len(rows)):
                        raise ValueError(t("没有这个难度"))
                    row = rows[index]
                    if row["path_id"]:
                        song.replace(row["path_id"], script)
                        msg = t("谱面已替换")
                    else:
                        draft_levels = draft.get("levels") or []
                        entry = draft_levels[index] if index < len(draft_levels) and isinstance(draft_levels[index], dict) else {}
                        name = str(entry.get("name", "")).strip() or Path(path).stem
                        bpm_text = str(entry.get("bpm", "")).strip()
                        if bpm_text:
                            script = set_chart_bpm(script, int(bpm_text))
                        song.add_chart(row["index"], name, script)
                        star_text = str(entry.get("level", "")).strip()
                        if star_text and song.preview is not None:
                            stars = list(song.stars) or [-1] * len(song.chart_ids)
                            while len(stars) < len(song.chart_ids):
                                stars.append(-1)
                            stars[row["index"]] = star_from_level(star_text)
                            song.apply_info(
                                song.song_id, song.song_name, song.singer,
                                stars, [None] * len(song.chart_ids),
                            )
                        msg = t("谱面已添加")
                    self._edit_rev += 1
                self._emit_state(select_index=index)
                self._emit_toast("success", msg, Path(path).name)
            except Exception as exc:
                self._emit_toast("error", t("替换失败"), str(exc))
            finally:
                self._emit_busy(False)

        threading.Thread(target=_worker, daemon=True).start()

    def delete_chart(self, index: int | None) -> dict:
        if self._busy:
            return {"ok": False}
        with self._lock:
            song = self._song
            if song is None:
                return {"ok": False}
            rows = song.rows()
            if index is None or not (0 <= index < len(rows)):
                self._emit_toast("error", t("没有选中"), t("先在列表里选中一个难度。"))
                return {"ok": False}
            row = rows[index]
            if not row["path_id"]:
                self._emit_toast("error", t("没有谱面"), t("这个难度是空的，没有可以删的谱面。"))
                return {"ok": False}
            label = row["name"] or t("这首谱面")
            try:
                song.delete_chart(row["index"])
                self._edit_rev += 1
            except Exception as exc:
                self._emit_toast("error", t("删除失败"), str(exc))
                return {"ok": False}
            state = self._build_state()
        self._emit_toast("success", t("谱面已删除"), label)
        return {"ok": True, "state": state, "selectIndex": index}

    # --- Replace Audio & Cover ---

    def replace_audio(self, which: str) -> dict:
        if self._busy or which not in ("main", "preview"):
            return {"ok": False}
        with self._lock:
            if self._song is None:
                return {"ok": False}
        result = self._open_file_dialog(
            self._dialog_enum("OPEN"),
            file_types=(f"{t('音频')} (*.ogg;*.wav)", f"{t('全部')} (*.*)"),
        )
        path = _first_dialog_path(result)
        if not path:
            return {"ok": False, "cancelled": True}
        self._last_dir = str(Path(path).parent)

        def _worker():
            self._emit_busy(True, t("加载中…"))
            try:
                audio = Path(path).read_bytes()
                if not audio.startswith(b"OggS") and not audio.startswith(b"RIFF"):
                    self._emit_toast("error", t("不是音频"), t("请选择 Ogg 或 Wav 文件。"))
                    return
                with self._lock:
                    song = self._song
                    if song is None:
                        return
                    if which == "main":
                        song.replace_main_audio(audio)
                    else:
                        song.replace_preview_audio(audio)
                    self._edit_rev += 1
                self._emit("audio_reset", {"which": which})
                self._emit_state()
                self._emit_toast("success", t("音频已替换"), Path(path).name)
            except Exception as exc:
                self._emit_toast("error", t("替换失败"), str(exc))
            finally:
                self._emit_busy(False)

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True}

    def replace_cover(self) -> dict:
        if self._busy:
            return {"ok": False}
        with self._lock:
            if self._song is None:
                return {"ok": False}
        result = self._open_file_dialog(
            self._dialog_enum("OPEN"),
            file_types=("PNG (*.png)", f"{t('全部')} (*.*)"),
        )
        path = _first_dialog_path(result)
        if not path:
            return {"ok": False, "cancelled": True}
        self._last_dir = str(Path(path).parent)

        def _worker():
            self._emit_busy(True, t("加载中…"))
            try:
                png = Path(path).read_bytes()
                with self._lock:
                    song = self._song
                    if song is None:
                        return
                    song.replace_cover(png)
                    self._cover_cache_key = None
                    self._cover_cache_url = ""
                    self._edit_rev += 1
                self._emit_state()
                self._emit_toast("success", t("封面已替换"), Path(path).name)
            except Exception as exc:
                self._emit_toast("error", t("替换失败"), str(exc))
            finally:
                self._emit_busy(False)

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True}

    # --- Save (Apply Pending Info + Native Save Dialog + Async LZMA/AES Write) ---

    def save(self, draft: dict | None = None) -> dict:
        if self._busy:
            return {"ok": False}
        with self._lock:
            song = self._song
            if song is None:
                return {"ok": False}
            try:
                if self._has_pending_info(song, draft or {}):
                    self._apply_info_locked(song, draft or {})
            except Exception as exc:
                self._emit_toast("error", t("没有写上"), str(exc))
                return {"ok": False}
            as_pak = bool(song.main.from_pak)
            if as_pak:
                suggested = song.path.name if song.path.suffix.lower() == ".pak" else song.path.stem + ".pak"
                file_types = ("TopStar pak (*.pak)",)
                default_ext = ".pak"
            else:
                suggested = song.main.entry_name
                file_types = ("Unity AssetBundle (*.assetbundle)",)
                default_ext = ".assetbundle"
            state_after_apply = self._build_state()

        self._emit("state", state_after_apply)
        result = self._open_file_dialog(
            self._dialog_enum("SAVE"),
            save_filename=suggested,
            file_types=file_types,
        )
        out_path = _first_dialog_path(result)
        if not out_path:
            return {"ok": False, "cancelled": True}
        if not Path(out_path).suffix:
            out_path += default_ext
        self._last_dir = str(Path(out_path).parent)

        def _worker():
            self._emit_busy(True, t("保存中…"))
            try:
                with self._lock:
                    song_ref = self._song
                    if song_ref is None:
                        return
                    written = song_ref.save_pair(out_path, as_pak)
                    self._saved_rev = self._edit_rev
                self._emit_state()
                self._emit_toast("success", t("已保存"), "\n".join(str(p) for p in written))
            except Exception as exc:
                self._emit_toast("error", t("保存失败"), str(exc))
            finally:
                self._emit_busy(False)

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True}


# ---------------------------------------------------------------------------
# Zero-Build Modern Desktop UI (Style C: Gallery Porcelain / Obsidian Micro-Gold)
# ---------------------------------------------------------------------------

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="__INITIAL_LANG__" data-theme="__INITIAL_THEME__">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>TopStar2 Studio</title>
<style>
  :root,
  [data-theme="light"] {
    --bg-canvas: #F2F2EE;
    --surface-card: #FFFFFF;
    --card-border: #E2E1DB;
    --card-shadow: 0 1px 2px rgba(20, 20, 22, 0.04), 0 6px 18px rgba(20, 20, 22, 0.028);
    --surface-subtle: #EAEAE4;
    --surface-subtle-hover: #E1E0D9;
    --surface-table-head: #F7F7F4;
    --input-focus-bg: #FFFFFF;
    --input-focus-ring: rgba(176, 150, 104, 0.24);
    --divider: #E5E4DE;
    --row-border: #ECEBE5;
    --row-hover: #F9F8F5;
    --dropzone-bg: rgba(242, 242, 238, 0.56);
    --dropzone-border: #D1CFC7;

    --text-primary: #18191C;
    --text-secondary: #5B5B57;
    --text-muted: #76756F;

    --cta-bg: #25262B;
    --cta-hover: #34363D;
    --cta-active: #18191D;
    --cta-fg: #FFFFFF;

    --accent: #B09668;
    --accent-text: #786034;
    --accent-hover: #977E52;
    --accent-active: #846D43;
    --accent-soft: rgba(176, 150, 104, 0.12);
    --accent-soft-hover: rgba(176, 150, 104, 0.20);
    --accent-border: rgba(176, 150, 104, 0.40);
    --accent-pulse-start: rgba(176, 150, 104, 0.42);
    --accent-pulse-end: rgba(176, 150, 104, 0);
    --save-dot-ring: rgba(176, 150, 104, 0.34);

    --success-text: #1F6B46;
    --success-bg: #EBF5EF;
    --success-border: rgba(31, 107, 70, 0.18);

    --warn-text: #8C5714;
    --warn-bg: #FBF3E4;
    --warn-border: rgba(140, 87, 20, 0.20);

    --danger-text: #A83232;
    --danger-bg: #FCEEEE;
    --danger-border: #F2D2D2;
    --danger-hover: #F7DEDE;

    --neutral-pill-text: #5B5B57;
    --neutral-pill-bg: #F1F0EB;

    --diff-easy-text: #1F6B46;
    --diff-easy-bg: #EBF5EF;
    --diff-normal-text: #46576B;
    --diff-normal-bg: #EEF2F6;
    --diff-hard-text: #8C5714;
    --diff-hard-bg: #FBF3E4;
    --diff-expert-text: #8D3448;
    --diff-expert-bg: #F9ECEF;

    --seg-bg: #E8E7E1;
    --seg-thumb: #FFFFFF;
    --seg-thumb-shadow: 0 1px 3px rgba(20, 20, 22, 0.10);

    --win-hover: rgba(24, 25, 28, 0.065);
    --win-close-hover-bg: #D94848;
    --win-close-hover-fg: #FFFFFF;

    --shadow-hover: 0 4px 14px rgba(20, 20, 22, 0.08);
    --shadow-thumb: 0 1px 3px rgba(20, 20, 22, 0.22);
    --badge-overlay-bg: rgba(24, 25, 28, 0.80);
    --badge-overlay-fg: #F5F5F2;

    --overlay-bg: rgba(242, 242, 238, 0.90);
    --modal-backdrop: rgba(24, 25, 28, 0.28);
    --toast-bg: #FFFFFF;
    --toast-shadow: 0 8px 24px rgba(20, 20, 22, 0.11);
    --scroll-thumb: rgba(24, 25, 28, 0.16);
    --scroll-thumb-hover: rgba(24, 25, 28, 0.28);
  }

  [data-theme="dark"] {
    --bg-canvas: #0E0F11;
    --surface-card: #16171A;
    --card-border: rgba(255, 255, 255, 0.09);
    --card-shadow: 0 2px 12px rgba(0, 0, 0, 0.32);
    --surface-subtle: #212227;
    --surface-subtle-hover: #2A2C32;
    --surface-table-head: #1A1B1F;
    --input-focus-bg: #1D1E22;
    --input-focus-ring: rgba(206, 184, 142, 0.22);
    --divider: rgba(255, 255, 255, 0.075);
    --row-border: rgba(255, 255, 255, 0.06);
    --row-hover: rgba(255, 255, 255, 0.032);
    --dropzone-bg: rgba(33, 34, 39, 0.56);
    --dropzone-border: rgba(255, 255, 255, 0.14);

    --text-primary: #F0EFEA;
    --text-secondary: #A3A29E;
    --text-muted: #8C8B86;

    --cta-bg: #EEEDE9;
    --cta-hover: #FFFFFF;
    --cta-active: #DFDED9;
    --cta-fg: #111214;

    --accent: #CEB88E;
    --accent-text: #CEB88E;
    --accent-hover: #DECAA5;
    --accent-active: #B7A074;
    --accent-soft: rgba(206, 184, 142, 0.12);
    --accent-soft-hover: rgba(206, 184, 142, 0.20);
    --accent-border: rgba(206, 184, 142, 0.34);
    --accent-pulse-start: rgba(206, 184, 142, 0.44);
    --accent-pulse-end: rgba(206, 184, 142, 0);
    --save-dot-ring: rgba(206, 184, 142, 0.38);

    --success-text: #64C994;
    --success-bg: rgba(100, 201, 148, 0.12);
    --success-border: rgba(100, 201, 148, 0.22);

    --warn-text: #E0B566;
    --warn-bg: rgba(224, 181, 102, 0.13);
    --warn-border: rgba(224, 181, 102, 0.24);

    --danger-text: #EB7575;
    --danger-bg: rgba(235, 117, 117, 0.12);
    --danger-border: rgba(235, 117, 117, 0.26);
    --danger-hover: rgba(235, 117, 117, 0.20);

    --neutral-pill-text: #A3A29E;
    --neutral-pill-bg: #222328;

    --diff-easy-text: #64C994;
    --diff-easy-bg: rgba(100, 201, 148, 0.12);
    --diff-normal-text: #9FB1C5;
    --diff-normal-bg: rgba(159, 177, 197, 0.13);
    --diff-hard-text: #E0B566;
    --diff-hard-bg: rgba(224, 181, 102, 0.13);
    --diff-expert-text: #E88A9E;
    --diff-expert-bg: rgba(232, 138, 158, 0.13);

    --seg-bg: #1D1E22;
    --seg-thumb: #2B2D33;
    --seg-thumb-shadow: 0 1px 4px rgba(0, 0, 0, 0.38);

    --win-hover: rgba(255, 255, 255, 0.08);
    --win-close-hover-bg: #C84545;
    --win-close-hover-fg: #FFFFFF;

    --shadow-hover: 0 4px 16px rgba(0, 0, 0, 0.42);
    --shadow-thumb: 0 1px 4px rgba(0, 0, 0, 0.46);
    --badge-overlay-bg: rgba(14, 15, 17, 0.82);
    --badge-overlay-fg: #F0EFEA;

    --overlay-bg: rgba(14, 15, 17, 0.88);
    --modal-backdrop: rgba(0, 0, 0, 0.60);
    --toast-bg: #1D1E22;
    --toast-shadow: 0 10px 28px rgba(0, 0, 0, 0.48);
    --scroll-thumb: rgba(255, 255, 255, 0.16);
    --scroll-thumb-hover: rgba(255, 255, 255, 0.28);
  }

  /* Shared Structural Design Tokens (Aligned with TopStar1-Studio) */
  :root {
    --radius-xs: 4px;
    --radius-sm: 6px;
    --radius-md: 8px;
    --radius-lg: 12px;
    --radius-pill: 999px;
    --text-xs: 11px;
    --text-sm: 12px;
    --text-base: 13px;
    --text-md: 14px;
    --text-lg: 16px;
    --h-titlebar: 44px;
    --h-control: 32px;
    --h-control-sm: 30px;
    --h-pill: 24px;
  }

  * {
    box-sizing: border-box;
    margin: 0;
    padding: 0;
  }

  html, body {
    width: 100%;
    height: 100%;
    overflow: hidden;
    background: var(--bg-canvas);
    color: var(--text-primary);
    font-family: "Segoe UI Variable", "Segoe UI", "Microsoft YaHei UI", sans-serif;
    font-size: var(--text-base);
    line-height: 1.45;
    -webkit-font-smoothing: antialiased;
    text-rendering: optimizeLegibility;
    user-select: none;
    transition: background-color 200ms ease, color 200ms ease;
  }

  input, textarea {
    user-select: text;
    font-family: inherit;
  }

  button {
    font-family: inherit;
    border: none;
    background: none;
    color: inherit;
    cursor: pointer;
    outline: none;
  }

  button:focus-visible,
  [tabindex]:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 1px;
  }

  input:focus-visible {
    outline: none;
  }

  .progress-hit:focus-visible {
    outline: none;
  }
  .progress-hit:focus-visible .progress-track {
    border-color: var(--accent);
    box-shadow: 0 0 0 3px var(--input-focus-ring);
  }
  .progress-hit:not(.disabled):focus-visible .progress-thumb {
    opacity: 1;
    transform: translate(-50%, -50%) scale(1.12);
  }

  .chart-table tbody tr:focus-visible {
    outline: none;
    box-shadow: inset 2px 0 0 var(--accent), inset 0 0 0 1px var(--accent-border);
    background: var(--row-hover);
  }

  .tabular {
    font-variant-numeric: tabular-nums;
  }

  .mono {
    font-family: "Cascadia Mono", "Consolas", "Segoe UI Variable", monospace;
    font-variant-numeric: tabular-nums;
  }

  /* Custom Ultra-Thin Rounded Scrollbar */
  ::-webkit-scrollbar {
    width: 6px;
    height: 6px;
  }
  ::-webkit-scrollbar-track {
    background: transparent;
  }
  ::-webkit-scrollbar-thumb {
    background: var(--scroll-thumb);
    border-radius: var(--radius-pill);
  }
  ::-webkit-scrollbar-thumb:hover {
    background: var(--scroll-thumb-hover);
  }

  /* Frameless Window Shell */
  .app-shell {
    position: relative;
    width: 100%;
    height: 100%;
    display: flex;
    flex-direction: column;
    border: 1px solid var(--card-border);
    background: var(--bg-canvas);
    transition: background-color 200ms ease, border-color 200ms ease;
  }

  .app-shell.maximized {
    border-color: transparent;
  }

  /* Frameless Edge Resize Grips */
  .resize-handle {
    position: fixed;
    z-index: 90;
  }
  .app-shell.maximized .resize-handle {
    display: none;
  }
  .rh-n  { top: 0; left: 8px; right: 8px; height: 5px; cursor: ns-resize; }
  .rh-s  { bottom: 0; left: 8px; right: 8px; height: 5px; cursor: ns-resize; }
  .rh-w  { left: 0; top: 8px; bottom: 8px; width: 5px; cursor: ew-resize; }
  .rh-e  { right: 0; top: 8px; bottom: 8px; width: 5px; cursor: ew-resize; }
  .rh-nw { top: 0; left: 0; width: 10px; height: 10px; cursor: nwse-resize; }
  .rh-ne { top: 0; right: 0; width: 10px; height: 10px; cursor: nesw-resize; }
  .rh-sw { bottom: 0; left: 0; width: 10px; height: 10px; cursor: nesw-resize; }
  .rh-se { bottom: 0; right: 0; width: 10px; height: 10px; cursor: nwse-resize; }

  /* Custom Frameless Top Bar (Unified 44px) */
  .titlebar {
    height: var(--h-titlebar);
    padding: 0 12px 0 16px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    border-bottom: 1px solid var(--divider);
    flex-shrink: 0;
  }

  .titlebar-drag {
    flex: 1;
    min-width: 0;
    height: 100%;
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .brand-mark {
    width: 24px;
    height: 24px;
    border-radius: var(--radius-sm);
    background: var(--surface-subtle);
    border: 1px solid var(--card-border);
    color: var(--accent);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    transition: background-color 200ms ease, border-color 200ms ease, color 200ms ease;
  }

  .app-title {
    font-size: var(--text-md);
    font-weight: 600;
    letter-spacing: -0.01em;
    color: var(--text-primary);
    white-space: nowrap;
  }

  .file-pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    max-width: 340px;
    height: var(--h-pill);
    padding: 0 10px;
    border-radius: var(--radius-pill);
    background: var(--surface-subtle);
    border: 1px solid var(--card-border);
    font-size: var(--text-xs);
    color: var(--text-muted);
    transition: background-color 200ms ease, color 200ms ease, border-color 200ms ease;
  }

  .file-pill.loaded {
    color: var(--text-secondary);
    background: var(--surface-card);
  }

  .file-pill-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--text-muted);
    opacity: 0.55;
    flex-shrink: 0;
  }

  .file-pill.loaded .file-pill-dot {
    background: var(--success-text);
    opacity: 1;
  }

  .file-pill.dirty .file-pill-dot {
    background: var(--accent);
    box-shadow: 0 0 0 3px var(--accent-soft);
  }

  .file-pill-text {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .unsaved-tag {
    display: none;
    align-items: center;
    height: 20px;
    padding: 0 8px;
    border-radius: var(--radius-pill);
    background: var(--warn-bg);
    color: var(--warn-text);
    font-size: var(--text-xs);
    font-weight: 500;
    white-space: nowrap;
    flex-shrink: 0;
  }
  .unsaved-tag.visible {
    display: inline-flex;
  }

  .titlebar-controls {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-shrink: 0;
  }

  /* Segmented Pills (中文/EN & ☀/☾) */
  .seg-pill {
    display: inline-flex;
    align-items: center;
    padding: 2px;
    border-radius: var(--radius-pill);
    background: var(--seg-bg);
    border: 1px solid var(--divider);
    transition: background-color 200ms ease, border-color 200ms ease;
  }

  .seg-btn {
    height: 22px;
    padding: 0 8px;
    border-radius: var(--radius-pill);
    font-size: var(--text-xs);
    font-weight: 500;
    color: var(--text-secondary);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 4px;
    transition: background-color 160ms ease, color 160ms ease, box-shadow 160ms ease;
  }

  .seg-btn.icon-only {
    width: 26px;
    padding: 0;
  }

  .seg-btn:hover:not(.active) {
    color: var(--text-primary);
  }

  .seg-btn.active {
    background: var(--seg-thumb);
    color: var(--text-primary);
    box-shadow: var(--seg-thumb-shadow);
  }
  .seg-btn.icon-only.active svg {
    color: var(--accent);
  }

  .titlebar-sep {
    width: 1px;
    height: 16px;
    background: var(--card-border);
    margin: 0 2px;
  }

  .win-controls {
    display: inline-flex;
    align-items: center;
    gap: 2px;
  }

  .win-btn {
    width: 30px;
    height: 28px;
    border-radius: var(--radius-sm);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    color: var(--text-secondary);
    transition: background-color 140ms ease, color 140ms ease;
  }

  .win-btn:hover {
    background: var(--win-hover);
    color: var(--text-primary);
  }

  .win-btn.close:hover {
    background: var(--win-close-hover-bg);
    color: var(--win-close-hover-fg);
  }

  /* Main Workspace Layout (Chrome vs. Canvas Hierarchy) */
  .workspace {
    flex: 1;
    min-height: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0;
  }

  .workspace-body {
    flex: 1;
    min-height: 0;
    padding: 12px 16px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }

  /* Elevated Content Surface */
  .card {
    background: var(--surface-card);
    border: 1px solid var(--card-border);
    border-radius: var(--radius-lg);
    box-shadow: var(--card-shadow);
    padding: 12px 16px;
    transition: background-color 200ms ease, border-color 200ms ease, box-shadow 200ms ease;
  }

  /* Buttons */
  .btn {
    height: var(--h-control);
    padding: 0 12px;
    border-radius: var(--radius-md);
    font-size: var(--text-sm);
    font-weight: 500;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    white-space: nowrap;
    border: 1px solid transparent;
    transition: background-color 150ms ease, border-color 150ms ease,
                color 150ms ease, box-shadow 150ms ease, opacity 150ms ease, transform 90ms ease;
  }

  .btn:active:not(:disabled) {
    transform: scale(0.985);
  }

  .btn:disabled {
    opacity: 0.42;
    cursor: not-allowed;
    pointer-events: none;
  }

  .btn svg {
    width: 14px;
    height: 14px;
    flex-shrink: 0;
  }

  .btn-tinted {
    background: var(--accent-soft);
    color: var(--accent-text);
    border-color: var(--accent-border);
    font-weight: 600;
  }
  .btn-tinted:hover:not(:disabled) {
    background: var(--accent-soft-hover);
  }

  .btn-secondary {
    background: var(--surface-subtle);
    color: var(--text-primary);
    border-color: transparent;
  }
  .btn-secondary:hover:not(:disabled) {
    background: var(--surface-subtle-hover);
    border-color: var(--card-border);
  }

  .btn-secondary.pending-accent {
    background: var(--accent-soft);
    color: var(--accent-text);
    border-color: var(--accent-border);
  }
  .btn-secondary.pending-accent:hover:not(:disabled) {
    background: var(--accent-soft-hover);
  }

  .btn-ghost {
    background: transparent;
    color: var(--text-secondary);
    border-color: transparent;
  }
  .btn-ghost:hover:not(:disabled) {
    background: var(--surface-subtle);
    color: var(--text-primary);
  }

  .btn-danger {
    background: var(--danger-bg);
    color: var(--danger-text);
    border-color: var(--danger-border);
  }
  .btn-danger:hover:not(:disabled) {
    background: var(--danger-hover);
  }

  .btn-primary {
    height: var(--h-control);
    padding: 0 18px;
    border-radius: var(--radius-md);
    font-size: var(--text-base);
    background: var(--cta-bg);
    color: var(--cta-fg);
    font-weight: 600;
    position: relative;
  }
  .btn-primary:hover:not(:disabled) {
    background: var(--cta-hover);
  }
  .btn-primary:active:not(:disabled) {
    background: var(--cta-active);
  }

  .btn-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: currentColor;
    display: none;
  }
  .btn-secondary.pending-accent .btn-dot {
    display: inline-block;
  }

  .save-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--accent);
    box-shadow: 0 0 0 2.5px var(--save-dot-ring);
    display: none;
  }
  .btn-primary.has-unsaved .save-dot {
    display: inline-block;
  }

  /* Top Action Toolbar Chrome Band (Flat & Shadowless) */
  .toolbar-band {
    background: var(--bg-canvas);
    border-bottom: 1px solid var(--divider);
    padding: 8px 16px;
    flex-shrink: 0;
  }

  .actions-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }

  .actions-group {
    display: flex;
    align-items: center;
    flex-wrap: nowrap;
    gap: 6px;
    width: 100%;
    overflow-x: auto;
  }

  .actions-group .btn {
    height: var(--h-control-sm);
    padding: 0 10px;
    border-radius: var(--radius-sm);
    font-size: var(--text-sm);
  }

  .toolbar-sep {
    width: 1px;
    height: 16px;
    background: var(--divider);
    margin: 0 2px;
    flex-shrink: 0;
  }

  /* Card 2: Metadata & Media Panel */
  .meta-row {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr)) auto;
    align-items: end;
    gap: 12px;
  }

  #btnApplyInfo {
    min-width: 128px;
  }

  .field-group {
    display: flex;
    flex-direction: column;
    gap: 4px;
    min-width: 0;
  }

  .field-label {
    font-size: var(--text-xs);
    font-weight: 500;
    color: var(--text-secondary);
    padding-left: 2px;
  }

  .input {
    width: 100%;
    height: var(--h-control);
    padding: 0 12px;
    border-radius: var(--radius-md);
    border: 1px solid var(--card-border);
    background: var(--surface-subtle);
    color: var(--text-primary);
    font-size: var(--text-base);
    transition: background-color 150ms ease, border-color 150ms ease, box-shadow 150ms ease;
  }

  .input::placeholder {
    color: var(--text-muted);
  }

  .input:focus {
    background: var(--input-focus-bg);
    border-color: var(--accent);
    box-shadow: 0 0 0 3px var(--input-focus-ring);
  }

  .input:disabled {
    opacity: 0.52;
    cursor: not-allowed;
  }

  .card-divider {
    height: 1px;
    background: var(--divider);
    margin: 12px 0;
  }

  .media-section {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
  }

  .cover-showcase {
    display: none;
    position: relative;
    padding: 0;
    border-radius: var(--radius-sm);
    background: var(--surface-subtle);
    border: 1px solid var(--card-border);
    overflow: hidden;
    cursor: zoom-in;
    flex-shrink: 0;
    transition: border-color 160ms ease, box-shadow 160ms ease;
  }

  .cover-showcase.visible {
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }

  .cover-showcase:hover {
    border-color: var(--accent-border);
    box-shadow: var(--shadow-hover);
  }

  .cover-thumb {
    height: 80px;
    width: auto;
    max-width: 390px;
    border-radius: 0;
    display: block;
    object-fit: contain;
    image-rendering: -webkit-optimize-contrast;
  }

  .cover-zoom-badge {
    position: absolute;
    right: 6px;
    bottom: 6px;
    padding: 1px 6px;
    border-radius: var(--radius-pill);
    background: var(--badge-overlay-bg);
    color: var(--badge-overlay-fg);
    font-size: var(--text-xs);
    font-weight: 500;
    letter-spacing: 0.01em;
    opacity: 0;
    pointer-events: none;
    transition: opacity 150ms ease;
  }

  .cover-showcase:hover .cover-zoom-badge {
    opacity: 1;
  }

  .media-right-col {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 8px;
  }

  .media-controls {
    display: flex;
    align-items: center;
    gap: 6px;
    flex-wrap: nowrap;
  }

  .media-controls .btn {
    height: var(--h-control-sm);
    padding: 0 10px;
    border-radius: var(--radius-sm);
    font-size: var(--text-sm);
  }

  .media-controls .btn.is-active-track {
    background: var(--accent-soft);
    color: var(--accent-text);
    border-color: var(--accent-border);
  }

  /* Scrubbable Audio Progress Bar */
  .audio-progress-row {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
    height: 20px;
  }

  .audio-time {
    font-size: var(--text-xs);
    color: var(--text-secondary);
    min-width: 34px;
    flex-shrink: 0;
    line-height: 1;
  }

  .audio-time.end {
    text-align: right;
    color: var(--text-muted);
  }

  .progress-hit {
    flex: 1;
    height: 20px;
    display: flex;
    align-items: center;
    cursor: pointer;
    position: relative;
    touch-action: none;
  }

  .progress-hit.disabled {
    cursor: default;
    pointer-events: none;
  }

  .progress-track {
    width: 100%;
    height: 4px;
    border-radius: var(--radius-pill);
    background: var(--surface-subtle);
    border: 1px solid var(--card-border);
    position: relative;
    overflow: visible;
    transition: height 120ms ease;
  }

  .progress-hit:not(.disabled):hover .progress-track,
  .progress-hit.dragging .progress-track {
    height: 5px;
  }

  .progress-fill {
    position: absolute;
    left: -1px;
    top: -1px;
    bottom: -1px;
    width: 0%;
    border-radius: var(--radius-pill);
    background: var(--accent);
    pointer-events: none;
  }

  .progress-thumb {
    position: absolute;
    top: 50%;
    left: 0%;
    width: 12px;
    height: 12px;
    border-radius: 50%;
    background: var(--cta-bg);
    border: 2px solid var(--surface-card);
    box-shadow: var(--shadow-thumb);
    transform: translate(-50%, -50%) scale(0);
    opacity: 0;
    pointer-events: none;
    transition: transform 130ms ease, opacity 130ms ease;
  }

  .progress-hit:not(.disabled) .progress-thumb {
    opacity: 1;
    transform: translate(-50%, -50%) scale(0.88);
  }

  .progress-hit:not(.disabled):hover .progress-thumb,
  .progress-hit.dragging .progress-thumb {
    transform: translate(-50%, -50%) scale(1.12);
  }

  .media-status-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    width: 100%;
    height: var(--h-pill);
    flex-wrap: nowrap;
  }

  .playing-pill {
    display: none;
    align-items: center;
    gap: 6px;
    height: var(--h-pill);
    padding: 0 10px;
    border-radius: var(--radius-pill);
    background: var(--accent-soft);
    border: 1px solid var(--accent-border);
    color: var(--accent-text);
    font-size: var(--text-xs);
    font-weight: 500;
    white-space: nowrap;
    flex-shrink: 0;
  }
  .playing-pill.visible {
    display: inline-flex;
  }
  .playing-pill.paused {
    background: var(--warn-bg);
    border-color: var(--warn-border);
    color: var(--warn-text);
  }
  .playing-pill.paused .pulse-dot {
    background: var(--warn-text);
    animation: none;
    box-shadow: none;
  }

  .pulse-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--accent);
    animation: pulseRing 1.5s ease-in-out infinite;
  }

  @keyframes pulseRing {
    0%, 100% { transform: scale(1); box-shadow: 0 0 0 0 var(--accent-pulse-start); }
    50% { transform: scale(1.1); box-shadow: 0 0 0 5px var(--accent-pulse-end); }
  }

  .media-meta {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: var(--text-xs);
    color: var(--text-secondary);
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .media-meta-item {
    white-space: nowrap;
  }
  .media-meta-sep {
    color: var(--text-muted);
    opacity: 0.65;
  }

  .media-chip {
    display: inline-flex;
    align-items: center;
    height: var(--h-pill);
    padding: 0 8px;
    border-radius: var(--radius-sm);
    background: var(--surface-subtle);
    border: 1px solid var(--card-border);
    color: var(--text-secondary);
    font-size: var(--text-xs);
    white-space: nowrap;
  }

  /* Cover 1:1 Lightbox Modal */
  .cover-modal-card {
    background: var(--surface-card);
    border: 1px solid var(--card-border);
    border-radius: var(--radius-lg);
    box-shadow: var(--toast-shadow);
    padding: 16px;
    max-width: min(640px, calc(100vw - 48px));
    animation: toastIn 180ms cubic-bezier(0.22, 1, 0.36, 1);
  }

  .cover-modal-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 12px;
  }

  .cover-modal-stage {
    padding: 16px;
    border-radius: var(--radius-md);
    background: var(--surface-subtle);
    border: 1px solid var(--card-border);
    display: flex;
    align-items: center;
    justify-content: center;
  }

  .cover-modal-img {
    max-width: 100%;
    height: auto;
    display: block;
    border-radius: var(--radius-xs);
  }

  /* Card 3: Charts Table & Selected Difficulty Editor (Hero Surface) */
  .chart-card {
    flex: 1;
    min-height: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }

  .table-wrap {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    overflow-x: auto;
    position: relative;
  }

  table.chart-table {
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
  }

  .chart-table thead th {
    position: sticky;
    top: 0;
    z-index: 2;
    height: 36px;
    background: var(--surface-table-head);
    border-bottom: 1px solid var(--divider);
    padding: 0 12px;
    font-size: var(--text-sm);
    font-weight: 500;
    color: var(--text-secondary);
    text-align: left;
    white-space: nowrap;
  }

  .chart-table th.col-diff   { width: 15%; text-align: left; }
  .chart-table th.col-name   { width: 27%; text-align: left; }
  .chart-table th.col-level  { width: 12%; text-align: right; }
  .chart-table th.col-bpm    { width: 13%; text-align: right; }
  .chart-table th.col-size   { width: 16%; text-align: right; }
  .chart-table th.col-status { width: 17%; text-align: right; }

  .chart-table tbody tr {
    height: 40px;
    border-bottom: 1px solid var(--row-border);
    cursor: pointer;
    transition: background-color 130ms ease;
    position: relative;
  }

  .chart-table tbody tr:last-child {
    border-bottom: none;
  }

  .chart-table tbody tr:hover {
    background: var(--row-hover);
  }

  .chart-table tbody tr.selected {
    background: var(--accent-soft);
  }

  .chart-table tbody tr.selected td:first-child {
    box-shadow: inset 2px 0 0 var(--accent);
  }

  .chart-table tbody td {
    padding: 0 12px;
    font-size: var(--text-base);
    text-align: left;
    vertical-align: middle;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .chart-table tbody td.col-num,
  .chart-table tbody td.col-status {
    text-align: right;
  }

  .chart-table td.cell-muted {
    color: var(--text-muted);
  }

  /* Restrained Difficulty Tags & Style C Status Indicators */
  .pill {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 5px;
    height: 22px;
    padding: 0 8px;
    border-radius: var(--radius-sm);
    font-size: var(--text-xs);
    font-weight: 500;
    white-space: nowrap;
  }

  .pill-diff-easy    { background: var(--diff-easy-bg); color: var(--diff-easy-text); }
  .pill-diff-normal  { background: var(--diff-normal-bg); color: var(--diff-normal-text); }
  .pill-diff-hard    { background: var(--diff-hard-bg); color: var(--diff-hard-text); }
  .pill-diff-expert  { background: var(--diff-expert-bg); color: var(--diff-expert-text); }
  .pill-diff-neutral { background: var(--neutral-pill-bg); color: var(--neutral-pill-text); }

  .status-tag {
    display: inline-flex;
    align-items: center;
    justify-content: flex-end;
    gap: 6px;
    font-size: var(--text-sm);
    font-weight: 500;
    white-space: nowrap;
  }
  .status-tag::before {
    content: "";
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: currentColor;
    flex-shrink: 0;
  }
  .status-tag.is-normal   { color: var(--success-text); }
  .status-tag.is-replaced,
  .status-tag.is-added    { color: var(--warn-text); }
  .status-tag.is-deleted  { color: var(--danger-text); }
  .status-tag.is-empty    { color: var(--text-muted); }
  .status-tag.is-empty::before { display: none; }

  /* Empty State (Single Unified Clickable Drop & Open Target) */
  .empty-state {
    position: absolute;
    inset: 36px 0 0 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 8px;
    padding: 24px;
    text-align: center;
    color: var(--text-muted);
    cursor: pointer;
    transition: background-color 160ms ease;
  }
  .empty-state:hover {
    background: var(--row-hover);
  }
  .empty-state:hover .empty-icon {
    border-color: var(--accent-border);
    color: var(--accent-text);
  }
  .empty-state.hidden {
    display: none;
  }

  .empty-icon {
    width: 44px;
    height: 44px;
    border-radius: var(--radius-lg);
    background: var(--surface-subtle);
    border: 1px solid var(--card-border);
    color: var(--text-muted);
    display: flex;
    align-items: center;
    justify-content: center;
    margin-bottom: 4px;
    transition: border-color 160ms ease, color 160ms ease;
  }

  .empty-title {
    font-size: var(--text-md);
    font-weight: 600;
    color: var(--text-primary);
  }

  .empty-desc {
    font-size: var(--text-sm);
    color: var(--text-secondary);
    max-width: 420px;
  }

  .empty-ext-badge {
    margin-top: 4px;
    font-size: var(--text-xs);
    color: var(--text-muted);
    padding: 2px 8px;
    border-radius: var(--radius-pill);
    background: var(--surface-subtle);
    border: 1px solid var(--card-border);
  }

  /* Bottom Selected Difficulty Bar inside Card 3 */
  .level-editor-bar {
    min-height: 46px;
    padding: 8px 16px;
    border-top: 1px solid var(--divider);
    background: var(--surface-table-head);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    flex-shrink: 0;
  }

  .level-editor-hint {
    font-size: var(--text-sm);
    color: var(--text-muted);
  }

  .level-editor-fields {
    display: none;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    width: 100%;
  }
  .level-editor-fields.visible {
    display: flex;
  }

  .level-editor-inputs {
    display: flex;
    align-items: center;
    gap: 16px;
    flex-wrap: wrap;
  }

  .level-editor-shortcut {
    font-size: var(--text-xs);
    color: var(--text-muted);
    white-space: nowrap;
    flex-shrink: 0;
  }

  .inline-field {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }

  .inline-field label {
    font-size: var(--text-xs);
    color: var(--text-secondary);
    white-space: nowrap;
  }

  .inline-input {
    height: var(--h-control-sm);
    padding: 0 10px;
    border-radius: var(--radius-sm);
    border: 1px solid var(--card-border);
    background: var(--surface-card);
    color: var(--text-primary);
    font-size: var(--text-sm);
    transition: border-color 140ms ease, box-shadow 140ms ease;
  }

  .inline-input:focus {
    border-color: var(--accent);
    box-shadow: 0 0 0 2.5px var(--input-focus-ring);
  }

  .inline-input.w-name  { width: 176px; }
  .inline-input.w-level { width: 64px; text-align: center; }
  .inline-input.w-bpm   { width: 76px; text-align: center; }

  /* Footer Dock Chrome Band (Flat & Shadowless) */
  .footer-dock {
    background: var(--bg-canvas);
    border-top: 1px solid var(--divider);
    padding: 10px 16px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    flex-shrink: 0;
  }

  .footer-left {
    display: flex;
    align-items: center;
    flex-wrap: nowrap;
    gap: 6px;
    min-width: 0;
    overflow-x: auto;
  }

  .footer-left .btn {
    height: var(--h-control-sm);
    padding: 0 10px;
    border-radius: var(--radius-sm);
    font-size: var(--text-sm);
  }

  .footer-right {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-shrink: 0;
  }

  .hidden {
    display: none !important;
  }

  /* Dropzone Full-Window Overlay */
  .drop-overlay {
    position: fixed;
    inset: 12px;
    z-index: 200;
    border-radius: var(--radius-lg);
    background: var(--overlay-bg);
    backdrop-filter: blur(6px);
    border: 2px dashed var(--accent);
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 8px;
    opacity: 0;
    pointer-events: none;
    transform: scale(0.985);
    transition: opacity 160ms ease, transform 160ms ease;
  }

  .drop-overlay.active {
    opacity: 1;
    transform: scale(1);
  }

  .drop-overlay-icon {
    width: 52px;
    height: 52px;
    border-radius: var(--radius-lg);
    background: var(--accent-soft);
    border: 1px solid var(--accent-border);
    color: var(--accent);
    display: flex;
    align-items: center;
    justify-content: center;
  }

  .drop-overlay-title {
    font-size: var(--text-lg);
    font-weight: 600;
    color: var(--text-primary);
  }

  .drop-overlay-sub {
    font-size: var(--text-sm);
    color: var(--text-secondary);
  }

  /* Toast Stack */
  .toast-stack {
    position: fixed;
    right: 16px;
    bottom: 60px;
    z-index: 240;
    display: flex;
    flex-direction: column;
    gap: 8px;
    max-width: 400px;
    pointer-events: none;
  }

  .toast {
    pointer-events: auto;
    background: var(--toast-bg);
    border: 1px solid var(--card-border);
    border-radius: var(--radius-md);
    box-shadow: var(--toast-shadow);
    padding: 10px 12px;
    display: flex;
    align-items: flex-start;
    gap: 10px;
    animation: toastIn 200ms cubic-bezier(0.22, 1, 0.36, 1);
  }

  @keyframes toastIn {
    from { opacity: 0; transform: translateY(8px) scale(0.98); }
    to   { opacity: 1; transform: translateY(0) scale(1); }
  }

  .toast-icon {
    width: 18px;
    height: 18px;
    border-radius: 50%;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    margin-top: 1px;
  }
  .toast.success .toast-icon { background: var(--success-bg); color: var(--success-text); }
  .toast.error   .toast-icon { background: var(--danger-bg); color: var(--danger-text); }
  .toast.info    .toast-icon { background: var(--accent-soft); color: var(--accent-text); }

  .toast-body {
    flex: 1;
    min-width: 0;
  }

  .toast-title {
    font-size: var(--text-sm);
    font-weight: 600;
    color: var(--text-primary);
  }

  .toast-detail {
    margin-top: 2px;
    font-size: var(--text-xs);
    color: var(--text-secondary);
    white-space: pre-wrap;
    word-break: break-all;
    max-height: 84px;
    overflow-y: auto;
    user-select: text;
  }

  .toast-close {
    color: var(--text-muted);
    padding: 2px;
    border-radius: var(--radius-xs);
    flex-shrink: 0;
  }
  .toast-close:hover {
    color: var(--text-primary);
    background: var(--win-hover);
  }

  /* Modal Dialog */
  .modal-backdrop {
    position: fixed;
    inset: 0;
    z-index: 260;
    background: var(--modal-backdrop);
    backdrop-filter: blur(3px);
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 24px;
  }

  .modal-card {
    width: 100%;
    max-width: 410px;
    background: var(--surface-card);
    border: 1px solid var(--card-border);
    border-radius: var(--radius-lg);
    box-shadow: var(--toast-shadow);
    padding: 16px 20px;
    animation: toastIn 180ms cubic-bezier(0.22, 1, 0.36, 1);
  }

  .modal-title {
    font-size: var(--text-md);
    font-weight: 600;
    color: var(--text-primary);
  }

  .modal-message {
    margin-top: 8px;
    font-size: var(--text-base);
    color: var(--text-secondary);
    line-height: 1.55;
    word-break: break-word;
  }

  .modal-actions {
    margin-top: 16px;
    display: flex;
    justify-content: flex-end;
    gap: 8px;
  }

  /* Built-in In-App File/Folder Picker Modal (Zero OS Explorer 1000Hz Drag Lag) */
  #filePickerBackdrop {
    z-index: 240;
  }
  .fp-modal-card {
    width: 100%;
    max-width: 780px;
    height: 540px;
    max-height: 84vh;
    background: var(--surface-card);
    border: 1px solid var(--card-border);
    border-radius: var(--radius-lg);
    box-shadow: var(--toast-shadow);
    display: flex;
    flex-direction: column;
    overflow: hidden;
    animation: toastIn 180ms cubic-bezier(0.22, 1, 0.36, 1);
  }
  .fp-head {
    padding: 12px 16px;
    border-bottom: 1px solid var(--divider);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    flex-shrink: 0;
  }
  .fp-nav {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 10px 14px 6px;
    flex-shrink: 0;
  }
  .fp-up-btn {
    width: 30px;
    height: 30px;
    padding: 0;
    justify-content: center;
    flex-shrink: 0;
  }
  .fp-path-input {
    flex: 1;
    min-width: 0;
    height: 30px;
    font-size: var(--text-sm);
    user-select: text;
  }
  .fp-filter-input {
    width: 168px;
    height: 30px;
    font-size: var(--text-sm);
    flex-shrink: 0;
    user-select: text;
  }
  .fp-crumbs {
    display: flex;
    align-items: center;
    gap: 2px;
    padding: 0 14px 8px;
    border-bottom: 1px solid var(--divider);
    overflow-x: auto;
    overflow-y: hidden;
    scrollbar-width: none;
    flex-shrink: 0;
  }
  .fp-crumbs::-webkit-scrollbar {
    display: none;
  }
  .fp-crumb {
    border: none;
    background: transparent;
    color: var(--text-secondary);
    font-size: var(--text-xs);
    padding: 3px 6px;
    border-radius: var(--radius-xs);
    cursor: pointer;
    white-space: nowrap;
    flex-shrink: 0;
  }
  .fp-crumb:hover {
    background: var(--surface-subtle);
    color: var(--text-primary);
  }
  .fp-crumb.active {
    color: var(--text-primary);
    font-weight: 600;
  }
  .fp-crumb-sep {
    color: var(--text-muted);
    font-size: 11px;
    flex-shrink: 0;
  }
  .fp-split {
    flex: 1;
    min-height: 0;
    display: flex;
  }
  .fp-sidebar {
    width: 178px;
    flex-shrink: 0;
    border-right: 1px solid var(--divider);
    background: var(--surface-table-head);
    padding: 8px 6px;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  .fp-side-section {
    font-size: 10.5px;
    font-weight: 600;
    color: var(--text-muted);
    padding: 6px 8px 3px;
    letter-spacing: 0.02em;
  }
  .fp-side-item {
    width: 100%;
    border: none;
    background: transparent;
    color: var(--text-secondary);
    font-size: var(--text-sm);
    padding: 6px 8px;
    border-radius: var(--radius-sm);
    display: flex;
    align-items: center;
    gap: 7px;
    text-align: left;
    cursor: pointer;
  }
  .fp-side-item:hover {
    background: var(--surface-subtle);
    color: var(--text-primary);
  }
  .fp-side-item.active {
    background: var(--accent-soft);
    color: var(--accent-text);
    font-weight: 500;
  }
  .fp-side-item span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .fp-side-item svg {
    flex-shrink: 0;
    opacity: 0.82;
  }
  .fp-list-wrap {
    flex: 1;
    min-width: 0;
    overflow-y: auto;
    padding: 6px;
  }
  .fp-list {
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  .fp-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding: 7px 10px;
    border-radius: var(--radius-sm);
    border: 1px solid transparent;
    cursor: pointer;
    color: var(--text-primary);
    font-size: var(--text-base);
  }
  .fp-row:hover {
    background: var(--row-hover);
  }
  .fp-row.selected {
    background: var(--accent-soft);
    border-color: var(--accent-border);
  }
  .fp-row-main {
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
  }
  .fp-row-icon {
    flex-shrink: 0;
    display: inline-flex;
    align-items: center;
    color: var(--text-muted);
  }
  .fp-row-icon.is-dir {
    color: var(--accent-text);
  }
  .fp-row-name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .fp-row-meta {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    flex-shrink: 0;
    font-size: var(--text-xs);
    color: var(--text-muted);
  }
  .fp-ext-pill {
    padding: 1px 6px;
    border-radius: var(--radius-xs);
    background: var(--neutral-pill-bg);
    color: var(--neutral-pill-text);
    font-size: 10.5px;
    font-weight: 500;
  }
  .fp-empty {
    padding: 44px 18px;
    text-align: center;
    color: var(--text-muted);
    font-size: var(--text-sm);
  }
  .fp-save-row {
    padding: 8px 14px;
    border-top: 1px solid var(--divider);
    background: var(--surface-table-head);
    display: flex;
    align-items: center;
    gap: 10px;
    flex-shrink: 0;
  }
  .fp-save-row.hidden {
    display: none;
  }
  .fp-save-label {
    font-size: var(--text-sm);
    color: var(--text-secondary);
    white-space: nowrap;
    flex-shrink: 0;
  }
  .fp-filename-input {
    flex: 1;
    min-width: 0;
    height: 30px;
    font-size: var(--text-sm);
    user-select: text;
  }
  .fp-foot {
    padding: 10px 14px;
    border-top: 1px solid var(--divider);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    flex-shrink: 0;
  }
  .fp-foot-left {
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
    flex: 1;
  }
  .fp-foot-right {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-shrink: 0;
  }
  .fp-ext-select {
    height: 30px;
    max-width: 240px;
    padding: 0 8px;
    border-radius: var(--radius-sm);
    border: 1px solid var(--card-border);
    background: var(--surface-card);
    color: var(--text-secondary);
    font-size: var(--text-xs);
    outline: none;
    cursor: pointer;
  }
  .fp-ext-select:focus {
    border-color: var(--accent);
  }

  /* Busy Spinner */
  .spin {
    animation: spin 0.9s linear infinite;
  }
  @keyframes spin {
    to { transform: rotate(360deg); }
  }

  .busy-pill {
    display: none;
    align-items: center;
    gap: 6px;
    height: var(--h-pill);
    padding: 0 10px;
    border-radius: var(--radius-pill);
    background: var(--accent-soft);
    color: var(--accent-text);
    font-size: var(--text-xs);
    font-weight: 500;
    white-space: nowrap;
    flex-shrink: 0;
  }
  .busy-pill.visible {
    display: inline-flex;
  }

  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after {
      animation-duration: 0.01ms !important;
      animation-iteration-count: 1 !important;
      transition-duration: 0.01ms !important;
    }
  }
</style>
</head>
<body>
<div id="appShell" class="app-shell">
  <!-- Frameless Edge/Corner Resize Handles -->
  <div class="resize-handle rh-n"  data-edge="n"></div>
  <div class="resize-handle rh-s"  data-edge="s"></div>
  <div class="resize-handle rh-w"  data-edge="w"></div>
  <div class="resize-handle rh-e"  data-edge="e"></div>
  <div class="resize-handle rh-nw" data-edge="nw"></div>
  <div class="resize-handle rh-ne" data-edge="ne"></div>
  <div class="resize-handle rh-sw" data-edge="sw"></div>
  <div class="resize-handle rh-se" data-edge="se"></div>

  <!-- Custom Frameless Title Bar -->
  <header class="titlebar">
    <div id="dragRegion" class="titlebar-drag pywebview-drag-region" ondblclick="toggleMaximize()">
      <span class="brand-mark" aria-hidden="true">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
          <path d="M9 18V5l12-2v13"/>
          <circle cx="6" cy="18" r="3"/>
          <circle cx="18" cy="16" r="3"/>
        </svg>
      </span>
      <span class="app-title" data-i18n="TopStar2 Studio">TopStar2 Studio</span>
      <span id="filePill" class="file-pill">
        <span class="file-pill-dot"></span>
        <span id="filePillText" class="file-pill-text" data-i18n="未加载曲包">未加载曲包</span>
      </span>
      <span id="unsavedTag" class="unsaved-tag" data-i18n="未保存">未保存</span>
      <span id="busyPill" class="busy-pill">
        <svg class="spin" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4">
          <path d="M21 12a9 9 0 1 1-6.219-8.56"/>
        </svg>
        <span id="busyText"></span>
      </span>
    </div>

    <div class="titlebar-controls">
      <!-- Language Segmented Pill -->
      <div class="seg-pill" role="group" aria-label="Language">
        <button id="langZhBtn" class="seg-btn" onclick="switchLang('zh')">中文</button>
        <button id="langEnBtn" class="seg-btn" onclick="switchLang('en')">EN</button>
      </div>

      <!-- Theme Segmented Pill -->
      <div class="seg-pill" role="group" aria-label="Theme">
        <button id="themeLightBtn" class="seg-btn icon-only" onclick="switchTheme('light')" title="Light">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="4"/>
            <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>
          </svg>
        </button>
        <button id="themeDarkBtn" class="seg-btn icon-only" onclick="switchTheme('dark')" title="Dark">
          <svg width="12.5" height="12.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>
          </svg>
        </button>
      </div>

      <span class="titlebar-sep"></span>

      <!-- Window Controls -->
      <div class="win-controls">
        <button id="btnMinimize" class="win-btn" onclick="winMinimize()" title="Minimize">
          <svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round">
            <line x1="2" y1="6" x2="10" y2="6"/>
          </svg>
        </button>
        <button id="btnMaximize" class="win-btn" onclick="toggleMaximize()" title="Maximize">
          <svg id="iconMax" width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.3">
            <rect x="2.2" y="2.2" width="7.6" height="7.6" rx="1.2"/>
          </svg>
          <svg id="iconRestore" class="hidden" width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.3">
            <rect x="1.8" y="3.4" width="6.4" height="6.4" rx="1"/>
            <path d="M3.8 3.4V2.5a.9.9 0 0 1 .9-.9h4.8a.9.9 0 0 1 .9.9v4.8a.9.9 0 0 1-.9.9h-.9"/>
          </svg>
        </button>
        <button id="btnClose" class="win-btn close" onclick="winClose()" title="Close">
          <svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round">
            <line x1="2.5" y1="2.5" x2="9.5" y2="9.5"/>
            <line x1="9.5" y1="2.5" x2="2.5" y2="9.5"/>
          </svg>
        </button>
      </div>
    </div>
  </header>

  <!-- Apple HIG Chrome vs. Canvas Workspace -->
  <main class="workspace">
    <!-- Top Toolbar Chrome Band -->
    <section class="toolbar-band">
      <div class="actions-row">
        <div class="actions-group">
          <button id="btnOpen" class="btn btn-tinted" onclick="openFile()" data-i18n-title="打开 pak / assetbundle (Ctrl+O)" title="打开 pak / assetbundle (Ctrl+O)">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>
            </svg>
            <span data-i18n="打开 pak / assetbundle">打开 pak / assetbundle</span>
          </button>

          <span class="toolbar-sep"></span>

          <button id="btnUnpack" class="btn btn-ghost" onclick="unpackPaks()" disabled>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/>
              <path d="m3.3 7 8.7 5 8.7-5M12 22V12"/>
            </svg>
            <span data-i18n="解包 pak">解包 pak</span>
          </button>

          <button id="btnExtractChart" class="btn btn-ghost" onclick="extractChart()" disabled>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
              <polyline points="14 2 14 8 20 8"/>
              <path d="M12 18v-6M9.5 15.5 12 18l2.5-2.5"/>
            </svg>
            <span data-i18n="提取谱面">提取谱面</span>
          </button>

          <span class="toolbar-sep"></span>

          <button id="btnExtractMainAudio" class="btn btn-ghost" onclick="extractAudio('main')" disabled>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
              <path d="M9 18V5l12-2v13"/>
              <circle cx="6" cy="18" r="3"/>
              <circle cx="18" cy="16" r="3"/>
            </svg>
            <span data-i18n="提取正式音频">提取正式音频</span>
          </button>

          <button id="btnExtractPreviewAudio" class="btn btn-ghost hidden" onclick="extractAudio('preview')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
              <path d="M12 3v12m0 0-3-3m3 3 3-3"/>
              <path d="M5 17v2a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-2"/>
            </svg>
            <span data-i18n="提取预览音频">提取预览音频</span>
          </button>

          <button id="btnExportCover" class="btn btn-ghost hidden" onclick="exportCover()">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
              <rect x="3" y="3" width="18" height="18" rx="2" ry="2"/>
              <circle cx="8.5" cy="8.5" r="1.5"/>
              <polyline points="21 15 16 10 5 21"/>
            </svg>
            <span data-i18n="提取封面">提取封面</span>
          </button>
        </div>
      </div>
    </section>

    <div class="workspace-body">
      <!-- Song Metadata & Media Showcase -->
      <section class="card">
        <div class="meta-row">
          <div class="field-group">
            <label class="field-label" for="inputSongId" data-i18n="歌曲 ID">歌曲 ID</label>
            <input id="inputSongId" class="input mono" type="text" autocomplete="off" spellcheck="false" data-i18n-placeholder="输入歌曲 ID" placeholder="输入歌曲 ID" disabled />
          </div>
          <div class="field-group">
            <label class="field-label" for="inputSongName" data-i18n="歌名">歌名</label>
            <input id="inputSongName" class="input" type="text" autocomplete="off" spellcheck="false" data-i18n-placeholder="输入歌名" placeholder="输入歌名" disabled />
          </div>
          <div class="field-group">
            <label class="field-label" for="inputSinger" data-i18n="歌手">歌手</label>
            <input id="inputSinger" class="input" type="text" autocomplete="off" spellcheck="false" data-i18n-placeholder="输入歌手" placeholder="输入歌手" disabled />
          </div>
          <button id="btnApplyInfo" class="btn btn-secondary" onclick="applyInfo()" disabled>
            <span class="btn-dot"></span>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
              <polyline points="20 6 9 17 4 12"/>
            </svg>
            <span data-i18n="应用歌曲信息">应用歌曲信息</span>
          </button>
        </div>

        <div class="card-divider"></div>

        <div id="mediaSection" class="media-section">
          <div id="coverWrap" class="cover-showcase" tabindex="0" role="button" onclick="openCoverLightbox()" onkeydown="if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); openCoverLightbox(); }">
            <img id="coverImg" class="cover-thumb" alt="Cover" />
            <span class="cover-zoom-badge mono">1:1</span>
          </div>

          <div class="media-right-col">
            <div class="media-controls">
              <button id="btnPlayMain" class="btn btn-secondary" onclick="playAudio('main')" data-i18n-title="播放或暂停正式音频 (Space)" title="播放或暂停正式音频 (Space)" disabled>
                <svg viewBox="0 0 24 24" fill="currentColor">
                  <path d="M7.5 5.25a1 1 0 0 1 1.52-.85l10.5 6.75a1 1 0 0 1 0 1.7L9.02 19.6a1 1 0 0 1-1.52-.85V5.25z"/>
                </svg>
                <span data-i18n="播放正式音频">播放正式音频</span>
              </button>

              <button id="btnPlayPreview" class="btn btn-secondary hidden" onclick="playAudio('preview')">
                <svg viewBox="0 0 24 24" fill="currentColor">
                  <path d="M7.5 5.25a1 1 0 0 1 1.52-.85l10.5 6.75a1 1 0 0 1 0 1.7L9.02 19.6a1 1 0 0 1-1.52-.85V5.25z"/>
                </svg>
                <span data-i18n="播放预览音频">播放预览音频</span>
              </button>

              <button id="btnPauseAudio" class="btn btn-secondary" onclick="togglePauseAudio()" data-i18n-title="暂停 / 继续播放 (Space)" title="暂停 / 继续播放 (Space)" disabled>
                <svg id="iconPause" viewBox="0 0 24 24" fill="currentColor">
                  <rect x="6" y="5" width="4.2" height="14" rx="1.2"/>
                  <rect x="13.8" y="5" width="4.2" height="14" rx="1.2"/>
                </svg>
                <svg id="iconResume" class="hidden" viewBox="0 0 24 24" fill="currentColor">
                  <path d="M7.5 5.25a1 1 0 0 1 1.52-.85l10.5 6.75a1 1 0 0 1 0 1.7L9.02 19.6a1 1 0 0 1-1.52-.85V5.25z"/>
                </svg>
                <span id="pauseBtnText" data-i18n="暂停播放">暂停播放</span>
              </button>

              <button id="btnStopAudio" class="btn btn-secondary" onclick="stopAudio()" disabled>
                <svg viewBox="0 0 24 24" fill="currentColor">
                  <rect x="6" y="6" width="12" height="12" rx="2"/>
                </svg>
                <span data-i18n="停止播放">停止播放</span>
              </button>
            </div>

            <div class="audio-progress-row">
              <span id="audioCurrentTime" class="audio-time mono">00:00</span>
              <div id="audioProgressHit" class="progress-hit disabled" tabindex="0" role="slider" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" aria-disabled="true" data-i18n-title="音频播放进度 (左右方向键快进/快退)" title="音频播放进度 (左右方向键快进/快退)">
                <div class="progress-track">
                  <div id="audioProgressFill" class="progress-fill"></div>
                  <div id="audioProgressThumb" class="progress-thumb"></div>
                </div>
              </div>
              <span id="audioDurationTime" class="audio-time end mono">00:00</span>
            </div>

            <div class="media-status-row">
              <div id="mediaMeta" class="media-meta tabular"></div>
              <div id="playingPill" class="playing-pill">
                <span class="pulse-dot"></span>
                <span id="playingText">正在播放正式音频</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- Hero Surface: Charts & Difficulties Table -->
      <section class="card chart-card">
        <div class="table-wrap">
          <table class="chart-table">
            <thead>
              <tr>
                <th class="col-diff" data-i18n="难度">难度</th>
                <th class="col-name" data-i18n="谱面">谱面</th>
                <th class="col-level" data-i18n="星级">星级</th>
                <th class="col-bpm">BPM</th>
                <th class="col-size" data-i18n="大小">大小</th>
                <th class="col-status" data-i18n="状态">状态</th>
              </tr>
            </thead>
            <tbody id="chartTbody"></tbody>
          </table>

          <div id="emptyState" class="empty-state" tabindex="0" role="button" onclick="openFile()" onkeydown="if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); openFile(); }">
            <div class="empty-icon">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
                <polyline points="17 8 12 3 7 8"/>
                <line x1="12" y1="3" x2="12" y2="15"/>
              </svg>
            </div>
            <div class="empty-title" data-i18n="尚未打开曲包">尚未打开曲包</div>
            <div class="empty-desc" data-i18n="将 .pak 或 .assetbundle 拖放到窗口任意位置，或点击上方打开按钮">
              将 .pak 或 .assetbundle 拖放到窗口任意位置，或点击上方打开按钮
            </div>
            <span class="empty-ext-badge mono">.pak / .assetbundle</span>
          </div>
        </div>

        <div class="level-editor-bar">
          <span id="levelEditorHint" class="level-editor-hint" data-i18n="先在列表里选中一个难度。">
            先在列表里选中一个难度。
          </span>
          <div id="levelEditorFields" class="level-editor-fields">
            <div class="level-editor-inputs">
              <span id="levelEditorBadge" class="pill pill-diff-easy"></span>
              <div class="inline-field">
                <label for="inputLevelName" data-i18n="名字">名字</label>
                <input id="inputLevelName" class="inline-input mono w-name" type="text" autocomplete="off" spellcheck="false" />
              </div>
              <div class="inline-field">
                <label for="inputLevelStar" data-i18n="星级">星级</label>
                <input id="inputLevelStar" class="inline-input tabular w-level" type="text" autocomplete="off" spellcheck="false" />
              </div>
              <div class="inline-field">
                <label for="inputLevelBpm">BPM</label>
                <input id="inputLevelBpm" class="inline-input tabular w-bpm" type="text" autocomplete="off" spellcheck="false" />
              </div>
            </div>
            <span class="level-editor-shortcut" data-i18n="按 Enter 应用修改">按 Enter 应用修改</span>
          </div>
        </div>
      </section>
    </div>

    <!-- Bottom Docked Footer Chrome -->
    <footer class="footer-dock">
      <div class="footer-left">
        <button id="btnReplaceChart" class="btn btn-secondary" onclick="replaceSelectedChart()" disabled>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
            <polyline points="17 1 21 5 17 9"/>
            <path d="M3 11V9a4 4 0 0 1 4-4h14"/>
            <polyline points="7 23 3 19 7 15"/>
            <path d="M21 13v2a4 4 0 0 1-4 4H3"/>
          </svg>
          <span data-i18n="替换选中的谱面">替换选中的谱面</span>
        </button>

        <button id="btnDeleteChart" class="btn btn-danger" onclick="promptDeleteChart()" data-i18n-title="删除选中的谱面 (Delete)" title="删除选中的谱面 (Delete)" disabled>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
            <polyline points="3 6 5 6 21 6"/>
            <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>
            <path d="M10 11v6M14 11v6"/>
            <path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>
          </svg>
          <span data-i18n="删除选中的谱面">删除选中的谱面</span>
        </button>

        <span class="toolbar-sep"></span>

        <button id="btnReplaceMainAudio" class="btn btn-ghost" onclick="replaceAudio('main')" disabled>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
            <path d="M2 10v3M6 6v11M10 3v18M14 8v7M18 5v13M22 10v3"/>
          </svg>
          <span data-i18n="替换正式音频">替换正式音频</span>
        </button>

        <button id="btnReplacePreviewAudio" class="btn btn-ghost hidden" onclick="replaceAudio('preview')">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
            <path d="M9 18V5l12-2v13"/>
            <circle cx="6" cy="18" r="3"/>
            <circle cx="18" cy="16" r="3"/>
          </svg>
          <span data-i18n="替换预览音频">替换预览音频</span>
        </button>

        <button id="btnReplaceCover" class="btn btn-ghost hidden" onclick="replaceCover()">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
            <rect x="3" y="3" width="18" height="18" rx="2" ry="2"/>
            <circle cx="8.5" cy="8.5" r="1.5"/>
            <polyline points="21 15 16 10 5 21"/>
          </svg>
          <span data-i18n="替换封面">替换封面</span>
        </button>
      </div>

      <div class="footer-right">
        <button id="btnSave" class="btn btn-primary" onclick="savePack()" data-i18n-title="保存修改 (Ctrl+S)" title="保存修改 (Ctrl+S)" disabled>
          <span class="save-dot"></span>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
            <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/>
            <polyline points="17 21 17 13 7 13 7 21"/>
            <polyline points="7 3 7 8 15 8"/>
          </svg>
          <span id="saveBtnLabel" data-i18n="保存">保存</span>
        </button>
      </div>
    </footer>
  </main>

  <!-- Full-Window Dropzone Overlay -->
  <div id="dropOverlay" class="drop-overlay" aria-hidden="true">
    <div class="drop-overlay-icon">
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
        <polyline points="17 8 12 3 7 8"/>
        <line x1="12" y1="3" x2="12" y2="15"/>
      </svg>
    </div>
    <div class="drop-overlay-title" data-i18n="释放以打开曲包文件">释放以打开曲包文件</div>
    <div class="drop-overlay-sub" data-i18n="支持 .pak 与 .assetbundle 格式">支持 .pak 与 .assetbundle 格式</div>
  </div>

  <!-- Toast Notifications -->
  <div id="toastStack" class="toast-stack" role="region" aria-live="polite"></div>

  <!-- Built-in In-App File & Folder Picker Modal -->
  <div id="filePickerBackdrop" class="modal-backdrop hidden" onclick="if (event.target === this) cancelFilePicker()">
    <div class="fp-modal-card" role="dialog" aria-modal="true" aria-labelledby="fpTitle">
      <div class="fp-head">
        <span id="fpTitle" class="modal-title"></span>
        <button class="win-btn" onclick="cancelFilePicker()" aria-label="Close">
          <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round">
            <line x1="2.5" y1="2.5" x2="9.5" y2="9.5"/><line x1="9.5" y1="2.5" x2="2.5" y2="9.5"/>
          </svg>
        </button>
      </div>
      <div class="fp-nav">
        <button id="fpUpBtn" type="button" class="btn btn-secondary fp-up-btn" onclick="fpGoUp()" data-i18n-title="上一级 (Backspace)" title="上一级 (Backspace)">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="19" x2="12" y2="5"/><polyline points="5 12 12 5 19 12"/></svg>
        </button>
        <input id="fpPathInput" class="input mono fp-path-input" type="text" autocomplete="off" spellcheck="false" />
        <button id="fpGoBtn" type="button" class="btn btn-secondary" style="height:30px;padding:0 10px" onclick="fpGoTypedPath()" data-i18n="前往">前往</button>
        <input id="fpFilterInput" class="input fp-filter-input" type="text" autocomplete="off" spellcheck="false" data-i18n-placeholder="筛选当前目录…" placeholder="筛选当前目录…" />
      </div>
      <div id="fpCrumbs" class="fp-crumbs"></div>
      <div class="fp-split">
        <aside id="fpSidebar" class="fp-sidebar"></aside>
        <div id="fpListWrap" class="fp-list-wrap" onclick="if (event.target === this || event.target.id === 'fpList') fpSelectEntry('')">
          <div id="fpList" class="fp-list" role="listbox"></div>
          <div id="fpEmpty" class="fp-empty hidden"></div>
        </div>
      </div>
      <div id="fpSaveRow" class="fp-save-row hidden">
        <label for="fpFilenameInput" class="fp-save-label" data-i18n="文件名">文件名</label>
        <input id="fpFilenameInput" class="input mono fp-filename-input" type="text" autocomplete="off" spellcheck="false" data-i18n-placeholder="输入文件名…" placeholder="输入文件名…" />
      </div>
      <div class="fp-foot">
        <div class="fp-foot-left">
          <button id="fpNativeBtn" type="button" class="btn btn-ghost" style="height:30px;padding:0 9px;font-size:12px" onclick="fpSwitchToNative()" data-i18n="系统弹窗…">系统弹窗…</button>
          <select id="fpExtSelect" class="fp-ext-select" onchange="fpOnExtChange()"></select>
        </div>
        <div class="fp-foot-right">
          <button type="button" class="btn btn-secondary" onclick="cancelFilePicker()" data-i18n="取消">取消</button>
          <button id="fpConfirmBtn" type="button" class="btn btn-primary" onclick="confirmFilePicker()" data-i18n="打开">打开</button>
        </div>
      </div>
    </div>
  </div>

  <!-- Theme-Matched Confirmation Modal -->
  <div id="modalBackdrop" class="modal-backdrop hidden" onclick="if (event.target === this) closeModal()">
    <div class="modal-card" role="dialog" aria-modal="true">
      <div id="modalTitle" class="modal-title"></div>
      <div id="modalMessage" class="modal-message"></div>
      <div class="modal-actions">
        <button id="modalCancelBtn" class="btn btn-secondary" onclick="closeModal()" data-i18n="取消">取消</button>
        <button id="modalConfirmBtn" class="btn btn-danger" onclick="confirmModal()" data-i18n="确认">确认</button>
      </div>
    </div>
  </div>

  <!-- Cover 1:1 Lightbox Modal -->
  <div id="coverModalBackdrop" class="modal-backdrop hidden" onclick="if (event.target === this) closeCoverLightbox()">
    <div class="cover-modal-card" role="dialog" aria-modal="true">
      <div class="cover-modal-header">
        <div>
          <span class="modal-title" data-i18n="封面预览">封面预览</span>
          <span id="coverModalDims" class="media-chip mono" style="margin-left: 8px;"></span>
        </div>
        <button class="win-btn" onclick="closeCoverLightbox()" aria-label="Close">
          <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round">
            <line x1="2.5" y1="2.5" x2="9.5" y2="9.5"/><line x1="9.5" y1="2.5" x2="2.5" y2="9.5"/>
          </svg>
        </button>
      </div>
      <div class="cover-modal-stage">
        <img id="coverModalImg" class="cover-modal-img" alt="Cover Full Size" />
      </div>
      <div class="modal-actions">
        <button class="btn btn-secondary" onclick="closeCoverLightbox(); exportCover();" data-i18n="提取封面">提取封面</button>
        <button class="btn btn-secondary" onclick="closeCoverLightbox(); replaceCover();" data-i18n="替换封面">替换封面</button>
        <button class="btn btn-tinted" onclick="closeCoverLightbox()" data-i18n="关闭">关闭</button>
      </div>
    </div>
  </div>
</div>

<script>
  const INITIAL_LANG_CODE = '__INITIAL_LANG_CODE__';
  const INITIAL_DICT = __INITIAL_DICT__;
  const store = {
    theme: document.documentElement.getAttribute('data-theme') || 'light',
    lang: INITIAL_LANG_CODE === 'en' ? 'en' : 'zh',
    dict: INITIAL_DICT || {},
    state: {
      loaded: false,
      sourceName: '',
      fromPak: false,
      canUnpack: false,
      hasPreview: false,
      canReplacePreview: false,
      hasCover: false,
      coverLabel: '',
      coverUrl: '',
      songId: '',
      songName: '',
      singer: '',
      mainAudioSize: '',
      previewAudioSize: '',
      isDirty: false,
      rows: [],
      playing: null,
    },
    draft: {
      songId: '',
      songName: '',
      singer: '',
      levels: [],
    },
    selectedIndex: null,
    maximized: false,
    busy: false,
    modalAction: null,
  };

  function tr(key, vars) {
    let text = (store.lang === 'zh') ? key : (store.dict[key] || key);
    if (vars) {
      for (const [k, v] of Object.entries(vars)) {
        text = text.replaceAll('{' + k + '}', String(v));
      }
    }
    return text;
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function diffBadgeClass(index, name) {
    const lower = (name || '').toLowerCase();
    if (lower.includes('easy')) return 'pill-diff-easy';
    if (lower.includes('normal')) return 'pill-diff-normal';
    if (lower.includes('hard')) return 'pill-diff-hard';
    if (lower.includes('expert') || lower.includes('master')) return 'pill-diff-expert';
    if (index === 0) return 'pill-diff-easy';
    if (index === 1) return 'pill-diff-normal';
    if (index === 2) return 'pill-diff-hard';
    if (index >= 3) return 'pill-diff-expert';
    return 'pill-diff-neutral';
  }

  function statusPillHtml(status) {
    if (status === 'replaced') {
      return `<span class="status-tag is-replaced">${escapeHtml(tr('已替换'))}</span>`;
    }
    if (status === 'added') {
      return `<span class="status-tag is-added">${escapeHtml(tr('已添加'))}</span>`;
    }
    if (status === 'deleted') {
      return `<span class="status-tag is-deleted">${escapeHtml(tr('已删除'))}</span>`;
    }
    if (status === 'normal') {
      return `<span class="status-tag is-normal">${escapeHtml(tr('正常'))}</span>`;
    }
    return `<span class="status-tag is-empty">${escapeHtml(tr('无谱面'))}</span>`;
  }

  function syncDraftFromState(st) {
    store.draft = {
      songId: st.songId || '',
      songName: st.songName || '',
      singer: st.singer || '',
      levels: (st.rows || []).map(r => ({
        name: r.name || '',
        level: r.level || '',
        bpm: r.bpm || '',
      })),
    };
  }

  function hasPendingDraftChanges() {
    const st = store.state;
    if (!st.loaded) return false;
    if (store.draft.songId !== (st.songId || '')) return true;
    if (store.draft.songName !== (st.songName || '')) return true;
    if (store.draft.singer !== (st.singer || '')) return true;
    for (let i = 0; i < st.rows.length; i++) {
      const r = st.rows[i];
      const d = store.draft.levels[i] || { name: '', level: '', bpm: '' };
      if ((d.name || '').trim() !== (r.name || '').trim()) return true;
      if ((d.level || '').trim() !== (r.level || '').trim()) return true;
      if ((d.bpm || '').trim() !== (r.bpm || '').trim()) return true;
    }
    return false;
  }

  function applyStaticI18n() {
    document.documentElement.setAttribute('lang', store.lang === 'zh' ? 'zh-CN' : 'en');
    document.title = tr('TopStar2 Studio');
    document.querySelectorAll('[data-i18n]').forEach(el => {
      const key = el.getAttribute('data-i18n');
      el.textContent = tr(key);
    });
    document.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
      const key = el.getAttribute('data-i18n-placeholder');
      el.placeholder = tr(key);
    });
    document.querySelectorAll('[data-i18n-title]').forEach(el => {
      const key = el.getAttribute('data-i18n-title');
      el.title = tr(key);
    });
    document.getElementById('langZhBtn').classList.toggle('active', store.lang === 'zh');
    document.getElementById('langEnBtn').classList.toggle('active', store.lang === 'en');
    document.getElementById('themeLightBtn').title = tr('切换到浅色模式');
    document.getElementById('themeDarkBtn').title = tr('切换到深色模式');
    document.getElementById('btnMinimize').title = tr('最小化');
    document.getElementById('btnMaximize').title = store.maximized ? tr('还原窗口') : tr('最大化');
    document.getElementById('btnClose').title = tr('关闭');
    document.getElementById('modalCancelBtn').textContent = tr('取消');
  }

  function applyTheme(theme) {
    store.theme = theme;
    document.documentElement.setAttribute('data-theme', theme);
    document.getElementById('themeLightBtn').classList.toggle('active', theme === 'light');
    document.getElementById('themeDarkBtn').classList.toggle('active', theme === 'dark');
  }

  function updateMaximizeUi(maximized) {
    store.maximized = !!maximized;
    document.getElementById('appShell').classList.toggle('maximized', store.maximized);
    document.getElementById('iconMax').classList.toggle('hidden', store.maximized);
    document.getElementById('iconRestore').classList.toggle('hidden', !store.maximized);
    document.getElementById('btnMaximize').title = store.maximized ? tr('还原窗口') : tr('最大化');
  }

  const audioCtrl = {
    el: new Audio(),
    cache: { main: null, preview: null },
    activeWhich: null,   // 'main' | 'preview' | null
    paused: false,
    usingFallback: false,
    dragging: false,
    dragRatio: 0,
    loadingToken: 0,
  };
  audioCtrl.el.preload = 'auto';

  function formatTime(sec) {
    if (!Number.isFinite(sec) || sec < 0) return '00:00';
    const total = Math.floor(sec);
    const m = Math.floor(total / 60);
    const s = total % 60;
    return String(m).padStart(2, '0') + ':' + String(s).padStart(2, '0');
  }

  function clearAudioCache(which) {
    const targets = which ? [which] : ['main', 'preview'];
    for (const key of targets) {
      if (audioCtrl.cache[key]) {
        URL.revokeObjectURL(audioCtrl.cache[key]);
        audioCtrl.cache[key] = null;
      }
      if (audioCtrl.activeWhich === key) {
        resetLocalAudio();
      }
    }
  }

  function resetLocalAudio() {
    audioCtrl.loadingToken++;
    try {
      audioCtrl.el.pause();
      audioCtrl.el.removeAttribute('src');
      audioCtrl.el.load();
    } catch (_) {}
    audioCtrl.activeWhich = null;
    audioCtrl.paused = false;
    audioCtrl.usingFallback = false;
    audioCtrl.dragging = false;
    store.state.playing = null;
    updateAudioUi();
  }

  function updateProgressDisplay() {
    const hit = document.getElementById('audioProgressHit');
    const fill = document.getElementById('audioProgressFill');
    const thumb = document.getElementById('audioProgressThumb');
    const curEl = document.getElementById('audioCurrentTime');
    const durEl = document.getElementById('audioDurationTime');

    const active = !!audioCtrl.activeWhich && !audioCtrl.usingFallback;
    const dur = active && Number.isFinite(audioCtrl.el.duration) && audioCtrl.el.duration > 0
      ? audioCtrl.el.duration : 0;
    const cur = active
      ? (audioCtrl.dragging ? audioCtrl.dragRatio * dur : (audioCtrl.el.currentTime || 0))
      : 0;
    const pct = dur > 0 ? Math.max(0, Math.min(100, (cur / dur) * 100)) : 0;

    const isDisabled = !active || dur <= 0;
    hit.classList.toggle('disabled', isDisabled);
    hit.setAttribute('aria-disabled', isDisabled ? 'true' : 'false');
    hit.setAttribute('aria-valuenow', String(Math.round(pct)));
    fill.style.width = pct.toFixed(2) + '%';
    thumb.style.left = pct.toFixed(2) + '%';
    curEl.textContent = formatTime(cur);
    durEl.textContent = formatTime(dur);
  }

  function updateAudioUi() {
    const loaded = store.state.loaded;
    const activeWhich = audioCtrl.activeWhich || store.state.playing;
    const isPaused = !!audioCtrl.activeWhich && audioCtrl.paused;
    const isPlaying = !!activeWhich && !isPaused;
    const canPause = loaded && !!audioCtrl.activeWhich && !audioCtrl.usingFallback;

    document.getElementById('btnPlayMain').classList.toggle('is-active-track', activeWhich === 'main');
    document.getElementById('btnPlayPreview').classList.toggle('is-active-track', activeWhich === 'preview');

    const pauseBtn = document.getElementById('btnPauseAudio');
    pauseBtn.disabled = !canPause;
    document.getElementById('iconPause').classList.toggle('hidden', isPaused);
    document.getElementById('iconResume').classList.toggle('hidden', !isPaused);
    document.getElementById('pauseBtnText').textContent = isPaused ? tr('继续播放') : tr('暂停播放');

    document.getElementById('btnStopAudio').disabled = !loaded || !activeWhich;

    const pill = document.getElementById('playingPill');
    const txt = document.getElementById('playingText');
    if (activeWhich) {
      if (isPaused) {
        txt.textContent = activeWhich === 'preview' ? tr('已暂停预览音频') : tr('已暂停正式音频');
      } else {
        txt.textContent = activeWhich === 'preview' ? tr('正在播放预览音频') : tr('正在播放正式音频');
      }
      pill.classList.toggle('paused', isPaused);
      pill.classList.add('visible');
    } else {
      pill.classList.remove('visible', 'paused');
    }

    updateProgressDisplay();
  }

  function bindAudioEvents() {
    const el = audioCtrl.el;
    el.addEventListener('loadedmetadata', updateProgressDisplay);
    el.addEventListener('durationchange', updateProgressDisplay);
    el.addEventListener('timeupdate', () => {
      if (!audioCtrl.dragging) updateProgressDisplay();
    });
    el.addEventListener('ended', () => {
      audioCtrl.activeWhich = null;
      audioCtrl.paused = false;
      store.state.playing = null;
      try { el.currentTime = 0; } catch (_) {}
      updateAudioUi();
    });

    const hit = document.getElementById('audioProgressHit');
    function ratioFromClientX(clientX) {
      const rect = hit.getBoundingClientRect();
      if (!rect.width) return 0;
      return Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
    }

    hit.addEventListener('pointerdown', e => {
      if (hit.classList.contains('disabled')) return;
      e.preventDefault();
      hit.setPointerCapture(e.pointerId);
      audioCtrl.dragging = true;
      hit.classList.add('dragging');
      audioCtrl.dragRatio = ratioFromClientX(e.clientX);
      updateProgressDisplay();
    });

    hit.addEventListener('pointermove', e => {
      if (!audioCtrl.dragging) return;
      audioCtrl.dragRatio = ratioFromClientX(e.clientX);
      updateProgressDisplay();
    });

    const finishDrag = e => {
      if (!audioCtrl.dragging) return;
      audioCtrl.dragRatio = ratioFromClientX(e.clientX);
      const dur = audioCtrl.el.duration;
      if (Number.isFinite(dur) && dur > 0) {
        audioCtrl.el.currentTime = audioCtrl.dragRatio * dur;
      }
      audioCtrl.dragging = false;
      hit.classList.remove('dragging');
      updateProgressDisplay();
    };
    hit.addEventListener('pointerup', finishDrag);
    hit.addEventListener('pointercancel', finishDrag);

    hit.addEventListener('keydown', e => {
      if (hit.classList.contains('disabled')) return;
      const dur = audioCtrl.el.duration;
      if (!Number.isFinite(dur) || dur <= 0) return;
      const step = e.shiftKey ? 15 : 5;
      if (e.key === 'ArrowLeft') {
        e.preventDefault();
        audioCtrl.el.currentTime = Math.max(0, (audioCtrl.el.currentTime || 0) - step);
        updateProgressDisplay();
      } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        audioCtrl.el.currentTime = Math.min(dur, (audioCtrl.el.currentTime || 0) + step);
        updateProgressDisplay();
      } else if (e.key === 'Home') {
        e.preventDefault();
        audioCtrl.el.currentTime = 0;
        updateProgressDisplay();
      } else if (e.key === 'End') {
        e.preventDefault();
        audioCtrl.el.currentTime = dur;
        updateProgressDisplay();
      }
    });
  }

  function updatePendingAndDirtyIndicators() {
    const st = store.state;
    const pending = hasPendingDraftChanges();
    const unsaved = st.loaded && (st.isDirty || pending);

    const filePill = document.getElementById('filePill');
    filePill.classList.toggle('dirty', unsaved);
    document.getElementById('unsavedTag').classList.toggle('visible', unsaved);

    const applyBtn = document.getElementById('btnApplyInfo');
    applyBtn.disabled = !st.loaded || store.busy;
    applyBtn.classList.toggle('pending-accent', pending);

    const saveBtn = document.getElementById('btnSave');
    saveBtn.disabled = !st.loaded || store.busy;
    saveBtn.classList.toggle('has-unsaved', unsaved);
  }

  function renderLevelEditor() {
    const st = store.state;
    const hint = document.getElementById('levelEditorHint');
    const fields = document.getElementById('levelEditorFields');
    const idx = store.selectedIndex;

    if (!st.loaded || idx === null || idx < 0 || idx >= st.rows.length) {
      hint.classList.remove('hidden');
      hint.textContent = tr('先在列表里选中一个难度。');
      fields.classList.remove('visible');
      return;
    }

    const row = st.rows[idx];
    const draft = store.draft.levels[idx] || { name: '', level: '', bpm: '' };
    hint.classList.add('hidden');
    fields.classList.add('visible');

    const badge = document.getElementById('levelEditorBadge');
    badge.className = 'pill ' + diffBadgeClass(idx, row.name);
    badge.textContent = tr('难度 {n}', { n: idx + 1 });

    const nameEl = document.getElementById('inputLevelName');
    const starEl = document.getElementById('inputLevelStar');
    const bpmEl = document.getElementById('inputLevelBpm');
    if (document.activeElement !== nameEl) nameEl.value = draft.name;
    if (document.activeElement !== starEl) starEl.value = draft.level;
    if (document.activeElement !== bpmEl) bpmEl.value = draft.bpm;
  }

  function renderTable() {
    const st = store.state;
    const tbody = document.getElementById('chartTbody');
    const emptyState = document.getElementById('emptyState');

    if (!st.loaded || !st.rows.length) {
      tbody.innerHTML = '';
      emptyState.classList.remove('hidden');
      return;
    }
    emptyState.classList.add('hidden');

    tbody.innerHTML = st.rows.map((row, idx) => {
      const isSelected = idx === store.selectedIndex;
      const selected = isSelected ? 'selected' : '';
      const diffCls = diffBadgeClass(idx, row.name);
      const diffLabel = tr('难度 {n}', { n: idx + 1 });
      const nameHtml = row.name
        ? `<span class="mono">${escapeHtml(row.name)}</span>`
        : `<span class="cell-muted">${escapeHtml(tr('无谱面'))}</span>`;
      const levelText = row.level ? escapeHtml(row.level) : '—';
      const bpmText = row.bpm ? escapeHtml(row.bpm) : '—';
      const sizeText = row.sizeText ? escapeHtml(row.sizeText) : '—';

      return `
        <tr class="${selected}" tabindex="0" aria-selected="${isSelected ? 'true' : 'false'}" data-index="${idx}" onclick="selectRow(${idx})">
          <td><span class="pill ${diffCls}">${escapeHtml(diffLabel)}</span></td>
          <td>${nameHtml}</td>
          <td class="col-num tabular ${row.level ? '' : 'cell-muted'}">${levelText}</td>
          <td class="col-num tabular ${row.bpm ? '' : 'cell-muted'}">${bpmText}</td>
          <td class="col-num tabular ${row.size ? '' : 'cell-muted'}">${sizeText}</td>
          <td class="col-status">${statusPillHtml(row.status)}</td>
        </tr>
      `;
    }).join('');
  }

  function render() {
    const st = store.state;
    const loaded = !!st.loaded;

    // Header file pill
    const filePill = document.getElementById('filePill');
    const filePillText = document.getElementById('filePillText');
    filePill.classList.toggle('loaded', loaded);
    filePillText.textContent = loaded ? st.sourceName : tr('未加载曲包');
    filePill.title = loaded ? st.sourcePath : '';

    // Top action buttons
    const selectedRow = (loaded && store.selectedIndex !== null && st.rows[store.selectedIndex])
      ? st.rows[store.selectedIndex] : null;
    const btnOpen = document.getElementById('btnOpen');
    btnOpen.disabled = store.busy;
    btnOpen.classList.toggle('btn-tinted', !loaded);
    btnOpen.classList.toggle('btn-secondary', loaded);
    document.getElementById('btnUnpack').disabled = !loaded || !st.canUnpack || store.busy;
    document.getElementById('btnExtractChart').disabled = !selectedRow || !selectedRow.pathId || store.busy;
    document.getElementById('btnExtractMainAudio').disabled = !loaded || store.busy;

    const btnExtPrev = document.getElementById('btnExtractPreviewAudio');
    btnExtPrev.classList.toggle('hidden', !st.canReplacePreview);
    btnExtPrev.disabled = store.busy;

    const btnExpCover = document.getElementById('btnExportCover');
    btnExpCover.classList.toggle('hidden', !st.hasCover);
    btnExpCover.disabled = store.busy;

    // Metadata inputs
    const idEl = document.getElementById('inputSongId');
    const nameEl = document.getElementById('inputSongName');
    const singerEl = document.getElementById('inputSinger');
    idEl.disabled = !loaded || store.busy;
    nameEl.disabled = !loaded || store.busy;
    singerEl.disabled = !loaded || store.busy;
    if (document.activeElement !== idEl) idEl.value = loaded ? store.draft.songId : '';
    if (document.activeElement !== nameEl) nameEl.value = loaded ? store.draft.songName : '';
    if (document.activeElement !== singerEl) singerEl.value = loaded ? store.draft.singer : '';

    // Cover showcase
    const mediaSection = document.getElementById('mediaSection');
    const coverWrap = document.getElementById('coverWrap');
    const coverImg = document.getElementById('coverImg');
    const showCover = loaded && st.hasCover && !!st.coverUrl;
    mediaSection.classList.toggle('has-cover', showCover);
    if (showCover) {
      coverImg.src = st.coverUrl;
      coverWrap.title = tr('封面 {size}', { size: st.coverLabel }) + ' · ' + tr('点击查看大图');
      coverWrap.classList.add('visible');
    } else {
      coverWrap.classList.remove('visible');
      coverImg.removeAttribute('src');
    }

    // Audio buttons
    document.getElementById('btnPlayMain').disabled = !loaded || store.busy;
    const btnPlayPrev = document.getElementById('btnPlayPreview');
    btnPlayPrev.classList.toggle('hidden', !st.canReplacePreview);
    btnPlayPrev.disabled = store.busy;
    updateAudioUi();

    // Media metadata summary (quiet inline text prevents wrap jitter on playback)
    const metaParts = [];
    if (loaded) {
      metaParts.push(`<span class="media-meta-item">${escapeHtml(tr('正式音频 {size}', { size: st.mainAudioSize }))}</span>`);
      if (st.canReplacePreview && st.previewAudioSize) {
        metaParts.push(`<span class="media-meta-item">${escapeHtml(tr('预览音频 {size}', { size: st.previewAudioSize }))}</span>`);
      }
      if (st.hasCover && st.coverLabel) {
        metaParts.push(`<span class="media-meta-item">${escapeHtml(tr('封面 {size}', { size: st.coverLabel }))}</span>`);
      }
    }
    document.getElementById('mediaMeta').innerHTML = metaParts.join('<span class="media-meta-sep">·</span>');

    // Table & inline editor
    renderTable();
    renderLevelEditor();

    // Footer dock buttons
    document.getElementById('btnReplaceChart').disabled = !selectedRow || store.busy;
    document.getElementById('btnDeleteChart').disabled = !selectedRow || !selectedRow.pathId || store.busy;
    document.getElementById('btnReplaceMainAudio').disabled = !loaded || store.busy;

    const btnRepPrev = document.getElementById('btnReplacePreviewAudio');
    btnRepPrev.classList.toggle('hidden', !st.canReplacePreview);
    btnRepPrev.disabled = store.busy;

    const btnRepCover = document.getElementById('btnReplaceCover');
    btnRepCover.classList.toggle('hidden', !st.hasCover);
    btnRepCover.disabled = store.busy;

    updatePendingAndDirtyIndicators();
  }

  function applyIncomingState(newState, keepSelection) {
    const prevIdx = store.selectedIndex;
    store.state = newState;
    syncDraftFromState(newState);

    if (!newState.loaded || !newState.rows.length) {
      store.selectedIndex = null;
    } else if (typeof newState.selectIndex === 'number' && newState.selectIndex < newState.rows.length) {
      store.selectedIndex = newState.selectIndex;
    } else if (keepSelection && prevIdx !== null && prevIdx < newState.rows.length) {
      store.selectedIndex = prevIdx;
    } else {
      store.selectedIndex = 0;
    }
    render();
  }

  function selectRow(index, focusRow = false) {
    if (!store.state.loaded || index < 0 || index >= store.state.rows.length) return;
    store.selectedIndex = index;
    render();
    if (focusRow) {
      const rowEl = document.querySelector(`#chartTbody tr[data-index="${index}"]`);
      if (rowEl) {
        rowEl.focus();
        rowEl.scrollIntoView({ block: 'nearest' });
      }
    }
  }

  function hasUnsavedChanges() {
    return !!(store.state.loaded && (store.state.isDirty || hasPendingDraftChanges()));
  }

  function guardUnsaved(onProceed) {
    if (!hasUnsavedChanges()) {
      onProceed();
      return;
    }
    openModal({
      title: tr('放弃未保存的修改？'),
      message: tr('当前曲包还有未保存的修改，继续操作将丢失这些更改。'),
      confirmText: tr('放弃并继续'),
      danger: true,
      onConfirm: onProceed,
    });
  }

  // --- Toast & Modal Helpers ---

  function showToast(type, title, detail) {
    const stack = document.getElementById('toastStack');
    const el = document.createElement('div');
    el.className = 'toast ' + (type || 'info');
    const iconSvg = type === 'success'
      ? '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>'
      : type === 'error'
        ? '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>'
        : '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>';

    el.innerHTML = `
      <span class="toast-icon">${iconSvg}</span>
      <div class="toast-body">
        <div class="toast-title">${escapeHtml(title || '')}</div>
        ${detail ? `<div class="toast-detail">${escapeHtml(detail)}</div>` : ''}
      </div>
      <button class="toast-close" aria-label="Close">
        <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round">
          <line x1="2.5" y1="2.5" x2="9.5" y2="9.5"/><line x1="9.5" y1="2.5" x2="2.5" y2="9.5"/>
        </svg>
      </button>
    `;

    let timer = null;
    const dismiss = () => {
      if (timer) clearTimeout(timer);
      el.style.opacity = '0';
      el.style.transform = 'translateY(4px)';
      el.style.transition = 'opacity 140ms ease, transform 140ms ease';
      setTimeout(() => el.remove(), 150);
    };
    el.querySelector('.toast-close').onclick = dismiss;
    el.addEventListener('mouseenter', () => { if (timer) clearTimeout(timer); });
    el.addEventListener('mouseleave', () => { timer = setTimeout(dismiss, 2800); });
    stack.appendChild(el);
    while (stack.children.length > 4) {
      stack.firstElementChild.remove();
    }
    timer = setTimeout(dismiss, type === 'error' ? 5600 : 3800);
  }

  let lastModalFocus = null;
  function rememberModalFocus() {
    lastModalFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  }
  function restoreModalFocus() {
    if (lastModalFocus && document.contains(lastModalFocus)) {
      try { lastModalFocus.focus(); } catch (_) {}
    }
    lastModalFocus = null;
  }

  function openModal({ title, message, confirmText, danger = true, onConfirm }) {
    rememberModalFocus();
    document.getElementById('modalTitle').textContent = title;
    document.getElementById('modalMessage').textContent = message;
    const confirmBtn = document.getElementById('modalConfirmBtn');
    confirmBtn.textContent = confirmText;
    confirmBtn.className = danger ? 'btn btn-danger' : 'btn btn-primary';
    store.modalAction = onConfirm;
    document.getElementById('modalBackdrop').classList.remove('hidden');
    requestAnimationFrame(() => {
      const target = danger ? document.getElementById('modalCancelBtn') : confirmBtn;
      if (target) target.focus();
    });
  }

  function closeModal() {
    store.modalAction = null;
    document.getElementById('modalBackdrop').classList.add('hidden');
    restoreModalFocus();
  }

  async function confirmModal() {
    const fn = store.modalAction;
    closeModal();
    if (fn) await fn();
  }

  function openCoverLightbox() {
    if (!store.state.loaded || !store.state.coverUrl) return;
    rememberModalFocus();
    document.getElementById('coverModalImg').src = store.state.coverUrl;
    document.getElementById('coverModalDims').textContent = store.state.coverLabel || '';
    document.getElementById('coverModalBackdrop').classList.remove('hidden');
    requestAnimationFrame(() => {
      const closeBtn = document.querySelector('#coverModalBackdrop .win-btn');
      if (closeBtn) closeBtn.focus();
    });
  }

  function closeCoverLightbox() {
    document.getElementById('coverModalBackdrop').classList.add('hidden');
    restoreModalFocus();
  }

  // --- Built-in In-App File & Folder Picker Controller ---

  const fpState = {
    open: false,
    reqId: null,
    mode: 'open',
    isComputer: false,
    currentPath: '',
    parentPath: '',
    selectedPath: '',
    selectedIsDir: false,
    filters: [],
    filterIdx: 0,
    searchText: '',
    breadcrumbs: [],
    places: [],
    drives: [],
    entries: [],
    errorCode: '',
  };

  function fpActiveExts() {
    const f = fpState.filters[fpState.filterIdx];
    return (f && Array.isArray(f.exts)) ? f.exts : [];
  }

  function fpDefaultExt() {
    const exts = fpActiveExts();
    return exts.length ? exts[0] : '';
  }

  function fpVisibleEntries() {
    const kw = (fpState.searchText || '').trim().toLowerCase();
    if (!kw) return fpState.entries;
    return fpState.entries.filter(e => (e.name || '').toLowerCase().includes(kw));
  }

  function fpCloseUi() {
    fpState.open = false;
    document.getElementById('filePickerBackdrop').classList.add('hidden');
    restoreModalFocus();
  }

  async function fpFinish(payload) {
    const reqId = fpState.reqId;
    fpState.reqId = null;
    fpCloseUi();
    if (reqId && window.pywebview && window.pywebview.api && window.pywebview.api.resolve_file_picker) {
      await window.pywebview.api.resolve_file_picker(reqId, payload);
    }
  }

  function cancelFilePicker() {
    if (!fpState.open) return;
    fpFinish({ cancelled: true });
  }

  function fpSwitchToNative() {
    if (!fpState.open) return;
    fpFinish({ useNative: true });
  }

  function fpGoUp() {
    if (fpState.parentPath) fpLoadPath(fpState.parentPath);
  }

  function fpGoTypedPath() {
    const val = (document.getElementById('fpPathInput').value || '').trim();
    if (val) fpLoadPath(val);
  }

  function fpOnExtChange() {
    const sel = document.getElementById('fpExtSelect');
    fpState.filterIdx = Math.max(0, parseInt(sel.value, 10) || 0);
    fpLoadPath(fpState.isComputer ? '__computer__' : fpState.currentPath);
  }

  function fpSelectEntry(path, isDir = false, name = '') {
    fpState.selectedPath = path || '';
    fpState.selectedIsDir = !!isDir;
    const selLow = fpState.selectedPath.toLowerCase();
    document.querySelectorAll('#fpList .fp-row').forEach(el => {
      const hit = !!selLow && (el.dataset.path || '').toLowerCase() === selLow;
      el.classList.toggle('selected', hit);
      el.setAttribute('aria-selected', hit ? 'true' : 'false');
    });
    if (fpState.mode === 'save' && !isDir && name) {
      document.getElementById('fpFilenameInput').value = name;
    }
  }

  function renderFilePicker() {
    if (!fpState.open) return;
    const titleKey = fpState.mode === 'save' ? '保存文件' : (fpState.mode === 'folder' ? '选择文件夹' : '选择文件');
    const okKey = fpState.mode === 'save' ? '保存' : (fpState.mode === 'folder' ? '选择此文件夹' : '打开');
    document.getElementById('fpTitle').textContent = tr(titleKey);
    document.getElementById('fpConfirmBtn').textContent = tr(okKey);

    const pathInput = document.getElementById('fpPathInput');
    pathInput.value = fpState.isComputer ? '' : fpState.currentPath;
    pathInput.placeholder = fpState.isComputer ? tr('此电脑') : '';
    document.getElementById('fpUpBtn').disabled = fpState.isComputer || !fpState.parentPath;

    const saveRow = document.getElementById('fpSaveRow');
    saveRow.classList.toggle('hidden', fpState.mode !== 'save');

    const extSel = document.getElementById('fpExtSelect');
    extSel.classList.toggle('hidden', fpState.mode === 'folder' || !fpState.filters.length);
    extSel.innerHTML = '';
    fpState.filters.forEach((f, idx) => {
      const opt = document.createElement('option');
      opt.value = String(idx);
      opt.textContent = f.label;
      if (idx === fpState.filterIdx) opt.selected = true;
      extSel.appendChild(opt);
    });

    // Breadcrumbs
    const crumbs = document.getElementById('fpCrumbs');
    crumbs.innerHTML = '';
    const addCrumb = (label, path, isActive) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = `fp-crumb ${isActive ? 'active' : ''}`;
      b.textContent = label;
      b.addEventListener('click', () => fpLoadPath(path));
      crumbs.appendChild(b);
    };
    addCrumb(tr('此电脑'), '__computer__', fpState.isComputer);
    fpState.breadcrumbs.forEach((c, idx) => {
      const sep = document.createElement('span');
      sep.className = 'fp-crumb-sep';
      sep.textContent = '›';
      crumbs.appendChild(sep);
      addCrumb(c.label, c.path, !fpState.isComputer && idx === fpState.breadcrumbs.length - 1);
    });
    crumbs.scrollLeft = crumbs.scrollWidth;

    // Sidebar
    const side = document.getElementById('fpSidebar');
    side.innerHTML = '';
    const folderSvg = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>';
    const driveSvg = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="13" width="20" height="8" rx="2"/><path d="M6 17h.01M10 17h.01"/><path d="M5.45 5.11 2 13h20l-3.45-7.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/></svg>';
    const fileSvg = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>';
    const curLow = (fpState.currentPath || '').toLowerCase();

    if (fpState.places.length) {
      const hdr = document.createElement('div');
      hdr.className = 'fp-side-section';
      hdr.textContent = tr('快捷位置');
      side.appendChild(hdr);
      for (const pl of fpState.places) {
        const btn = document.createElement('button');
        btn.type = 'button';
        const active = !fpState.isComputer && pl.path.toLowerCase() === curLow;
        btn.className = `fp-side-item ${active ? 'active' : ''}`;
        btn.title = pl.path;
        btn.innerHTML = `${folderSvg}<span>${escapeHtml(tr(pl.labelKey))}</span>`;
        btn.addEventListener('click', () => fpLoadPath(pl.path));
        side.appendChild(btn);
      }
    }

    const dHdr = document.createElement('div');
    dHdr.className = 'fp-side-section';
    dHdr.textContent = tr('此电脑');
    side.appendChild(dHdr);
    for (const d of fpState.drives) {
      const btn = document.createElement('button');
      btn.type = 'button';
      const active = !fpState.isComputer && d.path.toLowerCase() === curLow;
      btn.className = `fp-side-item ${active ? 'active' : ''}`;
      const lbl = d.label ? `${d.label} (${d.letter})` : `${tr('本地磁盘')} (${d.letter})`;
      btn.title = d.path;
      btn.innerHTML = `${driveSvg}<span>${escapeHtml(lbl)}</span>`;
      btn.addEventListener('click', () => fpLoadPath(d.path));
      side.appendChild(btn);
    }

    // Entries list
    const listEl = document.getElementById('fpList');
    const emptyEl = document.getElementById('fpEmpty');
    const vis = fpVisibleEntries();
    listEl.innerHTML = '';
    if (!vis.length) {
      emptyEl.classList.remove('hidden');
      emptyEl.textContent = fpState.errorCode === 'access_denied' ? tr('没有权限访问此目录') : tr('此目录下没有匹配的文件或文件夹');
    } else {
      emptyEl.classList.add('hidden');
      const frag = document.createDocumentFragment();
      const selLow = (fpState.selectedPath || '').toLowerCase();
      for (const item of vis) {
        const row = document.createElement('div');
        const isSel = !!selLow && (item.path || '').toLowerCase() === selLow;
        row.className = `fp-row ${isSel ? 'selected' : ''}`;
        row.dataset.path = item.path;
        row.dataset.isDir = item.isDir ? '1' : '0';
        row.tabIndex = 0;
        row.setAttribute('role', 'option');
        row.setAttribute('aria-selected', isSel ? 'true' : 'false');
        const icon = item.isDrive ? driveSvg : (item.isDir ? folderSvg : fileSvg);
        const metaHtml = item.isDir
          ? ''
          : `<span class="fp-row-meta">${item.ext ? `<span class="fp-ext-pill mono">${escapeHtml(item.ext)}</span>` : ''}<span class="tabular">${escapeHtml(item.sizeText || '')}</span></span>`;
        row.innerHTML = `
          <div class="fp-row-main">
            <span class="fp-row-icon ${item.isDir ? 'is-dir' : ''}">${icon}</span>
            <span class="fp-row-name" title="${escapeHtml(item.name)}">${escapeHtml(item.name)}</span>
          </div>
          ${metaHtml}
        `;
        row.addEventListener('click', e => {
          e.stopPropagation();
          fpSelectEntry(item.path, item.isDir, item.name);
        });
        row.addEventListener('dblclick', e => {
          e.stopPropagation();
          if (item.isDir) {
            fpLoadPath(item.path);
          } else {
            fpSelectEntry(item.path, false, item.name);
            confirmFilePicker();
          }
        });
        frag.appendChild(row);
      }
      listEl.appendChild(frag);
    }
  }

  async function fpLoadPath(path) {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.browse_fs) return;
    const res = await window.pywebview.api.browse_fs(path, fpActiveExts(), fpState.mode);
    if (!res || !res.ok) {
      showToast('error', tr('路径不存在，请检查后重试'));
      return;
    }
    fpState.isComputer = !!res.isComputer;
    fpState.currentPath = res.path || '';
    fpState.parentPath = res.parent || '';
    fpState.selectedPath = '';
    fpState.selectedIsDir = false;
    fpState.searchText = '';
    document.getElementById('fpFilterInput').value = '';
    fpState.breadcrumbs = res.breadcrumbs || [];
    fpState.places = res.places || [];
    fpState.drives = res.drives || [];
    fpState.entries = res.entries || [];
    fpState.errorCode = res.errorCode || '';
    renderFilePicker();
    document.getElementById('fpListWrap').scrollTop = 0;
  }

  async function openInAppFilePicker(payload) {
    rememberModalFocus();
    fpState.open = true;
    fpState.reqId = payload.reqId;
    fpState.mode = payload.mode || 'open';
    fpState.filters = Array.isArray(payload.filters) ? payload.filters : [];
    fpState.filterIdx = 0;
    fpState.searchText = '';
    document.getElementById('fpFilterInput').value = '';
    document.getElementById('fpFilenameInput').value = payload.saveFilename || '';
    document.getElementById('filePickerBackdrop').classList.remove('hidden');
    await fpLoadPath(payload.directory || '');
    requestAnimationFrame(() => {
      if (fpState.mode === 'save') {
        const fn = document.getElementById('fpFilenameInput');
        fn.focus();
        fn.select();
      } else {
        document.getElementById('fpConfirmBtn').focus();
      }
    });
  }

  async function confirmFilePicker() {
    if (!fpState.open) return;
    if (fpState.mode === 'folder') {
      const target = (fpState.selectedPath && fpState.selectedIsDir) ? fpState.selectedPath : fpState.currentPath;
      if (!target || target === '__computer__') {
        showToast('error', tr('路径不存在，请检查后重试'));
        return;
      }
      await fpFinish({ cancelled: false, path: target });
      return;
    }

    if (fpState.mode === 'open') {
      if (fpState.selectedPath && fpState.selectedIsDir) {
        await fpLoadPath(fpState.selectedPath);
        return;
      }
      if (!fpState.selectedPath) {
        showToast('info', tr('请先选择一个文件'));
        return;
      }
      await fpFinish({ cancelled: false, path: fpState.selectedPath });
      return;
    }

    // Save mode
    const rawName = (document.getElementById('fpFilenameInput').value || '').trim();
    if (!rawName) {
      showToast('error', tr('请输入有效的文件名'));
      return;
    }
    const baseDir = (fpState.selectedPath && fpState.selectedIsDir) ? fpState.selectedPath : fpState.currentPath;
    const chk = await window.pywebview.api.check_save_target(baseDir, rawName, fpDefaultExt());
    if (!chk || !chk.ok) {
      showToast('error', tr(chk && chk.code === 'not_dir' ? '路径不存在，请检查后重试' : '请输入有效的文件名'));
      return;
    }
    if (chk.exists) {
      openModal({
        title: tr('覆盖确认'),
        message: tr('文件 {name} 已存在，是否覆盖？', { name: chk.filename }),
        confirmText: tr('覆盖保存'),
        danger: true,
        onConfirm: async () => {
          await fpFinish({ cancelled: false, path: chk.path });
        },
      });
      return;
    }
    await fpFinish({ cancelled: false, path: chk.path });
  }

  // --- Backend Event Bus ---

  window.__onBackendEvent = function(eventName, payload) {
    if (eventName === 'file_picker_open') {
      openInAppFilePicker(payload || {});
    } else if (eventName === 'state') {
      applyIncomingState(payload, true);
    } else if (eventName === 'toast') {
      showToast(payload.type, payload.title, payload.detail);
    } else if (eventName === 'busy') {
      store.busy = !!payload.active;
      const pill = document.getElementById('busyPill');
      document.getElementById('busyText').textContent = payload.label || '';
      pill.classList.toggle('visible', store.busy);
      render();
    } else if (eventName === 'audio') {
      if (audioCtrl.usingFallback || !payload.playing) {
        store.state.playing = payload.playing || null;
        if (!payload.playing && audioCtrl.usingFallback) {
          audioCtrl.activeWhich = null;
          audioCtrl.usingFallback = false;
        }
        updateAudioUi();
      }
    } else if (eventName === 'audio_reset') {
      clearAudioCache(payload && payload.which ? payload.which : null);
    } else if (eventName === 'window_state') {
      updateMaximizeUi(!!payload.maximized);
    } else if (eventName === 'drop_end') {
      dragDepth = 0;
      document.getElementById('dropOverlay').classList.remove('active');
    } else if (eventName === 'drop_pack_request') {
      const dropPath = payload && payload.path;
      if (!dropPath || store.busy) return;
      guardUnsaved(async () => {
        if (window.pywebview && window.pywebview.api) {
          await window.pywebview.api.load_dropped_path(dropPath);
        }
      });
    }
  };

  // --- API Actions ---

  async function switchTheme(theme) {
    applyTheme(theme);
    if (window.pywebview && window.pywebview.api) {
      await window.pywebview.api.set_theme(theme);
    }
  }

  async function switchLang(lang) {
    if (!window.pywebview || !window.pywebview.api) return;
    const res = await window.pywebview.api.set_language(lang);
    if (res && res.ok) {
      const savedDraft = JSON.parse(JSON.stringify(store.draft));
      const hadPending = hasPendingDraftChanges();
      store.lang = res.lang;
      store.dict = res.translations || {};
      store.state = res.state;
      if (hadPending && store.state.loaded) {
        store.draft = savedDraft;
      } else {
        syncDraftFromState(res.state);
      }
      applyStaticI18n();
      render();
      if (fpState.open) renderFilePicker();
    }
  }

  function winMinimize() {
    if (window.pywebview && window.pywebview.api) window.pywebview.api.win_minimize();
  }

  async function toggleMaximize() {
    if (!window.pywebview || !window.pywebview.api) return;
    const res = await window.pywebview.api.win_toggle_maximize();
    if (res) updateMaximizeUi(res.maximized);
  }

  function winClose() {
    if (!window.pywebview || !window.pywebview.api) return;
    guardUnsaved(() => {
      window.pywebview.api.win_close();
    });
  }

  async function openFile() {
    if (!window.pywebview || !window.pywebview.api || store.busy) return;
    guardUnsaved(async () => {
      await window.pywebview.api.open_file();
    });
  }

  async function unpackPaks() {
    if (!window.pywebview || !window.pywebview.api || store.busy) return;
    await window.pywebview.api.unpack_paks();
  }

  async function extractChart() {
    if (!window.pywebview || !window.pywebview.api || store.busy) return;
    await window.pywebview.api.extract_chart(store.selectedIndex);
  }

  async function extractAudio(which) {
    if (!window.pywebview || !window.pywebview.api || store.busy) return;
    await window.pywebview.api.extract_audio(which);
  }

  async function exportCover() {
    if (!window.pywebview || !window.pywebview.api || store.busy) return;
    await window.pywebview.api.export_cover();
  }

  async function applyInfo() {
    if (!window.pywebview || !window.pywebview.api || store.busy || !store.state.loaded) return;
    const res = await window.pywebview.api.apply_info(store.draft);
    if (res && res.ok && res.state) {
      applyIncomingState(res.state, true);
    }
  }

  function base64ToBlobUrl(b64, mime) {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return URL.createObjectURL(new Blob([bytes], { type: mime }));
  }

  async function playAudio(which) {
    if (!window.pywebview || !window.pywebview.api || !store.state.loaded) return;

    // If same track is currently paused in HTML5 player, resume smoothly
    if (audioCtrl.activeWhich === which && audioCtrl.paused && !audioCtrl.usingFallback) {
      try {
        await audioCtrl.el.play();
        audioCtrl.paused = false;
        store.state.playing = which;
        updateAudioUi();
        return;
      } catch (_) {}
    }

    // Stop any previous ffplay fallback if running
    if (audioCtrl.usingFallback) {
      await window.pywebview.api.stop_audio();
      audioCtrl.usingFallback = false;
    }

    const token = ++audioCtrl.loadingToken;
    let url = audioCtrl.cache[which];
    if (!url) {
      const res = await window.pywebview.api.get_audio_data(which);
      if (token !== audioCtrl.loadingToken || !res || !res.ok) return;
      url = base64ToBlobUrl(res.data, res.mime);
      audioCtrl.cache[which] = url;
    }

    try {
      audioCtrl.el.pause();
      audioCtrl.el.src = url;
      audioCtrl.el.currentTime = 0;
      audioCtrl.activeWhich = which;
      audioCtrl.paused = false;
      audioCtrl.usingFallback = false;
      store.state.playing = which;
      updateAudioUi();
      await audioCtrl.el.play();
      updateAudioUi();
    } catch (_) {
      if (token !== audioCtrl.loadingToken) return;
      // Seamless fallback to bundled ffplay.exe if WebView2 rejects an exotic codec
      resetLocalAudio();
      const fb = await window.pywebview.api.play_audio(which);
      if (fb && fb.ok) {
        audioCtrl.activeWhich = which;
        audioCtrl.usingFallback = true;
        store.state.playing = which;
        updateAudioUi();
      }
    }
  }

  async function togglePauseAudio() {
    if (!audioCtrl.activeWhich || audioCtrl.usingFallback) return;
    if (audioCtrl.paused) {
      try {
        await audioCtrl.el.play();
        audioCtrl.paused = false;
        store.state.playing = audioCtrl.activeWhich;
      } catch (_) {}
    } else {
      audioCtrl.el.pause();
      audioCtrl.paused = true;
    }
    updateAudioUi();
  }

  async function stopAudio() {
    if (audioCtrl.usingFallback && window.pywebview && window.pywebview.api) {
      await window.pywebview.api.stop_audio();
    }
    resetLocalAudio();
  }

  async function replaceSelectedChart() {
    if (!window.pywebview || !window.pywebview.api || store.busy) return;
    const idx = store.selectedIndex;
    const res = await window.pywebview.api.pick_replace_chart(idx, store.draft);
    if (res && res.needsConfirm) {
      openModal({
        title: tr('不是 XML'),
        message: tr('这个文件看起来不是谱面 XML，仍然替换吗？') + (res.filename ? `\n(${res.filename})` : ''),
        confirmText: tr('仍然替换'),
        danger: false,
        onConfirm: async () => {
          await window.pywebview.api.confirm_replace_chart(res.index, res.path, store.draft);
        },
      });
    }
  }

  function promptDeleteChart() {
    if (!store.state.loaded || store.selectedIndex === null || store.busy) return;
    const row = store.state.rows[store.selectedIndex];
    if (!row || !row.pathId) return;
    const label = row.name || tr('这首谱面');
    openModal({
      title: tr('删除谱面'),
      message: tr('删除 {name}？这个难度的选歌列表里不会再出现这首歌。', { name: label }),
      confirmText: tr('确认删除'),
      danger: true,
      onConfirm: async () => {
        const res = await window.pywebview.api.delete_chart(store.selectedIndex);
        if (res && res.ok && res.state) {
          res.state.selectIndex = res.selectIndex;
          applyIncomingState(res.state, true);
        }
      },
    });
  }

  async function replaceAudio(which) {
    if (!window.pywebview || !window.pywebview.api || store.busy) return;
    await window.pywebview.api.replace_audio(which);
  }

  async function replaceCover() {
    if (!window.pywebview || !window.pywebview.api || store.busy) return;
    await window.pywebview.api.replace_cover();
  }

  async function savePack() {
    if (!window.pywebview || !window.pywebview.api || store.busy || !store.state.loaded) return;
    await window.pywebview.api.save(store.draft);
  }

  // --- Live Input Bindings ---

  function bindInputs() {
    document.getElementById('inputSongId').addEventListener('input', e => {
      store.draft.songId = e.target.value;
      updatePendingAndDirtyIndicators();
    });
    document.getElementById('inputSongName').addEventListener('input', e => {
      store.draft.songName = e.target.value;
      updatePendingAndDirtyIndicators();
    });
    document.getElementById('inputSinger').addEventListener('input', e => {
      store.draft.singer = e.target.value;
      updatePendingAndDirtyIndicators();
    });

    const bindLevelInput = (id, key) => {
      document.getElementById(id).addEventListener('input', e => {
        if (store.selectedIndex === null || !store.draft.levels[store.selectedIndex]) return;
        store.draft.levels[store.selectedIndex][key] = e.target.value;
        updatePendingAndDirtyIndicators();
      });
    };
    bindLevelInput('inputLevelName', 'name');
    bindLevelInput('inputLevelStar', 'level');
    bindLevelInput('inputLevelBpm', 'bpm');

    ['inputSongId', 'inputSongName', 'inputSinger', 'inputLevelName', 'inputLevelStar', 'inputLevelBpm']
      .forEach(id => {
        document.getElementById(id).addEventListener('keydown', e => {
          if (e.key === 'Enter') {
            e.preventDefault();
            applyInfo();
          }
        });
      });

    document.getElementById('fpPathInput').addEventListener('keydown', e => {
      if (e.key === 'Enter') {
        e.preventDefault();
        fpGoTypedPath();
      }
    });
    document.getElementById('fpFilterInput').addEventListener('input', e => {
      fpState.searchText = e.target.value;
      renderFilePicker();
    });
    document.getElementById('fpFilenameInput').addEventListener('keydown', e => {
      if (e.key === 'Enter') {
        e.preventDefault();
        confirmFilePicker();
      }
    });
  }

  // --- Smooth Dropzone Overlay (Python DOM 'drop' handles pywebviewFullPath) ---

  let dragDepth = 0;

  function hasFilePayload(e) {
    if (!e.dataTransfer || !e.dataTransfer.types) return false;
    return Array.from(e.dataTransfer.types).includes('Files');
  }

  document.addEventListener('dragenter', e => {
    if (!hasFilePayload(e)) return;
    e.preventDefault();
    dragDepth++;
    document.getElementById('dropOverlay').classList.add('active');
  });

  document.addEventListener('dragover', e => {
    if (!hasFilePayload(e)) return;
    e.preventDefault();
    if (e.dataTransfer) e.dataTransfer.dropEffect = 'copy';
  });

  document.addEventListener('dragleave', e => {
    if (dragDepth <= 0) return;
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0) {
      document.getElementById('dropOverlay').classList.remove('active');
    }
  });

  document.addEventListener('drop', e => {
    e.preventDefault();
    dragDepth = 0;
    document.getElementById('dropOverlay').classList.remove('active');
  });

  // --- Frameless Edge/Corner Window Resizing ---

  function initWindowResizing() {
    let activeResize = null;
    let pendingRect = null;
    let inFlight = false;

    async function flushRect() {
      if (inFlight || !pendingRect || !window.pywebview || !window.pywebview.api) return;
      inFlight = true;
      const r = pendingRect;
      pendingRect = null;
      try {
        await window.pywebview.api.set_window_rect(r.x, r.y, r.w, r.h);
      } finally {
        inFlight = false;
        if (pendingRect) flushRect();
      }
    }

    document.querySelectorAll('.resize-handle').forEach(handle => {
      handle.addEventListener('mousedown', async e => {
        if (e.button !== 0 || store.maximized) return;
        e.preventDefault();
        if (!window.pywebview || !window.pywebview.api) return;
        const rect = await window.pywebview.api.get_window_rect();
        if (!rect || rect.maximized) return;
        activeResize = {
          edge: handle.dataset.edge,
          startX: e.screenX,
          startY: e.screenY,
          rect,
        };
      });
    });

    window.addEventListener('mousemove', e => {
      if (!activeResize) return;
      const dx = e.screenX - activeResize.startX;
      const dy = e.screenY - activeResize.startY;
      const edge = activeResize.edge;
      const minW = 1020, minH = 660;
      let { x, y, width: w, height: h } = activeResize.rect;

      if (edge.includes('e')) w = Math.max(minW, w + dx);
      if (edge.includes('s')) h = Math.max(minH, h + dy);
      if (edge.includes('w')) {
        const nextW = Math.max(minW, w - dx);
        x += (w - nextW);
        w = nextW;
      }
      if (edge.includes('n')) {
        const nextH = Math.max(minH, h - dy);
        y += (h - nextH);
        h = nextH;
      }
      pendingRect = { x: Math.round(x), y: Math.round(y), w: Math.round(w), h: Math.round(h) };
      flushRect();
    });

    window.addEventListener('mouseup', () => {
      activeResize = null;
    });
  }

  // --- Global Keyboard Shortcuts ---

  document.addEventListener('keydown', e => {
    const coverModalOpen = !document.getElementById('coverModalBackdrop').classList.contains('hidden');
    const confirmModalOpen = !document.getElementById('modalBackdrop').classList.contains('hidden');
    const fpOpen = fpState.open;

    if (e.key === 'Escape') {
      if (confirmModalOpen) {
        closeModal();
        return;
      }
      if (coverModalOpen) {
        closeCoverLightbox();
        return;
      }
      if (fpOpen) {
        cancelFilePicker();
        return;
      }
    }

    if (coverModalOpen || confirmModalOpen) return;

    if (fpOpen) {
      const tag = document.activeElement?.tagName || '';
      const inFpInput = ['INPUT', 'TEXTAREA', 'SELECT'].includes(tag);
      if (!inFpInput && e.key === 'Backspace' && fpState.parentPath) {
        e.preventDefault();
        fpGoUp();
      } else if (!inFpInput && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
        const vis = fpVisibleEntries();
        if (!vis.length) return;
        e.preventDefault();
        const selLow = (fpState.selectedPath || '').toLowerCase();
        let idx = vis.findIndex(x => (x.path || '').toLowerCase() === selLow);
        if (idx < 0) idx = e.key === 'ArrowDown' ? 0 : vis.length - 1;
        else idx = Math.max(0, Math.min(vis.length - 1, idx + (e.key === 'ArrowDown' ? 1 : -1)));
        const next = vis[idx];
        if (next) {
          fpSelectEntry(next.path, next.isDir, next.name);
          const rowEl = document.getElementById('fpList').children[idx];
          if (rowEl) rowEl.scrollIntoView({ block: 'nearest' });
        }
      } else if (!inFpInput && e.key === 'Enter' && fpState.selectedPath) {
        const activeId = document.activeElement?.id || '';
        if (activeId !== 'fpConfirmBtn' && activeId !== 'fpNativeBtn') {
          e.preventDefault();
          if (fpState.selectedIsDir) fpLoadPath(fpState.selectedPath);
          else confirmFilePicker();
        }
      }
      return;
    }

    const tag = document.activeElement?.tagName || '';
    const inEditable = ['INPUT', 'TEXTAREA', 'SELECT'].includes(tag);

    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'o') {
      e.preventDefault();
      openFile();
    } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
      e.preventDefault();
      savePack();
    } else if (
      e.code === 'Space' &&
      !inEditable &&
      tag !== 'BUTTON' &&
      !document.activeElement?.closest('#emptyState') &&
      !document.activeElement?.closest('#coverWrap')
    ) {
      if (store.state.loaded) {
        e.preventDefault();
        if (audioCtrl.activeWhich && !audioCtrl.usingFallback) togglePauseAudio();
        else if (store.state.playing) stopAudio();
        else playAudio('main');
      }
    } else if (!inEditable && store.state.loaded && store.state.rows.length) {
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        const cur = store.selectedIndex === null ? -1 : store.selectedIndex;
        const next = Math.min(store.state.rows.length - 1, cur + 1);
        selectRow(next, true);
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        const cur = store.selectedIndex === null ? store.state.rows.length : store.selectedIndex;
        const prev = Math.max(0, cur - 1);
        selectRow(prev, true);
      } else if (e.key === 'Delete') {
        const row = store.selectedIndex !== null ? store.state.rows[store.selectedIndex] : null;
        if (row && row.pathId && !store.busy) {
          e.preventDefault();
          promptDeleteChart();
        }
      }
    }
  });

  // --- Hydration on pywebviewready ---

  async function initApp() {
    bindInputs();
    bindAudioEvents();
    initWindowResizing();
    if (!window.pywebview || !window.pywebview.api) return;
    const init = await window.pywebview.api.get_initial_state();
    if (!init) return;
    store.lang = init.lang || 'zh';
    store.dict = init.translations || {};
    applyTheme(init.theme || 'light');
    updateMaximizeUi(!!init.maximized);
    applyStaticI18n();
    applyIncomingState(init.state, false);
  }

  applyTheme(store.theme);
  applyStaticI18n();

  if (window.pywebview && window.pywebview.api) {
    initApp();
  } else {
    window.addEventListener('pywebviewready', initApp);
  }
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Self-Test (100% preserved) & Application Entrypoint
# ---------------------------------------------------------------------------


def selftest():
    bundle_path = ROOT / "Heart_Attack" / "upack" / "Heart_Attack.assetbundle"
    song = Song(bundle_path)
    original = {
        row["name"]: text_of(object_map(song.main.doc)[row["path_id"]])
        for row in song.rows() if row["path_id"]
    }
    rebuilt = load_unityweb(song.main.bundle_bytes())
    again = {
        row["name"]: text_of(object_map(rebuilt["doc"])[row["path_id"]])
        for row in song.rows() if row["path_id"]
    }
    if again != original:
        raise SystemExit("noop rebuild changed a chart")
    song.main.dirty = False
    name = song.rows()[0]["name"]
    path_id = song.rows()[0]["path_id"]
    changed = original[name] + b"\n<!-- edited -->\n"
    song.replace(path_id, changed)
    if song.preview.dirty:
        raise SystemExit("replacing a chart marked the preview pak dirty")
    packed = load_unityweb(song.main.bundle_bytes())
    got = text_of(object_map(packed["doc"])[path_id])
    if got != changed:
        raise SystemExit("replaced chart did not round-trip")
    song.apply_info(b"NEWID", "新歌名".encode("utf-8"), b"Tester", [3, 8, -1], [140, 150, None])
    info = parse_preview(song.preview.mono()["data"], song.preview.doc["big_id"])
    if info["song_id"] != b"NEWID" or info["song_name"] != "新歌名".encode("utf-8") or info["singer"] != b"Tester":
        raise SystemExit(f"song info mismatch {info['song_id']!r} {info['song_name']!r} {info['singer']!r}")
    if info["stars"][:2] != [3, 8]:
        raise SystemExit(f"stars mismatch {info['stars']}")
    go = next(obj for obj in song.main.doc["objects"] if obj["class_id"] == 1)
    if gameobject_name_span(go["data"])[0] != b"NEWID" or "newid" not in song.main.names.values():
        raise SystemExit(f"main song asset was not renamed {song.main.names}")
    preview_go = next(obj for obj in song.preview.doc["objects"] if obj["class_id"] == 1)
    if gameobject_name_span(preview_go["data"])[0] != b"preview_NEWID":
        raise SystemExit("preview object was not renamed")
    if "preview_newid" not in song.preview.names.values():
        raise SystemExit(f"preview key was not renamed {song.preview.names}")
    donor_cab = song.main.bundle["cab_name"]
    saved = load_unityweb(song.main.bundle_bytes())
    if saved["cab_name"] == donor_cab or not saved["cab_name"].startswith("CAB-"):
        raise SystemExit(f"bundle id was not regenerated {saved['cab_name']}")
    chart = text_of(object_map(song.main.doc)[path_id])
    if b'bpm="140"' not in chart or b"<!-- edited -->" not in chart:
        raise SystemExit("bpm edit lost the chart or the bpm")
    if song.can_replace_preview:
        raise SystemExit("assetbundle should not allow preview audio")
    try:
        song.replace_preview_audio(b"OggS")
    except ValueError:
        pass
    else:
        raise SystemExit("preview audio was replaced without a preview pak")
    main_audio = eb.source_bytes(object_map(song.main.doc)[song.music_id]["data"], 83)
    song.replace_main_audio(main_audio[:-8] + b"EDITTEST")
    if eb.source_bytes(object_map(song.main.doc)[song.music_id]["data"], 83)[-8:] != b"EDITTEST":
        raise SystemExit("main audio did not round-trip")
    first_id, second_id = song.chart_ids[0], song.chart_ids[1]
    script_before = text_of(object_map(song.main.doc)[first_id])
    song.rename_charts({first_id: "9_99", second_id: song.main.names[first_id]})
    if song.main.names[first_id] != "9_99" or song.main.names[second_id] != "0_10":
        raise SystemExit(f"chart rename failed {song.main.names}")
    renamed = object_map(song.main.doc)[first_id]
    asset_name, _pos = eb.read_string(renamed["data"], 0)
    if asset_name != b"9_99" or text_of(renamed) != script_before:
        raise SystemExit("renamed chart lost its name or its notes")
    song.rename_charts({first_id: "0_10", second_id: "9_99"})
    if song.main.names[first_id] != "0_10" or song.main.names[second_id] != "9_99":
        raise SystemExit(f"chart swap failed {song.main.names}")
    pak = song.main.pak_bytes("NEWID.assetbundle")
    unity = up.extract_entries(up.decrypt_pak(pak), up.ZIP_PW)[0][1]
    props_at = next(
        pos for pos in range(len(unity) - 13)
        if unity[pos] == 0x5D and int.from_bytes(unity[pos + 1:pos + 5], "little") == 0x80000
    )
    if int.from_bytes(unity[props_at + 5:props_at + 13], "little") in (0, (1 << 64) - 1):
        raise SystemExit("lzma uncompressed size is missing")
    zip_bytes = up.decrypt_pak(pak)
    entries = up.extract_entries(zip_bytes, up.ZIP_PW)
    back = load_unityweb(entries[0][1])
    if text_of(object_map(back["doc"])[path_id]) != chart:
        raise SystemExit("pak round-trip mismatch")
    preview_pak = song.preview.pak_bytes()
    preview_zip = up.decrypt_pak(preview_pak)
    preview_entries = up.extract_entries(preview_zip, up.ZIP_PW)
    preview_back = load_unityweb(preview_entries[0][1])
    back_info = parse_preview(
        next(obj["data"] for obj in preview_back["doc"]["objects"] if obj["class_id"] == 114),
        preview_back["doc"]["big_id"],
    )
    if back_info["singer"] != b"Tester":
        raise SystemExit("preview pak lost the singer")
    normal_pak = Song(ROOT / "Heart_Attack" / "Heart_Attack.pak")
    if not normal_pak.can_replace_preview:
        raise SystemExit("opening the song pak should allow preview audio")
    if normal_pak.song_file_stem() != "Heart_Attack":
        raise SystemExit(f"song stem {normal_pak.song_file_stem()}")
    preview_audio = eb.source_bytes(object_map(normal_pak.preview.doc)[normal_pak.preview_music_id]["data"], 83)
    normal_pak.replace_preview_audio(preview_audio[:-8] + b"PREVIEW!")
    if not normal_pak.preview.dirty:
        raise SystemExit("preview audio did not mark the preview pak")
    if eb.source_bytes(object_map(normal_pak.preview.doc)[normal_pak.preview_music_id]["data"], 83)[-8:] != b"PREVIEW!":
        raise SystemExit("preview audio did not round-trip")
    if song.chart_ids[2] != 0:
        raise SystemExit("expected an empty third chart")
    added = b'<?xml version="1.0" encoding="UTF-8" standalone="no" ?><root><songinfo bpm="180" /></root>'
    song.add_chart(2, "2_20", added)
    if song.main.names.get(song.chart_ids[2]) != "2_20":
        raise SystemExit(f"added chart missing {song.main.names}")
    if text_of(object_map(song.main.doc)[song.chart_ids[2]]) != added:
        raise SystemExit("added chart bytes mismatch")
    again = load_unityweb(song.main.bundle_bytes())
    charts, _music = read_playing(
        next(obj for obj in again["doc"]["objects"] if obj["class_id"] == 114),
        again["doc"]["big_id"],
    )
    names = dict(container_map(again["doc"]))
    if charts[2] == 0 or names.get("2_20") != charts[2]:
        raise SystemExit(f"added chart did not reload {charts} {names}")
    original_cover_len = len(normal_pak.cover_object()["data"])
    cover_w, _pixels = texture_rgba(normal_pak.cover_object()["data"])
    if (cover_w["width"], cover_w["height"], cover_w["format"]) != (540, 116, 5):
        raise SystemExit(f"unexpected cover {cover_w}")
    _info, pixels = texture_rgba(normal_pak.cover_object()["data"])
    edited = bytearray(pixels)
    edited[0:4] = bytes((0x10, 0x20, 0x30, 0xFF))
    normal_pak.replace_cover(encode_png(cover_w["width"], cover_w["height"], bytes(edited)))
    if not normal_pak.preview.dirty:
        raise SystemExit("cover replace did not mark the preview pak")
    try:
        normal_pak.replace_cover(encode_png(2, 2, b"\x00" * 16))
    except ValueError:
        pass
    else:
        raise SystemExit("wrong size cover was accepted")
    cover_back = load_unityweb(normal_pak.preview.bundle_bytes())
    cover_obj = next(obj["data"] for obj in cover_back["doc"]["objects"] if obj["class_id"] == 28)
    _info, round_pixels = texture_rgba(cover_obj)
    if round_pixels[:4] != bytes((0x10, 0x20, 0x30, 0xFF)):
        raise SystemExit("cover pixel did not round-trip")
    if len(cover_obj) != original_cover_len:
        raise SystemExit("cover replace changed the texture size")
    deleter = Song(ROOT / "Heart_Attack" / "Heart_Attack.pak")
    gone_id = deleter.chart_ids[0]
    kept_id = deleter.chart_ids[1]
    gone_name = deleter.main.names[gone_id]
    kept_script = text_of(object_map(deleter.main.doc)[kept_id])
    kept_audio = deleter.audio_bytes("main")
    deleter.delete_chart(0)
    if deleter.chart_ids[0] != 0 or deleter.chart_ids[1] != kept_id:
        raise SystemExit(f"delete did not clear only the first chart {deleter.chart_ids}")
    if gone_name in deleter.main.names.values():
        raise SystemExit("deleted chart is still in the bundle")
    if text_of(object_map(deleter.main.doc)[kept_id]) != kept_script:
        raise SystemExit("deleting one chart changed another")
    if deleter.audio_bytes("main") != kept_audio:
        raise SystemExit("deleting a chart changed the audio")
    if not deleter.stars or int(deleter.stars[0]) != -1:
        raise SystemExit(f"deleted difficulty was not hidden {deleter.stars}")
    try:
        deleter.delete_chart(0)
    except ValueError:
        pass
    else:
        raise SystemExit("empty difficulty was deleted again")
    deleted_pak = deleter.main.pak_bytes("Heart_Attack.assetbundle")
    deleted_unity = up.extract_entries(up.decrypt_pak(deleted_pak), up.ZIP_PW)[0][1]
    deleted_back = load_unityweb(deleted_unity)
    deleted_charts, deleted_music = read_playing(
        next(obj for obj in deleted_back["doc"]["objects"] if obj["class_id"] == 114),
        deleted_back["doc"]["big_id"],
    )
    deleted_names = dict(container_map(deleted_back["doc"]))
    if deleted_charts[0] != 0 or deleted_charts[1] != kept_id or deleted_music == 0:
        raise SystemExit(f"deleted pak did not reload {deleted_charts} {deleted_music}")
    if gone_name in deleted_names or deleted_names.get(deleter.main.names[kept_id]) != kept_id:
        raise SystemExit(f"deleted pak container is wrong {deleted_names}")
    if text_of(object_map(deleted_back["doc"])[kept_id]) != kept_script:
        raise SystemExit("deleted pak lost the remaining chart")
    print(f"ok charts={list(original)} pak={len(pak)} preview_pak={len(preview_pak)}")


def run_gui(initial_paths: list[str] | None = None) -> None:
    try:
        import webview
        from webview.dom import DOMEventHandler
    except ImportError as exc:
        raise SystemExit("缺少 pywebview 依赖，请先运行：pip install pywebview\n" + str(exc))

    config = load_ui_config()
    i18n.set_chinese(config["lang"] == "zh")
    is_dark = config["theme"] == "dark"
    bg_color = "#0E0F11" if is_dark else "#F2F2EE"
    initial_lang_attr = "zh-CN" if config["lang"] == "zh" else "en"
    initial_dict_json = json.dumps(i18n.get_translations(config["lang"]), ensure_ascii=False)
    html = (
        HTML_TEMPLATE
        .replace("__INITIAL_THEME__", config["theme"])
        .replace("__INITIAL_LANG__", initial_lang_attr)
        .replace("__INITIAL_LANG_CODE__", config["lang"])
        .replace("__INITIAL_DICT__", initial_dict_json)
    )

    api = Api(config)
    window = webview.create_window(
        title=t("TopStar2 Studio"),
        html=html,
        js_api=api,
        width=1040,
        height=675,
        min_size=(1020, 660),
        resizable=True,
        frameless=True,
        easy_drag=False,
        shadow=True,
        background_color=bg_color,
        text_select=False,
    )
    api._attach_window(window)

    def _on_shown():
        _apply_windows_dwm_style(window, dark=(api._config["theme"] == "dark"))

    def _on_maximized():
        api._is_maximized = True
        api._emit("window_state", {"maximized": True})

    def _on_restored():
        api._is_maximized = False
        api._emit("window_state", {"maximized": False})

    def _on_closing():
        api.stop_audio(emit=False)

    window.events.shown += _on_shown
    window.events.maximized += _on_maximized
    window.events.restored += _on_restored
    window.events.closing += _on_closing

    def _on_loaded(win):
        # Bind pywebview backend DOM drop listener to capture real Windows paths (pywebviewFullPath)
        win.dom.document.events.drop += DOMEventHandler(api._on_dom_drop, prevent_default=True)
        if initial_paths:
            api._open_dropped(initial_paths)

    gui_backend = "edgechromium" if sys.platform == "win32" else None
    webview.start(_on_loaded, window, gui=gui_backend, debug=False)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        selftest()
        return
    initial_paths = sys.argv[1:] if len(sys.argv) > 1 else None
    run_gui(initial_paths=initial_paths)


if __name__ == "__main__":
    main()
