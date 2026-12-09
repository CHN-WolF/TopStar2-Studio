[中文](ARCHITECTURE.md) | **English** · [← Back to README](README_EN.md)

# TopStar2 Studio — Architecture & Implementation

This document describes the technical architecture of **TopStar2 Studio** for developers and maintainers: offline dependency bootstrapping, `.pak` / Unity 4.6 AssetBundle binary codecs, the zero-lag in-app file/folder picker bridge, dual-engine audio playback, and `.qps ↔ .xml` chart cryptography and BlueLine geometry matching.

---

## 1. High-Level Architecture

```mermaid
flowchart TD
    BAT["TopStar2 Studio.bat / qps-xml .bat"] --> ENS["ensure_python.bat (Offline Python + 程序/*.whl Bootstrap)"]

    ENS -->|"Main Editor"| MAIN["脚本/chart_tool.py (PAK/AssetBundle Engine + Style C WebUI)"]
    ENS -->|"QPS -> XML"| Q2X["脚本/qps_to_xml.py"]
    ENS -->|"XML -> QPS"| X2Q["脚本/xml_to_qps.py"]

    MAIN <-->|"PyWebView js_api + evaluate_js Events"| UI["Embedded Style C WebUI (Single-File HTML/CSS/JS + Sync i18n)"]
    UI <-->|"file_picker_open / resolve_file_picker"| PICKER["In-App File/Folder Picker Modal (Open/Save/Filter/Overwrite)"]
    PICKER -.->|"Optional Fallback: System Dialog..."| NATDLG["PyWebView Native Dialog Fallback (_open_native_file_dialog)"]

    MAIN --> PAK["脚本/unpack_pak.py (AES-256-ECB + 425B ZipCrypto)"]
    PAK --> BUNDLE["脚本/extract_bundle.py (UnityWeb LZMA + Serialized v9)"]
    BUNDLE <-->|"Recompress"| LZMA["程序/lzma.exe"]

    MAIN -->|"Audio Preview"| AUDIO["Edge WebView2 Native Audio"]
    AUDIO -.->|"Codec Fallback"| FFPLAY["程序/ffplay.exe (Auto-Extracted from ffplay.zip)"]

    Q2X --> DEC["脚本/decode_qps.py (AES-128-CTR + Pure-Python Fallback)"]
    X2Q --> DEC
    Q2X --> BL["脚本/BlueLine/*.txt (39 BlueLine Curve Templates)"]
    X2Q --> BL
```

---

## 2. Offline Environment Bootstrap (`ensure_python.bat`)

- All three root `.bat` launchers delegate dependency verification to `ensure_python.bat`:
  1. Checks for Python (preferring `py -3`); if absent, installs `程序/python-3.15.2-amd64.exe` (falling back to `3.14.10`).
  2. Verifies `Crypto` (`pycryptodome`) and `webview` (`pywebview`) imports; if missing, installs the full dependency chain offline via `pip install --no-index --find-links="程序"` (`pythonnet`, `clr_loader`, `cffi`, `bottle`, `proxy_tools`, `pycparser`, `typing_extensions`) with **zero internet access**.
- `.gitattributes` declares `*.bat -text` and `*.cmd -text` so Git and GitHub ZIP downloads preserve exact GBK + CRLF bytes.

---

## 3. TopStar 2 `.pak` & AssetBundle Binary Pipeline

### 3.1 `.pak` Encryption Wrapper (`脚本/unpack_pak.py`)
1. **Outer AES Layer**: `AES-256-ECB` with `PKCS7` padding using the first 32 bytes of `DongleHelper.GetExtract()`.
2. **Inner ZipCrypto Layer**: Decrypted output is a standard SharpZipLib ZipCrypto archive containing one deflate-compressed `.assetbundle` entry encrypted with the exact 425-byte key sequence (`ZIP_PW`) captured from Unity 4.6's `ZipConstants.ConvertToArray`.

### 3.2 Unity 4.6 UnityWeb AssetBundle (`脚本/extract_bundle.py` + `脚本/chart_tool.py`)
- **Unpacking & Serialized Parsing**: Validates the `UnityWeb` signature, decompresses the LZMA stream, and parses Serialized Version 9 (`4.6.4p3`) headers, TypeTrees, and object tables (`parse_objects()`).
- **Main + Preview Pack Pairing**:
  - Opening `<Song>.pak` automatically discovers and pairs sibling `preview_<Song>.pak` (and vice versa), loading metadata (Song ID, Title, Artist), difficulty charts (`TextAsset`), full/preview audio (`AudioClip`), and cover texture (`Texture2D`).
  - Saving tracks dirty flags and only rewrites `preview_<Song>.pak` when preview metadata, cover art, or preview audio actually changed.
- **Cover Texture Guards**: Decodes uncompressed `Texture2D` assets to PNG for preview and enforces non-interlaced 24/32-bit PNG with exact original width/height on replacement; compressed cover textures (`Astronomia`, `B_Day`) are safely blocked from replacement.
- **Repacking**: Re-serializes updated object buffers, compresses back to UnityWeb via `程序/lzma.exe`, and wraps in ZipCrypto ZIP + AES-256-ECB when saving `.pak` (or writes raw `.assetbundle` directly when opened from an `.assetbundle`).

---

## 4. Desktop UI Architecture & Platform Guardrails

### 4.1 Zero-Lag In-App File & Folder Picker Bridge (Win10 240Hz / 1000Hz Safe)
- **Root Cause**: On Windows 10 22H2 with 240Hz displays and 1000Hz polling-rate mice, native Windows `IFileOpenDialog` / `IFileSaveDialog` (`explorerframe.dll`) lags noticeably when dragged.
- **Unified Event Bridge (`chart_tool.py`)**:
  - `Api._open_file_dialog()` serves as the single entry point for all 8 open/save actions (open pack, unpack folder, extract/replace chart, extract/replace audio, extract/replace cover), routing transparently to the Style C in-app modal picker.
  - The backend parses filters via `_parse_file_types()`, emits `file_picker_open` to the WebUI, and blocks on a `threading.Event` until `resolve_file_picker()` delivers the user's choice.
  - The frontend calls `browse_fs()` (~1 ms directory reads with Quick Access, auto-detected `TopStar2 Music` shortcut, drive sidebar, breadcrumbs, editable path bar, live filename filtering, and extension dropdown). Save mode invokes `check_save_target()` to append extensions and prompt via the app's overwrite confirmation modal if the target file exists.
  - Clicking **`System Dialog…`** in the modal footer seamlessly falls back to `_open_native_file_dialog()`.
  - **Deadlock-Free Shutdown**: `win_close()` cancels and signals any pending picker `threading.Event` so closing the app never hangs a background thread.

### 4.2 Audio Playback, Flash-Free i18n & Ergonomics
- **Dual-Engine Audio**: Uses native Edge WebView2 playback by default (instant scrubbable progress bar even while paused, `Space` play/pause, `←` / `→` seek) and automatically falls back to `程序/ffplay.exe` (lazily extracted from `程序/ffplay.zip`, keeping large binaries out of Git LFS).
- **Synchronous Initial i18n Injection**: The active translation table from `脚本/i18n.py` is injected synchronously before first paint so English launches never flash Chinese labels.
- **Unsaved-Changes Protection**: Guards window close, open-new-pack, and drag-and-drop switches with confirmation prompts; full keyboard navigation (`Ctrl+O`, `Ctrl+S`, `↑`, `↓`, `Delete`) and `:focus-visible` rings work across both Light and Dark themes.

---

## 5. QPS ↔ XML Chart Conversion Pipeline

### 5.1 `.qps` Format & Cryptography (`脚本/decode_qps.py`)
- Plain-text `|||`-delimited container: fields `0..26` form the header, and the final field is a hex-encoded `AES-128-CTR` ciphertext decrypting to an 11-column note CSV.
- **Key Derivation**: Bytes `0..11` come from header indices `[1, 5, 9, 13, 17, 15, 11, 7, 3, 18, 19, 20]`, followed by constant salt `7B F6 01 A8`; CTR starts at big-endian counter `1`. Includes a pure-Python AES-128 fallback when `pycryptodome` is absent.

### 5.2 Playfield Geometry & BlueLine Matching (`qps_to_xml.py` + `xml_to_qps.py` + `BlueLine/`)
- **Aspect & Angle Mapping**: DP_TOOL uses a `640×384` playfield but stores `ty` normalized by width (`640`), so converters scale `ty` by `640 / 384` and reconcile clockwise screen angles (`0°` right, `90°` down) with Unity's negated Euler angles.
- **39 BlueLine Shape Templates (`BlueLine/*.txt`)**:
  - `QPS → XML`: Loads the referenced template points, scales, rotates, and expands them into game pattern nodes.
  - `XML → QPS`: Matches curves against all 39 templates within a `2.0 px` tolerance to restore original BlueLine names/transforms, falling back to straight endpoint lines for custom curves.

---

## 6. Source Module Index

| Module Path | Responsibility |
| :--- | :--- |
| [TopStar2 Studio.bat](../TopStar2%20Studio.bat) | Main desktop GUI launcher (offline bootstrap + drag-and-drop passthrough) |
| [ensure_python.bat](../ensure_python.bat) | Shared offline Python & `程序/*.whl` installer |
| [qps谱面转xml铺面.bat](../qps%E8%B0%B1%E9%9D%A2%E8%BD%ACxml%E9%93%BA%E9%9D%A2.bat) | Batch drag-and-drop `.qps → .xml` launcher |
| [xml铺面转qps谱面.bat](../xml%E9%93%BA%E9%9D%A2%E8%BD%ACqps%E8%B0%B1%E9%9D%A2.bat) | Batch drag-and-drop `.xml → .qps` launcher |
| [脚本/chart_tool.py](../脚本/chart_tool.py) | Core PAK/AssetBundle codec, embedded Style C WebUI, in-app file/folder picker, and dual-engine audio player |
| [脚本/unpack_pak.py](../脚本/unpack_pak.py) | TopStar 2 `.pak` AES-256-ECB + 425-byte ZipCrypto codec & batch unpacker |
| [脚本/extract_bundle.py](../脚本/extract_bundle.py) | Unity 4.6 UnityWeb AssetBundle LZMA & Serialized v9 TypeTree parser |
| [脚本/decode_qps.py](../脚本/decode_qps.py) | DP_TOOL `.qps` header parser & AES-128-CTR codec (with pure-Python AES fallback) |
| [脚本/qps_to_xml.py](../脚本/qps_to_xml.py) | `.qps` → TopStar 2 `PatternFile` `.xml` converter |
| [脚本/xml_to_qps.py](../脚本/xml_to_qps.py) | TopStar 2 `PatternFile` `.xml` → `.qps` reverse converter (39 BlueLine templates) |
| [脚本/i18n.py](../脚本/i18n.py) | Global bilingual Chinese/English translation dictionary |
| [脚本/BlueLine/](../脚本/BlueLine/) | 39 DP_TOOL BlueLine trajectory template files |
