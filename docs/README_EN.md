[中文](README.md) | **English** · [User Guide](USER_GUIDE.md) · [Cover Requirements](COVER_REQUIREMENTS.md) · [Architecture & Implementation](ARCHITECTURE_EN.md)

# TopStar2 Studio (`TopStar2-Studio`)

![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.14%20%2F%203.15-3776AB?style=flat-square)
![UI](https://img.shields.io/badge/UI-PyWebView%20(WebView2)-1E88E5?style=flat-square)
![Game](https://img.shields.io/badge/Game-TopStar2%20PAK%20%2F%20QPS-9C27B0?style=flat-square)

**TopStar2 Studio** is a Windows desktop editor and chart conversion toolkit for `TopStar2` song archives (`.pak` / `.assetbundle`). Inspect, extract, replace, and losslessly write back charts, full/preview audio, 32-bit PNG covers, and song metadata—plus batch-convert `.qps ↔ .xml` charts.

Double-click [`TopStar2 Studio.bat`](../TopStar2%20Studio.bat) for **100% offline environment self-setup** and launch, or drag a `.pak` / `.assetbundle` directly onto the launcher icon or the open app window.

## Documentation

| Guide | Audience | Overview |
| :--- | :--- | :--- |
| [README_EN.md](README_EN.md) (this file) | All Users | Project overview, key features, directory layout, requirements, and quick start |
| [USER_GUIDE.md](USER_GUIDE.md) | Desktop Users | Offline setup, interface controls, audio playback, chart converters, and troubleshooting |
| [COVER_REQUIREMENTS.md](COVER_REQUIREMENTS.md) | Pack / Cover Creators | 540×116 32-bit PNG rules, hexagon layout reference, and compressed texture limitations |
| [Architecture & Implementation](ARCHITECTURE_EN.md) | Developers / Maintainers | Architecture diagram, `.pak`/UnityWeb codecs, in-app picker bridge, QPS crypto, and source map |
| [中文文档](README.md) | 中文用户 | 完整中文项目首页、使用教程、封面要求与技术架构文档 |

---

## Key Features

- **All-in-One Lossless Pack Editing**: Opens `.pak` or unpacked `.assetbundle` files, automatically pairs sibling `preview_<song>.pak` archives, unpacks to `upack/` in one click, and writes back cleanly (only rewriting the preview pack when preview fields or assets changed).
- **Built-in Zero-Lag File & Folder Picker (Win10 240Hz / 1000Hz Safe)**: All open/save operations (packs, charts, audio, covers, unpack folders) default to a Style C in-app modal picker with Quick Access (including auto-detected `TopStar2 Music` library), drive list, editable path bar, clickable breadcrumbs, live filename filter, extension selector, and overwrite confirmation—completely bypassing Windows 10 `explorerframe.dll` drag lag while preserving a **System Dialog…** fallback button.
- **Chart & Metadata Workbench**: Lists all difficulty slots (Difficulty / Chart / Level / BPM / Size / Status) with inline editing for Song ID, Title, Artist, Chart Name, Level, and BPM; supports extract, replace, populate empty slot, delete, keyboard shortcuts (`Ctrl+O`, `Ctrl+S`, `↑`, `↓`, `Delete`), and unsaved-changes confirmation.
- **Dual-Engine Audio Player & Replacement**: Plays full and preview tracks with Play, Pause/Resume (`Space`), scrubbable progress bar, and keyboard seek (`←` / `→`). Uses native Edge WebView2 playback by default and transparently falls back to bundled `ffplay.exe` (auto-extracted from `程序/ffplay.zip`).
- **Crisp Cover Preview & Validation**: Displays covers clearly in the main window with click-to-zoom 1:1 native inspection, extract, and dimension-validated 32-bit PNG replacement (reference template `封面参照.png` included).
- **Batch QPS ↔ XML Chart Conversion**: Drag `.qps` / `.xml` files or folders onto the converter `.bat` launchers to batch-convert charts with full restoration of 39 `BlueLine` trajectory templates for DP chart workflows.
- **100% Offline Bundle & Dual-Theme UI**: Ships Python 3.15/3.14 installers and every required `.whl` (`pycryptodome`, `pywebview`, `pythonnet`, etc.) in `程序/` with **zero internet required**; top bar provides instant **`中文 / EN`** and **Light / Dark** theme switching.

---

## Directory Layout

```text
TopStar2 Studio/
├─ TopStar2 Studio.bat               # Main launcher: offline dependency check + GUI (supports drop)
├─ ensure_python.bat                 # Shared offline bootstrapper (Python + bundled .whl packages)
├─ qps谱面转xml铺面.bat               # Drag-and-drop batch converter: DP_TOOL .qps → TopStar2 .xml
├─ xml铺面转qps谱面.bat               # Drag-and-drop reverse converter: TopStar2 .xml → DP_TOOL .qps
├─ 封面参照.png                       # Original 540×116 cover layout reference ("1234")
├─ .gitattributes                    # Enforces verbatim CRLF bytes for *.bat / *.cmd in Git
├─ .gitignore                        # Ignores caches, extracted outputs, and local UI config
├─ docs/                             # Bilingual documentation portal (zero .md files in repo root)
│  ├─ README.md                      # Chinese portal README
│  ├─ README_EN.md                   # English portal README
│  ├─ 使用教程.md                     # Chinese User Guide
│  ├─ USER_GUIDE.md                  # English User Guide
│  ├─ 封面要求.md                     # Chinese Cover Requirements
│  ├─ COVER_REQUIREMENTS.md          # English Cover Requirements
│  ├─ ARCHITECTURE.md                # Chinese Architecture & Implementation
│  └─ ARCHITECTURE_EN.md             # English Architecture & Implementation
├─ 程序/                              # 100% offline installers, wheels, and helper binaries
│  ├─ python-3.15.2-amd64.exe        # Bundled Python 3.15 installer (preferred)
│  ├─ python-3.14.10-amd64.exe       # Bundled Python 3.14 installer (fallback)
│  ├─ pywebview / pythonnet / pycryptodome offline .whl suite
│  ├─ lzma.exe                       # UnityWeb AssetBundle LZMA compressor
│  ├─ ffplay.zip                     # Fallback audio player archive (auto-extracts ffplay.exe)
│  └─ ffplay-LICENSE.txt             # FFmpeg / ffplay license notice
└─ 脚本/                              # Python backend, embedded WebUI, and chart converters
   ├─ chart_tool.py                  # Main app: PAK/AssetBundle codec + Style C WebUI + in-app picker
   ├─ unpack_pak.py                  # TopStar2 .pak AES-256-ECB + 425-byte ZipCrypto codec
   ├─ extract_bundle.py              # Unity 4.6 UnityWeb AssetBundle LZMA & serialized parser
   ├─ decode_qps.py                  # DP_TOOL .qps header parser & AES-128-CTR decryptor
   ├─ qps_to_xml.py                  # .qps → TopStar2 PatternFile .xml converter
   ├─ xml_to_qps.py                  # TopStar2 PatternFile .xml → .qps converter (BlueLine matching)
   ├─ i18n.py                        # Global bilingual Chinese/English dictionary
   └─ BlueLine/                      # 39 DP_TOOL BlueLine curve definitions (*.txt)
```

---

## Requirements

| Component | Details |
| :--- | :--- |
| **OS** | Windows 10 / Windows 11 (64-bit, built-in Microsoft Edge WebView2 Runtime) |
| **Python** | Python 3.14 or 3.15 (auto-installed from `程序/` by `ensure_python.bat` if missing) |
| **Python Packages** | `pycryptodome`, `pywebview`, `pythonnet`, `clr_loader`, `cffi`, `bottle`, etc. bundled as `.whl` files in `程序/` (**100% offline install**) |
| **Audio Fallback** | Native Edge WebView2 audio primary; auto-extracts `ffplay.exe` from `程序/ffplay.zip` on fallback |

---

## Quick Start

### 1. Edit TopStar 2 Song Packs (GUI)
1. Keep the entire `TopStar2 Studio` directory intact and double-click **`TopStar2 Studio.bat`** (first launch installs Python and all offline wheels automatically).
2. Click **Open PAK / AssetBundle** (`Ctrl+O`) to pick a song pack via the built-in zero-lag file picker—or drop `<song_name>.pak` onto the app window or `.bat` icon.
3. Keep `preview_<song_name>.pak` in the same folder so cover art, title, artist, levels, and preview audio load alongside the main pack.
4. Edit metadata, preview/replace audio, replace/extract/delete difficulty charts, or replace the 32-bit PNG cover, then press **`Ctrl+S`** (or click **Save**) to write back.
5. Place both `<song_name>.pak` and `preview_<song_name>.pak` inside `TopStar2\Music\<song_name>\` and restart the game.

### 2. Batch QPS ↔ XML Chart Conversion
- **QPS → XML**: Drag one or more `.qps` files (or a folder) onto **`qps谱面转xml铺面.bat`** to generate sibling `.xml` charts.
- **XML → QPS**: Drag one or more `.xml` files (or a folder) onto **`xml铺面转qps谱面.bat`** to restore sibling `.qps` files.

---

## Tips & FAQ

- **Edited Title/Artist didn't change song-select artwork**: Song-list text is baked into the cover image. Follow [COVER_REQUIREMENTS.md](COVER_REQUIREMENTS.md) to prepare a matching 32-bit transparent PNG and use **Replace Cover**.
- **Certain covers cannot be replaced**: `Astronomia` and `B_Day` use compressed Unity textures; the tool blocks replacement to protect pack integrity.
- **Prefer the classic Windows file dialog**: Click **`System Dialog…`** in the bottom-left corner of the built-in file/folder picker modal at any time.
- **`py` not found after installing Python**: Open a **new** Command Prompt window so updated `PATH` variables take effect; see [USER_GUIDE.md](USER_GUIDE.md) for full troubleshooting.

---

## CLI & Shortcut Usage

You can also invoke launchers or lower-level tools directly from Command Prompt:

```bat
:: Launch the desktop editor, or open a specific song pack directly
TopStar2 Studio.bat
TopStar2 Studio.bat "F:\SteamLibrary\steamapps\common\TopStar2\Music\1234\1234.pak"

:: Batch convert QPS to XML or reverse-convert XML to QPS
qps谱面转xml铺面.bat "D:\charts\song_normal.qps"
xml铺面转qps谱面.bat "D:\charts\song_normal.xml"

:: Batch unpack every .pak under a TopStar 2 Music directory
py -3 脚本\unpack_pak.py --batch "F:\SteamLibrary\steamapps\common\TopStar2\Music"

:: Verify offline dependencies are ready
py -3 -c "import Crypto, webview; print('ok')"
```
