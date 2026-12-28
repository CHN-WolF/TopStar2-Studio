[中文](README.md) | **English** · [User Guide](USER_GUIDE.md)

# TopStar2 Studio (`TopStar2-Studio`)

![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.14%20%2F%203.15-3776AB?style=flat-square)
![UI](https://img.shields.io/badge/UI-PyWebView%20(WebView2)-1E88E5?style=flat-square)
![Game](https://img.shields.io/badge/Game-TopStar2%20PAK%20%2F%20QPS-9C27B0?style=flat-square)

A visual song-pack (`.pak` / `.assetbundle`) editor and chart converter desktop tool for **Windows TopStar 2 players and chart authors**. Double-click <a href="../TopStar2%20Studio.bat"><code>TopStar2 Studio.bat</code></a> in the repository root for 100% offline environment verification and silent GUI launch, or drop a song archive directly onto the launcher or open window.

---

## Problems Solved

| Audience/Scenario | Common Pain Point | How This Tool Solves It |
| :--- | :--- | :--- |
| **Chart Authors** | Manually unpacking, editing, and repacking `.pak` / `.assetbundle` files is tedious and risks missing `preview_<song>.pak` or corrupting encryption | **All-in-One Lossless Editing & Auto-Pairing**: Automatically pairs the sibling preview pack on open and writes back incrementally, only rewriting the preview pack when preview data actually changed |
| **DP Chart Porting** | `DP_TOOL` `.qps` charts and TopStar 2 `.xml` charts are incompatible, making manual BlueLine curve redrawing slow and error-prone | **Batch QPS ↔ XML Conversion**: Drag and drop files or folders to convert in batches, automatically matching and restoring 39 `BlueLine` curve templates |
| **Cover & Audio Swaps** | Wrong cover dimensions or overwriting compressed textures can break in-game loading, while some audio tracks cannot be previewed easily | **Strict Cover Validation + Dual-Engine Audio**: Verifies exact PNG dimensions and blocks compressed-texture replacement; previews audio natively via Edge WebView2 with automatic fallback to bundled `ffplay.exe` |
| **High-Refresh Windows 10** | Native Windows file dialogs suffer from window drag lag on high-refresh-rate displays paired with 1000Hz mice | **Zero-Lag Built-in File & Folder Picker**: Defaults to an in-app picker with auto-detected `TopStar2 Music` shortcut while keeping a `System Dialog…` fallback |
| **Offline Environments** | Installing Python and native GUI/crypto packages often fails on offline or restricted machines | **100% Offline Bundle**: Ships Python 3.14 / 3.15 installers and all required `.whl` packages inside `程序/` for zero-network setup |

---

## Key Features

### Pack Editing: Lossless Charts, Audio & Metadata
- **Auto-Paired Packs & Incremental Save**: Opens `.pak` or `.assetbundle` files with automatic sibling `preview_<song>.pak` pairing, 1-click unpacking to `upack/`, and clean format-preserving writes that skip untouched preview packs.
- **Inline Chart Slot & Metadata Management**: Edit Song ID, Title, Artist, and per-difficulty Chart Name, Level, and BPM; extract, replace, populate empty slots, or delete charts with keyboard shortcuts and unsaved-changes confirmation.
- **Dual-Engine Audio Preview & Replacement**: Play full and preview tracks with scrubbable progress bar and arrow-key seeking, extract or replace Ogg / Wav audio, and fall back seamlessly to bundled `ffplay.exe` when WebView2 cannot decode a track.

### Covers & Chart Conversion: Strict Validation & QPS ↔ XML
- **1:1 Cover Inspection & Corruption Guard**: Click the main-window cover preview for a native 1:1 lightbox; validates non-interlaced 24/32-bit PNG dimensions on replacement and safely blocks compressed-texture covers.
- **Drag-and-Drop QPS ↔ XML Batch Tools**: Drop `.qps` or `.xml` files or folders onto the converter scripts for batch processing, restoring 39 `BlueLine` curve templates automatically when converting XML back to QPS.

### Desktop Experience & Offline Bundle: Zero-Lag Picker & Zero-Network Setup
- **Zero-Lag Built-in File & Folder Picker**: Features Quick Access, auto-detected `TopStar2 Music` shortcut, clickable breadcrumbs, editable path bar, live filename filtering, overwrite confirmation, and a `System Dialog…` fallback button.
- **Turnkey Bilingual Dual-Theme App**: Launches silently via `pythonw.exe` with live `中文 / EN` and Light/Dark theme persistence; every runtime installer and wheel is bundled offline inside `程序/`.

---

## Requirements

| Component | Details |
| :--- | :--- |
| **OS** | Windows 10 / Windows 11 (64-bit, built-in Edge WebView2 Runtime) |
| **Python** | Python 3.14 or 3.15 (auto-installed offline from `程序/` by `ensure_python.bat` if missing) |
| **Python Packages** | `pycryptodome`, `pywebview`, `pythonnet`, `cffi`, `bottle`, etc. bundled in `程序/` (**100% offline**) |
| **Audio Fallback** | Native Edge WebView2 primary; auto-extracts `ffplay.exe` from `程序/ffplay.zip` on demand |

---

## Quick Start

1. Keep the entire `TopStar2 Studio` folder intact and double-click <a href="../TopStar2%20Studio.bat"><code>TopStar2 Studio.bat</code></a> in the root directory (first launch completes offline setup automatically).
2. Click **Open PAK / AssetBundle** (`Ctrl+O`) or drag `<song_name>.pak` into the window to edit charts, audio, cover art, or metadata, then press **`Ctrl+S`** to save.
3. Place both `<song_name>.pak` and `preview_<song_name>.pak` into `TopStar2\Music\<song_name>\` and fully restart TopStar 2.

> For detailed UI controls and shortcuts, 32-bit PNG cover specifications, QPS ↔ XML batch workflows, and troubleshooting, see the **[User Guide](USER_GUIDE.md)**.

---

## Directory Layout

```text
TopStar2 Studio/
├─ TopStar2 Studio.bat               # Main launcher: offline bootstrap + silent GUI (supports drag-and-drop)
├─ ensure_python.bat                 # Shared offline bootstrapper (installs Python + 程序/*.whl)
├─ qps谱面转xml铺面.bat               # Drag-and-drop batch converter: DP_TOOL .qps → TopStar2 .xml
├─ xml铺面转qps谱面.bat               # Drag-and-drop reverse converter: TopStar2 .xml → DP_TOOL .qps
├─ 封面参照.png                       # Original 540×116 cover layout reference ("1234")
├─ .gitattributes                    # Enforces verbatim CRLF bytes for *.bat / *.cmd
├─ .gitignore                        # Ignores caches, extracted outputs, and local UI config
├─ docs/                             # Bilingual documentation (zero .md files in repo root)
│  ├─ README.md                      # Chinese overview (auto-rendered on GitHub home)
│  ├─ README_EN.md                   # English README
│  ├─ 使用教程.md                     # Chinese User Guide, Cover Specs & Troubleshooting
│  └─ USER_GUIDE.md                  # English User Guide, Cover Specs & Troubleshooting
├─ 程序/                              # Offline Python installers, full .whl suite, lzma.exe & ffplay.zip
└─ 脚本/                              # chart_tool.py main app, PAK/Bundle/QPS codecs & BlueLine/ templates
```

---

## CLI & Shortcut Usage

```bat
:: Launch the desktop editor, or open a specific song pack directly
TopStar2 Studio.bat
TopStar2 Studio.bat "F:\SteamLibrary\steamapps\common\TopStar2\Music\1234\1234.pak"

:: Batch convert QPS ↔ XML charts (single file, multiple files, or folders)
qps谱面转xml铺面.bat "D:\charts\song_normal.qps"
xml铺面转qps谱面.bat "D:\charts\song_normal.xml"

:: Batch unpack every .pak under a TopStar 2 Music folder into per-song upack/ directories
py -3 脚本\unpack_pak.py --batch "F:\SteamLibrary\steamapps\common\TopStar2\Music"

:: Verify offline dependencies are ready
py -3 -c "import Crypto, webview; print('ok')"
```
