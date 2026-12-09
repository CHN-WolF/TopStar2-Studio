[中文](使用教程.md) | **English** · [← Back to README](README_EN.md)

# TopStar2 Studio User Guide

> Keep the entire tool folder intact. Do not separate `程序`, `脚本`, or the `.bat` launchers.

---

## 1. First Launch & Offline Setup

Before launching, all three `.bat` files run `ensure_python.bat` automatically:

- **Python missing**: Installs the newer bundled Python installer in `程序\` automatically—simply wait for completion without changing options.
- **`pycryptodome` or `pywebview` missing**: Installs them **offline** from `.whl` packages inside `程序\` (**no internet required**; Windows 10/11 includes WebView2 Runtime).
- Once installed, subsequent launches skip setup and open immediately.

---

## 2. Editing Song Packs & Interface Controls

### 1. Opening, Pairing & Saving
1. Double-click **`TopStar2 Studio.bat`**, click **Open PAK / AssetBundle** (`Ctrl+O`), or drop `<song_name>.pak` onto the window (or directly onto `TopStar2 Studio.bat`).
2. Keep the preview pack in the same folder named `preview_<song_name>.pak` so cover art, song title, artist, levels, and preview audio load together.
3. Click **Save** (`Ctrl+S`) when finished: writes `.pak` if opened from `.pak`, or `.assetbundle` if opened from `.assetbundle`.
   - `<song_name>.pak`: Difficulty charts and full audio.
   - `preview_<song_name>.pak`: Title, artist, levels, cover, and preview audio (**only rewritten if any of these fields or assets were modified**).
4. Place both `.pak` files inside `TopStar2\Music\<song_name>\` and **restart TopStar 2** to take effect.

### 2. Interface Controls & Shortcuts
- **Top Bar Toggles**: Switch **`中文 / EN`** and **Light / Dark (`☀ / ☾`)** themes live; preferences are saved to `脚本\ui_config.json`.
- **Open PAK / AssetBundle (`Ctrl+O`) & Built-in Picker**: All open, unpack-folder, extract, and replace dialogs use the built-in Style C zero-lag picker (with Quick Access, auto-detected `TopStar2 Music` shortcut, clickable breadcrumbs, editable path bar, live filename filter, overwrite confirmation, and a **System Dialog…** fallback button).
- **Unpack PAK**: Extracts `.assetbundle` files from both the main pack and sibling preview pack into `upack` folders.
- **Apply Song Info (`Enter` in inputs)**: Applies Song ID, Title, Artist, and the selected difficulty's Chart Name, Level, and BPM (use `↑` / `↓` to navigate rows and `Delete` to remove a chart). Note that in-game song-list text is baked into the cover image—editing text fields does not alter the image.
- **Extract / Replace / Delete Chart**: Export or replace a difficulty's `.xml` chart; empty slots can be populated after filling in Name, Level, and BPM; deleting removes the song from that difficulty's list.
- **Extract / Replace Cover**: Replacement PNGs must match the rules in **3. Cover Specifications** below; **click the cover preview** in the main window for a 1:1 native-resolution modal inspection.
- **Audio Player & Replacement**: Play full or preview audio with **Pause / Resume** (`Space`), **Stop**, scrubbable progress bar, and keyboard seek (`←` / `→`), plus extract/replace Ogg or Wav tracks (preview buttons hide automatically when no preview pack exists). Uses native Edge WebView2 decoding first and falls back to `程序\ffplay.exe` (auto-extracted from `程序\ffplay.zip`).

---

## 3. Cover Specifications

In-game song titles and artist names are drawn directly into the cover image; editing the Title/Artist text boxes does not modify the artwork.

### 1. Image Format
- Non-interlaced **24-bit or 32-bit PNG**.
- **Width and height must match the song's original cover exactly** (44 existing songs use **`540×116`**); mismatched dimensions are rejected.
- Save as **32-bit PNG** to keep the area outside the hexagon transparent.

### 2. Layout Reference (`封面参照.png`)
Refer to `封面参照.png` in the root folder (original `540×116` cover for "1234"):
- Horizontal hexagon with a white border, black interior, transparent exterior.
- Song title at top-left, artist below it, character/portrait on the right.

### 3. Replacing & Non-Replaceable Covers
1. Open the song `.pak`, optionally click **Extract Cover** as a template, prepare your matching 32-bit PNG, click **Replace Cover**, and save (`Ctrl+S`) to `preview_<song_name>.pak`.
2. **Compressed Texture Limitation**: `Astronomia` (`540×116`) and `B_Day` (`512×128`) use compressed Unity textures and are safely blocked from replacement.

---

## 4. Batch QPS ↔ XML Chart Conversion

- **QPS → XML**: Drag one or more `.qps` files (or a folder) onto **`qps谱面转xml铺面.bat`** to generate sibling `.xml` charts ready to import via **Replace Selected Chart**.
- **XML → QPS**: Drag one or more `.xml` files (or a folder) onto **`xml铺面转qps谱面.bat`** to restore sibling `.qps` files for DP chart tools. Matching BlueLine curves restore their original `BlueLine` template shapes; unmatched curves convert to straight lines between endpoints.

---

## 5. FAQ & Troubleshooting

1. **Title/Artist text didn't change in the in-game song list**: Song-list text is baked inside the cover PNG—replace the cover image following **3. Cover Specifications**.
2. **Prefer the classic Windows file dialog**: Click **`System Dialog…`** in the bottom-left corner of the built-in file/folder picker modal.
3. **App fails to launch (check in order)**:
   - Run any `.bat` file again to trigger automatic offline dependency setup.
   - Open a **new** Command Prompt window after Python installation (old windows keep stale `PATH`) and confirm this prints `ok`:
     ```bat
     py -3 -c "import Crypto, webview; print('ok')"
     ```
   - If Python is not found: double-click the newer Python installer in `程序\`, check **Add python.exe to PATH**, finish installing, and open a new Command Prompt.
   - If `Crypto` or `webview` is missing, run this offline command from the tool root folder:
     ```bat
     py -3 -m pip install --no-index --find-links="程序" pycryptodome pywebview
     ```
   - If it still fails, share the exact error output from Command Prompt.
