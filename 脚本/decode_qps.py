#!/usr/bin/env python3
"""
decode_qps.py - Decode TopStar .qps chart files.

Reverse-engineered from DP_TOOL (NW.js app, one.bin V8 bytecode) by driving
the live app and observing its aes-js usage:

  * The .qps file is a text file of fields joined by "|||".
    Fields 0..26 form the header; the last field is the payload.
  * The payload is the note list (CSV text) encrypted with
    AES-128-CTR and hex-encoded.
  * The 16-byte AES key is built from header fields:
        key[0..11] = header fields at indexes
                     [1,5,9,13,17,15,11,7,3,18,19,20]
        key[12..15] = constant salt bytes 7B F6 01 A8
  * The CTR counter starts at 1 (aes-js Counter default), i.e. the initial
    counter block is 00 00 ... 00 01 (16 bytes, big-endian).
  * The decrypted text is CSV, one note per line, 11 columns:
        type, idx, dir, track, time/5, duration+250, tx, ty, sample, scale, degree

Usage:
    python3 decode_qps.py <chart.qps> [output.json]
"""

import csv
import io
import json
import sys

# ---------------------------------------------------------------------------
# Pure-Python AES-128 (fallback when pycryptodome is unavailable)
# ---------------------------------------------------------------------------

_SBOX = [
    0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5, 0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
    0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0, 0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
    0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc, 0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
    0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a, 0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
    0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0, 0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
    0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b, 0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
    0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85, 0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
    0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5, 0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
    0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17, 0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
    0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88, 0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
    0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c, 0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
    0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9, 0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
    0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6, 0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
    0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e, 0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
    0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94, 0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
    0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68, 0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16,
]

_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36]


def _xtime(a):
    a <<= 1
    if a & 0x100:
        a ^= 0x11B
    return a & 0xFF


def _gmul(a, b):
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


def _key_expansion(key):
    nk = 4
    nr = 10
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        temp = list(w[i - 1])
        if i % nk == 0:
            temp = temp[1:] + temp[:1]
            temp = [_SBOX[b] for b in temp]
            temp[0] ^= _RCON[i // nk - 1]
        w.append([w[i - nk][j] ^ temp[j] for j in range(4)])
    return w


def _add_round_key(state, w, r):
    for c in range(4):
        for r_ in range(4):
            state[r_][c] ^= w[r * 4 + c][r_]


def _sub_bytes(state):
    for r in range(4):
        for c in range(4):
            state[r][c] = _SBOX[state[r][c]]


def _shift_rows(state):
    for r in range(1, 4):
        state[r] = state[r][r:] + state[r][:r]


def _mix_columns(state):
    for c in range(4):
        a = [state[r][c] for r in range(4)]
        state[0][c] = _gmul(a[0], 2) ^ _gmul(a[1], 3) ^ a[2] ^ a[3]
        state[1][c] = a[0] ^ _gmul(a[1], 2) ^ _gmul(a[2], 3) ^ a[3]
        state[2][c] = a[0] ^ a[1] ^ _gmul(a[2], 2) ^ _gmul(a[3], 3)
        state[3][c] = _gmul(a[0], 3) ^ a[1] ^ a[2] ^ _gmul(a[3], 2)


def aes_encrypt_block(key, block):
    """Encrypt one 16-byte block with AES-128. Returns 16 bytes."""
    w = _key_expansion(key)
    state = [[block[4 * c + r] for c in range(4)] for r in range(4)]
    _add_round_key(state, w, 0)
    for rnd in range(1, 10):
        _sub_bytes(state)
        _shift_rows(state)
        _mix_columns(state)
        _add_round_key(state, w, rnd)
    _sub_bytes(state)
    _shift_rows(state)
    _add_round_key(state, w, 10)
    return bytes(state[r][c] for c in range(4) for r in range(4))


def aes_ctr_decrypt(key, data, counter_start=1):
    """AES-128-CTR with a 16-byte big-endian counter block."""
    counter = bytearray(16)
    counter[15] = counter_start & 0xFF
    counter[14] = (counter_start >> 8) & 0xFF
    out = bytearray()
    for off in range(0, len(data), 16):
        ks = aes_encrypt_block(key, bytes(counter))
        chunk = data[off:off + 16]
        out += bytes(b ^ k for b, k in zip(chunk, ks))
        # increment 128-bit big-endian counter
        for i in range(15, -1, -1):
            counter[i] = (counter[i] + 1) & 0xFF
            if counter[i] != 0:
                break
    return bytes(out)


def _crypto_decrypt(key, data):
    try:
        from Crypto.Cipher import AES  # pycryptodome
        return AES.new(key, AES.MODE_CTR, nonce=b"", initial_value=1).decrypt(data)
    except ImportError:
        try:
            from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
            iv = (1).to_bytes(16, "big")
            return Cipher(algorithms.AES(key), modes.CTR(iv)).decryptor().update(data)
        except ImportError:
            return aes_ctr_decrypt(key, data)


# ---------------------------------------------------------------------------
# QPS decoding
# ---------------------------------------------------------------------------

KEY_INDEXES = [1, 5, 9, 13, 17, 15, 11, 7, 3, 18, 19, 20]
KEY_SALT = bytes([0x7B, 0xF6, 0x01, 0xA8])

TYPE_NAMES = {"0": "rg", "1": "arrow", "2": "blue"}


def derive_key(header):
    key = bytes(int(header[i]) & 0xFF for i in KEY_INDEXES) + KEY_SALT
    return key


def parse_notes(csv_text):
    notes = []
    reader = csv.reader(io.StringIO(csv_text))
    for row in reader:
        if not row or not row[0].strip():
            continue
        if len(row) < 11:
            row = (row + [""] * 11)[:11]

        def num(x, default=0.0):
            try:
                return float(x)
            except (TypeError, ValueError):
                return default

        t = row[0].strip()
        notes.append({
            "type": TYPE_NAMES.get(t, "type_" + t),
            "type_id": int(num(t)),
            "idx": int(num(row[1])),
            "dir": int(num(row[2])),
            "track": int(num(row[3])),
            "start_ms": round(num(row[4]) * 5, 3),
            "duration_ms": round(num(row[5]) - 250, 3),
            "tx": num(row[6]),
            "ty": num(row[7]),
            "sampling_name": row[8].strip(),
            "scale": num(row[9], 1.0),
            "degree": num(row[10]),
        })
    return notes


def decode_qps(data):
    text = data.decode("utf-8", errors="replace") if isinstance(data, bytes) else data
    text = text.strip()
    parts = text.split("|||")
    if len(parts) != 28:
        raise ValueError(
            "Unexpected field count %d (expected 28: 27 header fields + payload)"
            % len(parts)
        )
    header_raw = parts[:27]
    payload_hex = parts[27]
    try:
        payload = bytes.fromhex(payload_hex)
    except ValueError as e:
        raise ValueError("Payload is not valid hex: %s" % e)

    key = derive_key(header_raw)
    plaintext = _crypto_decrypt(key, payload)
    try:
        csv_text = plaintext.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("Decrypted payload is not valid UTF-8 - wrong key?")

    header = {
        "music_length_ms": int(header_raw[0]),
        "bpm": int(header_raw[2]),
        "music_offset_ms": int(header_raw[4]),
        "mv_offset_ms": int(header_raw[6]),
        "audio_file": header_raw[8],
        "key_material": [int(header_raw[i]) & 0xFF for i in KEY_INDEXES],
        "checksums": [int(x) for x in header_raw[21:27]],
        "raw": header_raw,
    }
    notes = parse_notes(csv_text)
    return {
        "header": header,
        "key_hex": key.hex(),
        "note_count": len(notes),
        "notes": notes,
    }


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    path = sys.argv[1]
    with open(path, "rb") as f:
        data = f.read()
    result = decode_qps(data)
    out_path = sys.argv[2] if len(sys.argv) > 2 else path.rsplit(".", 1)[0] + ".json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    h = result["header"]
    print("File: %s" % path)
    print("Music length: %d ms" % h["music_length_ms"])
    print("BPM: %d" % h["bpm"])
    print("Music offset: %d ms | MV offset: %d ms" % (h["music_offset_ms"], h["mv_offset_ms"]))
    print("Audio file: %s" % h["audio_file"])
    print("AES-128-CTR key: %s" % result["key_hex"])
    print("Notes: %d" % result["note_count"])
    counts = {}
    for n in result["notes"]:
        counts[n["type"]] = counts.get(n["type"], 0) + 1
    print("Note types: %s" % ", ".join("%s=%d" % kv for kv in sorted(counts.items())))
    print("Wrote structured JSON to %s" % out_path)
    print("\nFirst 5 notes:")
    for n in result["notes"][:5]:
        print("  " + json.dumps(n, ensure_ascii=False))


if __name__ == "__main__":
    main()
