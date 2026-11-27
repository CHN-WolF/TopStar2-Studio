"""Extract charts and audio from a Unity 4.6 UnityWeb asset bundle."""

import lzma
import struct
import sys
from pathlib import Path

def read_cstring(buf, pos):
    end = buf.index(0, pos)
    return buf[pos:end].decode("latin1"), end + 1


def align4(pos):
    return (pos + 3) & ~3


def read_i32(buf, pos, endian="<"):
    return struct.unpack_from(endian + "i", buf, pos)[0], pos + 4


def read_u32(buf, pos, endian="<"):
    return struct.unpack_from(endian + "I", buf, pos)[0], pos + 4


def read_u16(buf, pos, endian="<"):
    return struct.unpack_from(endian + "H", buf, pos)[0], pos + 2


def read_i64(buf, pos, endian="<"):
    return struct.unpack_from(endian + "q", buf, pos)[0], pos + 8


def skip_type_tree(buf, pos):
    """Consume one Unity serialized-version-9 type tree. Returns new position."""
    stack = [1]
    while stack:
        count = stack.pop()
        if count > 1:
            stack.append(count - 1)
        _, pos = read_cstring(buf, pos)
        _, pos = read_cstring(buf, pos)
        _, pos = read_i32(buf, pos)
        _, pos = read_i32(buf, pos)  # index
        _, pos = read_i32(buf, pos)  # type flags
        _, pos = read_i32(buf, pos)  # version
        _, pos = read_i32(buf, pos)  # meta flag
        children, pos = read_i32(buf, pos)
        if children:
            stack.append(children)
    return pos


def decompress_unityweb(blob):
    pos = 0
    signature, pos = read_cstring(blob, pos)
    if signature != "UnityWeb":
        raise ValueError(f"not a UnityWeb bundle: {signature}")
    version, pos = read_u32(blob, pos, ">")
    _, pos = read_cstring(blob, pos)
    _, pos = read_cstring(blob, pos)
    if version >= 4:
        pos += 20
    _, pos = read_u32(blob, pos, ">")  # minimum streamed bytes
    header_size, pos = read_u32(blob, pos, ">")
    _, pos = read_u32(blob, pos, ">")
    level_count, pos = read_i32(blob, pos, ">")
    pos += 8 * (level_count - 1)
    compressed_size, pos = read_u32(blob, pos, ">")
    raw = lzma.decompress(blob[header_size:header_size + compressed_size])
    count, j = read_i32(raw, 0, ">")
    if count != 1:
        raise ValueError(f"expected one file inside the bundle, got {count}")
    _, j = read_cstring(raw, j)
    offset, j = read_u32(raw, j, ">")
    size, j = read_u32(raw, j, ">")
    return raw[offset:offset + size]


def parse_serialized(data):
    pos = 0
    _, pos = read_u32(data, pos, ">")
    _, pos = read_u32(data, pos, ">")
    version, pos = read_u32(data, pos, ">")
    data_offset, pos = read_u32(data, pos, ">")
    if version != 9:
        raise ValueError(f"serialized version {version}, expected 9")
    endian_flag = data[pos]
    pos += 4
    endian = ">" if endian_flag else "<"
    _, pos = read_cstring(data, pos)  # 4.6.4p3
    _, pos = read_i32(data, pos, endian)  # platform
    type_count, pos = read_i32(data, pos, endian)
    types = []
    for _ in range(type_count):
        class_id, pos = read_i32(data, pos, endian)
        pos = skip_type_tree(data, pos)
        types.append(class_id)
    big_id, pos = read_i32(data, pos, endian)
    object_count, pos = read_i32(data, pos, endian)
    objects = []
    for _ in range(object_count):
        if big_id:
            path_id, pos = read_i64(data, pos, endian)
        else:
            path_id, pos = read_i32(data, pos, endian)
        byte_start, pos = read_u32(data, pos, endian)
        byte_size, pos = read_u32(data, pos, endian)
        type_id, pos = read_i32(data, pos, endian)
        class_id, pos = read_u16(data, pos, endian)
        _, pos = read_u16(data, pos, endian)  # is destroyed
        objects.append((path_id, data_offset + byte_start, byte_size, type_id, class_id))
    return objects, big_id


def read_string(data, pos):
    length, pos = read_i32(data, pos)
    raw = data[pos:pos + length]
    pos = align4(pos + length)
    return raw, pos


def read_pptr(data, pos, big_id):
    _, pos = read_i32(data, pos)
    if big_id:
        path_id, pos = read_i64(data, pos)
    else:
        path_id, pos = read_i32(data, pos)
    return path_id, pos


def container_paths(chunk, big_id):
    """AssetBundle.m_Container keys are the original asset paths."""
    _, pos = read_string(chunk, 0)
    count, pos = read_i32(chunk, pos)
    for _ in range(count):
        _, pos = read_pptr(chunk, pos, big_id)
    count, pos = read_i32(chunk, pos)
    entries = []
    for _ in range(count):
        key, pos = read_string(chunk, pos)
        _, pos = read_i32(chunk, pos)
        _, pos = read_i32(chunk, pos)
        path_id, pos = read_pptr(chunk, pos, big_id)
        entries.append((key.decode("utf-8"), path_id))
    return entries


def source_bytes(chunk, class_id):
    """Bytes of the imported file, unchanged."""
    if class_id == 49:
        _, pos = read_string(chunk, 0)
        script, _ = read_string(chunk, pos)
        return script
    if class_id == 83:
        for sig in (b"OggS", b"RIFF", b"ID3", b"fLaC"):
            at = chunk.find(sig)
            if at < 4:
                continue
            size = struct.unpack_from("<i", chunk, at - 4)[0]
            if 0 < size <= len(chunk) - at:
                return chunk[at:at + size]
    return None


def relative_path(container_path):
    parts = container_path.replace("\\", "/").split("/")
    parts = [part for part in parts if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise ValueError(f"unsafe asset path: {container_path}")
    return Path(*parts)


def extract(bundle_path, out_dir):
    data = decompress_unityweb(Path(bundle_path).read_bytes())
    objects, big_id = parse_serialized(data)
    by_id = {path_id: (start, size, class_id) for path_id, start, size, _type_id, class_id in objects}
    bundle = next((item for item in objects if item[4] == 142), None)
    if bundle is None:
        raise ValueError("AssetBundle object not found")
    _path_id, start, size, _type_id, _class_id = bundle
    out_dir = Path(out_dir)
    written = []
    for container_path, path_id in container_paths(data[start:start + size], big_id):
        if path_id not in by_id:
            raise ValueError(f"{container_path} points at missing object {path_id}")
        obj_start, obj_size, class_id = by_id[path_id]
        payload = source_bytes(data[obj_start:obj_start + obj_size], class_id)
        if payload is None:
            continue
        target = out_dir / relative_path(container_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        written.append(target)
    if not written:
        raise ValueError("bundle container has no file assets")
    return written


def main():
    bundle = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else bundle.parent / "extracted"
    for path in extract(bundle, out):
        print(f"Wrote {path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
