[中文](README.md) | **English** · [User Guide](USER_GUIDE.md)

# TopStar2 Studio (`TopStar2-Studio`)

![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.14%20%2F%203.15-3776AB?style=flat-square)
![UI](https://img.shields.io/badge/UI-PyWebView%20(WebView2)-1E88E5?style=flat-square)
![Game](https://img.shields.io/badge/Game-TopStar2%20PAK%20%2F%20QPS-9C27B0?style=flat-square)

**TopStar2 Studio** is a Windows desktop editor and chart converter for `TopStar2` song archives (`.pak` / `.assetbundle`). Inspect, extract, replace, and losslessly write back charts, full/preview audio, 32-bit PNG covers, and song metadata—plus batch-convert `.qps ↔ .xml` charts.

Double-click [`TopStar2 Studio.bat`](../TopStar2%20Studio.bat) for **100% offline setup** and launch, or drop a `.pak` / `.assetbundle` directly onto the launcher icon or the open app window.

## Documentation

| Guide | Audience | Overview |
| :--- | :--- | :--- |
| [README_EN.md](README_EN.md) (this file) | All Users | Project overview, key features, requirements, 3-step quick start, layout, and CLI |
| [USER_GUIDE.md](USER_GUIDE.md) | Desktop Users | Offline setup, interface controls & shortcuts, cover specs, QPS↔XML tools, and troubleshooting |
| [中文文档](README.md) | 中文用户 | 中文项目首页与完整使用教程 |

---

## Key Features

- **All-in-One Lossless Pack Editing**: Opens `.pak` or `.assetbundle` files, auto-pairs sibling `preview_<song>.pak`, unpacks to `upack/` in one click, and writes back cleanly without touching unmodified preview packs.
- **Zero-Lag Built-in File & Folder Picker**: All open, save, and unpack-folder actions default to a Style C in-app picker (with auto-detected `TopStar2 Music` shortcut, Quick Access, breadcrumbs, live filter, and overwrite confirm), bypassing Windows 10 high-refresh / 1000Hz mouse native dialog lag while retaining a `System Dialog…` fallback.
- **Chart & Metadata Workbench**: Inline editing for Song ID, Title, Artist, Chart Name, Level, and BPM; extract, replace, populate empty slots, and delete charts with keyboard shortcuts and unsaved-changes guards.
- **Dual-Engine Audio Preview & Replacement**: Full and preview playback with scrubbable progress bar and keyboard seek; uses native Edge WebView2 decoding with automatic fallback to bundled `ffplay.exe`.
- **Crisp Cover Preview & Validation**: Clear main-window cover preview with click-to-zoom 1:1 inspection, dimension-checked 32-bit PNG replacement, and compressed-texture protection.
- **Batch QPS ↔ XML Conversion & 100% Offline Bundle**: Drag-and-drop batch chart conversion restoring 39 `BlueLine` curve templates; ships Python installers and all `.whl` dependencies offline.

---

## Requirements

| Component | Details |
| :--- | :--- |
| **OS** | Windows 10 / Windows 11 (64-bit, built-in Edge WebView2 Runtime) |
| **Python** | Python 3.14 or 3.15 (auto-installed from `程序/` by `ensure_python.bat` if missing) |
| **Python Packages** | `pycryptodome`, `pywebview`, `pythonnet`, `cffi`, `bottle`, etc. bundled in `程序/` (**100% offline**) |
| **Audio Fallback** | Native Edge WebView2 primary; auto-extracts `ffplay.exe` from `程序/ffplay.zip` on fallback |

---

## Quick Start

1. Keep the entire `TopStar2 Studio` directory intact and double-click **`TopStar2 Studio.bat`** (first launch installs everything offline automatically).
2. Click **Open PAK / AssetBundle** (`Ctrl+O`) or drag `<song_name>.pak` into the window to edit, then press **`Ctrl+S`** to save.
3. Place both `<song_name>.pak` and `preview_<song_name>.pak` into `TopStar2\Music\<song_name>\` and restart the game.

> For detailed interface controls, 32-bit PNG cover specifications, QPS ↔ XML batch workflows, and troubleshooting, read **[USER_GUIDE.md](USER_GUIDE.md)**.

---

## Directory Layout

```text
TopStar2 Studio/
├─ TopStar2 Studio.bat               # Main launcher: offline bootstrap + GUI (supports drop)
├─ ensure_python.bat                 # Shared offline bootstrapper (Python + 程序/*.whl)
├─ qps谱面转xml铺面.bat               # Drag-and-drop batch converter: DP_TOOL .qps → TopStar2 .xml
├─ xml铺面转qps谱面.bat               # Drag-and-drop reverse converter: TopStar2 .xml → DP_TOOL .qps
├─ 封面参照.png                       # Original 540×116 cover layout reference ("1234")
├─ .gitattributes                    # Enforces verbatim CRLF bytes for *.bat / *.cmd
├─ .gitignore                        # Ignores caches, extracted outputs, and local UI config
├─ docs/                             # Bilingual documentation (zero .md files in repo root)
│  ├─ README.md                      # Chinese portal README
│  ├─ README_EN.md                   # English portal README
│  ├─ 使用教程.md                     # Chinese User Guide, Cover Specs & Troubleshooting
│  └─ USER_GUIDE.md                  # English User Guide, Cover Specs & Troubleshooting
├─ 程序/                              # Bundled Python installers, offline .whl suite, lzma.exe & ffplay.zip
└─ 脚本/                              # chart_tool.py main app, PAK/Bundle/QPS codecs & BlueLine/ templates
```

---

## CLI & Shortcut Usage

```bat
:: Launch the desktop editor, or open a specific song pack directly
TopStar2 Studio.bat
TopStar2 Studio.bat "F:\SteamLibrary\steamapps\common\TopStar2\Music\1234\1234.pak"

:: Batch convert QPS ↔ XML charts
qps谱面转xml铺面.bat "D:\charts\song_normal.qps"
xml铺面转qps谱面.bat "D:\charts\song_normal.xml"

:: Batch unpack every .pak under a TopStar 2 Music folder
py -3 脚本\unpack_pak.py --batch "F:\SteamLibrary\steamapps\common\TopStar2\Music"

:: Verify offline dependencies are ready
py -3 -c "import Crypto, webview; print('ok')"
```
