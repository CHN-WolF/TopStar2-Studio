#!/usr/bin/env python3
"""
unpack_pak.py - Unpack TopStar .pak song archives.

Format:
  1. AES-256-ECB, PKCS7. Key is the first 32 bytes of DongleHelper.GetExtract().
  2. Traditional ZipCrypto ZIP (SharpZipLib). One deflate entry, an asset bundle.
  3. The ZipCrypto key is the 425-byte sequence the Unity 4.6 player actually
     passed to ZipConstants.ConvertToArray. Re-encoding the password string on
     a current .NET runtime does not reproduce those bytes.

Usage:
  python unpack_pak.py <song.pak> [outdir]
  python unpack_pak.py --batch <music_root> [--upack-name upack]

Requires: pip install pycryptodome
"""

from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path

from i18n import t

# DongleHelper.GetExtract() (portable Dongle.dll). AES key is the first 32 bytes.
EXTRACT = bytes([
    0x57, 0x9D, 0x61, 0xBC, 0x68, 0xDD, 0x6C, 0x25, 0x61, 0xEF, 0x70, 0x43, 0x47, 0x3B, 0x6F, 0x61,
    0x64, 0x02, 0x5A, 0xA8, 0x7A, 0xDF, 0x61, 0x63, 0x54, 0x40, 0x6F, 0x8B, 0x70, 0x9A, 0x53, 0x2D,
    0x74, 0xAE, 0x61, 0xF4, 0x72, 0x40,
])

# ZipCrypto password bytes captured from the running game (ConvertToArray output).
ZIP_PW = bytes.fromhex(
    "375f3ffd6922454b642e2d2a51444f642f25676c6f5528587543794360282a67766c7a6f73"
    "276b67252859715b6c44635b4747592a5e4b42562d3a3229763724457633703b344d2d4b25"
    "395f70714f5b74245a4455252f696e7a232b7367652637352771277b4a68742830584c3d4e"
    "236d4425305e5d424b5c0d0a3b6f50234856735b67446f347a6c486129256b5a71272b233f"
    "453ffd7476307d4527667e35693674715f7a7725702a532521655f3ffd2323252744724050"
    "395d3f254a6063477d483b373f38645d31586362393ffd752b6b575e644e797d7860485f62"
    "2e444d336535573161395f672f4d2c7b2b7b4f4d46787a39323350622e3029466d485e2b50"
    "0d0a397a735278305d3d5b5a3ffd3161494c2d42252c773f4c6d6e3926312239613659454d"
    "2c465d2144604048376f2924674837485c4f63295f6d3a723ffd7d716d2b5b342936536d3b"
    "536d5f35622e2a6d434a3ffd717b54654a4d676b305a536b6d2e7e51365a3945503f5e342b"
    "733ffd23443456692b3a485756795432420d0a3a70355a23477b475c45653440584562447e"
    "406c4e52333f3fc622572261686c61703f01"
)

_CRC = [0] * 256
for _i in range(256):
    _c = _i
    for _ in range(8):
        _c = (_c >> 1) ^ 0xEDB88320 if _c & 1 else _c >> 1
    _CRC[_i] = _c


def aes_key(extract: bytes = EXTRACT) -> bytes:
    return extract[:32]


def decrypt_pak(data: bytes) -> bytes:
    """AES-256-ECB PKCS7 decrypt (RijndaelManaged Mode=ECB, Padding=PKCS7)."""
    try:
        from Crypto.Cipher import AES
        from Crypto.Util.Padding import unpad
    except ImportError as e:
        raise SystemExit("Need pycryptodome: pip install pycryptodome\n" + str(e))

    if len(data) % 16 != 0:
        raise ValueError("pak size is not a multiple of 16")
    plain = unpad(AES.new(aes_key(), AES.MODE_ECB).decrypt(data), 16)
    if plain[:2] != b"PK":
        raise ValueError("AES output is not a ZIP")
    return plain


def pkzip_decrypt(data: bytes, password: bytes) -> bytes:
    k0, k1, k2 = 0x12345678, 0x23456789, 0x34567890
    for b in password:
        k0 = (k0 >> 8) ^ _CRC[(k0 ^ b) & 255]
        k1 = ((k1 + (k0 & 255)) * 134775813 + 1) & 0xFFFFFFFF
        k2 = (k2 >> 8) ^ _CRC[(k2 ^ (k1 >> 24)) & 255]
    out = bytearray(len(data))
    for i, b in enumerate(data):
        t = (k2 | 2) & 0xFFFF
        c = b ^ (((t * (t ^ 1)) >> 8) & 255)
        out[i] = c
        k0 = (k0 >> 8) ^ _CRC[(k0 ^ c) & 255]
        k1 = ((k1 + (k0 & 255)) * 134775813 + 1) & 0xFFFFFFFF
        k2 = (k2 >> 8) ^ _CRC[(k2 ^ (k1 >> 24)) & 255]
    return bytes(out)


def _zip64_sizes(extra: bytes, need_uncomp: bool, need_comp: bool) -> tuple[int | None, int | None]:
    i = 0
    while i + 4 <= len(extra):
        hid, size = struct.unpack_from("<HH", extra, i)
        i += 4
        chunk = extra[i:i + size]
        i += size
        if hid != 1:
            continue
        o = 0
        uncomp = comp = None
        if need_uncomp:
            uncomp = struct.unpack_from("<Q", chunk, o)[0]
            o += 8
        if need_comp:
            comp = struct.unpack_from("<Q", chunk, o)[0]
        return uncomp, comp
    return None, None


def extract_entries(zip_bytes: bytes, password: bytes) -> list[tuple[str, bytes]]:
    """Return (filename, bytes) for each file in a ZipCrypto ZIP."""
    entries: list[tuple[str, bytes]] = []
    off = 0
    while off + 30 <= len(zip_bytes) and zip_bytes[off:off + 4] == b"PK\x03\x04":
        flag, method, _time, _date, crc, csize, usize, nlen, elen = struct.unpack_from(
            "<HHHHIIIHH", zip_bytes, off + 6
        )
        name = zip_bytes[off + 30:off + 30 + nlen].decode("utf-8", "replace")
        extra = zip_bytes[off + 30 + nlen:off + 30 + nlen + elen]
        if csize == 0xFFFFFFFF or usize == 0xFFFFFFFF:
            z_uncomp, z_comp = _zip64_sizes(extra, usize == 0xFFFFFFFF, csize == 0xFFFFFFFF)
            if csize == 0xFFFFFFFF:
                if z_comp is None:
                    raise ValueError(f"missing zip64 compressed size for {name}")
                csize = z_comp
            if usize == 0xFFFFFFFF:
                if z_uncomp is None:
                    raise ValueError(f"missing zip64 uncompressed size for {name}")
                usize = z_uncomp
        start = off + 30 + nlen + elen
        payload = zip_bytes[start:start + csize]
        if len(payload) != csize:
            raise ValueError(f"truncated zip entry {name}")
        if flag & 1:
            if password is None:
                raise ValueError(f"{name} is encrypted and no password was given")
            dec = pkzip_decrypt(payload, password)
            if len(dec) < 12:
                raise ValueError(f"encrypted entry {name} is shorter than the crypto header")
            payload = dec[12:]
        if method == 0:
            data = payload
        elif method == 8:
            data = zlib.decompress(payload, -15)
        else:
            raise ValueError(f"unsupported compression method {method} in {name}")
        if usize and len(data) != usize:
            raise ValueError(f"{name}: inflated {len(data)} bytes, header says {usize}")
        got = zlib.crc32(data) & 0xFFFFFFFF
        if crc and got != crc:
            raise ValueError(f"{name}: CRC {got:08X} != {crc:08X} (wrong zip password)")
        base = Path(name).name
        if base:
            entries.append((base, data))
        off = start + csize
        if flag & 8:
            if zip_bytes[off:off + 4] == b"PK\x07\x08":
                off += 4
            off += 24 if csize > 0xFFFFFFFF or usize > 0xFFFFFFFF else 12
    if not entries:
        raise ValueError("ZIP contains no files")
    return entries


def unpack_pak(pak_path: Path, out_dir: Path, password: bytes = ZIP_PW) -> list[Path]:
    entries = extract_entries(decrypt_pak(pak_path.read_bytes()), password)
    bundles = [(name, data) for name, data in entries if name.lower().endswith(".assetbundle")]
    if not bundles:
        raise ValueError(t("{name} 里没有 .assetbundle", name=pak_path.name))
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, data in bundles:
        target = out_dir / name
        target.write_bytes(data)
        written.append(target)
    return written


def batch_unpack(root: Path, upack_name: str = "upack", password: bytes = ZIP_PW) -> None:
    for pak in sorted(root.rglob("*.pak")):
        if upack_name in pak.parts:
            continue
        out = pak.parent / upack_name
        print(f"Unpack {pak} -> {out}")
        for path in unpack_pak(pak, out, password=password):
            print(f"  {path.name} ({path.stat().st_size} bytes)")


def _password_from_args(args: argparse.Namespace) -> bytes:
    if args.password_file:
        return Path(args.password_file).read_bytes()
    if args.password is not None:
        return args.password.encode("latin-1")
    return ZIP_PW


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path", nargs="?", help="pak file, or music root with --batch")
    ap.add_argument("outdir", nargs="?", help="output directory for a single pak")
    ap.add_argument("--batch", action="store_true", help="unpack every pak under path into <song>/upack/")
    ap.add_argument("--upack-name", default="upack", help="folder name created inside each song directory")
    ap.add_argument("--password", default=None, help="override password as latin-1 text")
    ap.add_argument("--password-file", default=None, help="override password with the raw bytes in this file")
    args = ap.parse_args()

    if not args.path:
        ap.print_help()
        sys.exit(1)

    password = _password_from_args(args)
    path = Path(args.path)
    if args.batch:
        batch_unpack(path, upack_name=args.upack_name, password=password)
        return

    out = Path(args.outdir) if args.outdir else path.parent / "upack"
    for written in unpack_pak(path, out, password=password):
        print(f"Wrote {written} ({written.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
