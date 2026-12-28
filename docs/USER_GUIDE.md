[中文](使用教程.md) | **English** · [← Back to README](README_EN.md)

# TopStar2 Studio User Guide

This guide is written for **TopStar 2 players and chart authors**, covering offline environment setup, song-pack editing workflows and shortcuts, 32-bit PNG cover specifications, batch QPS ↔ XML chart conversion, game installation, and troubleshooting.

> Keep the entire tool directory intact. Do not separate `程序`, `脚本`, or the root `.bat` launchers.

---

## 1. First Launch & Offline Setup

### 1. Automatic Offline Bootstrap & Silent Launch
All three root launchers (`TopStar2 Studio.bat`, [qps谱面转xml铺面.bat](../qps谱面转xml铺面.bat), and [xml铺面转qps谱面.bat](../xml铺面转qps谱面.bat)) run [ensure_python.bat](../ensure_python.bat) automatically before starting:

- **Python missing**: Runs the newer bundled Python installer inside `程序\` (preferring 3.15, falling back to 3.14)—simply wait for completion without changing options.
- **`pycryptodome` or `pywebview` missing**: Installs them offline from `.whl` packages inside `程序\` (**no internet required**; Windows 10 / 11 includes Edge WebView2 Runtime).
- **Silent desktop launch**: Once dependencies are present, `TopStar2 Studio.bat` launches the UI silently via `pythonw.exe` with no lingering console window, skipping setup on subsequent runs.

### 2. Theme, Language & Config Persistence
- Use the top-right titlebar buttons to switch **`中文 / EN`** (auto-detected from Windows display language by default) and **Light / Dark (`☀ / ☾`)** themes live.
- Language, theme, and UI preferences persist automatically in `脚本\ui_config.json`.

---

## 2. Editing Song Packs & Interface Workflows

### 1. Opening, Preview Pairing & Incremental Saving
1. Double-click `TopStar2 Studio.bat`, click **Open PAK / AssetBundle** (`Ctrl+O`), or drop `<song_name>.pak` anywhere onto the window (or directly onto `TopStar2 Studio.bat`).
2. Place the sibling preview archive in the same directory named `preview_<song_name>.pak` so cover art, song title, artist, difficulty levels, and preview audio load together automatically.
3. Click **Unpack PAK** to extract `.assetbundle` files from both the main pack and sibling preview pack into their respective `upack\` folders.
4. Click **Save** (`Ctrl+S`) when finished. The tool preserves the opened format (writes `.pak` for `.pak`, `.assetbundle` for `.assetbundle`) and saves incrementally:
   - `<song_name>.pak`: Stores difficulty charts and full audio.
   - `preview_<song_name>.pak`: Stores song title, artist, levels, cover art, and preview audio—**only rewritten when one or more of these preview items changed**.
   - Attempting to switch packs or close the app with unsaved edits triggers a confirmation prompt to prevent accidental data loss.

### 2. Zero-Lag Built-in File & Folder Picker
- **Pain Point**: On Windows 10 with high-refresh-rate displays and high-polling-rate mice, native Windows file dialogs suffer from noticeable drag lag.
- **How It Works**: Every open, unpack-folder, extract, and replace dialog uses an in-app picker featuring Quick Access (including auto-detected `TopStar2 Music`, `Tool Folder`, `Desktop / Downloads / Documents`), drives, clickable breadcrumbs, an editable path bar, live filename filtering, and overwrite confirmation.
- **Outcome**: Smooth, lag-free browsing across all file operations; click **System Dialog…** in the bottom-left corner whenever you prefer the native Windows dialog.

### 3. Charts, Metadata & Empty Slot Management
- **Apply Song Info**: After editing Song ID, Title, Artist, or the selected difficulty's Chart Name, Level, and BPM, click **Apply Song Info** or press **`Enter`** inside the input field (Level must be a whole number ≥ 1; BPM must be a whole number).
- **Keyboard Shortcuts**: Use **`↑` / `↓`** to navigate difficulty rows and **`Delete`** to remove the selected chart.
- **Extract / Replace / Add / Delete Charts**:
  - Click **Extract Chart** to export the selected `.xml` chart, or **Replace Selected Chart** to import a new `.xml` (a safety prompt appears if the chosen file does not look like chart XML).
  - If a difficulty slot is empty, fill in Name, Level, and BPM, then replace to populate the empty slot with a new chart.
  - Clicking **Delete Selected Chart** and saving removes the song from that difficulty's in-game list.

### 4. Dual-Engine Audio Preview & Replacement
- **Playback Controls**: Supports **Play Audio**, **Play Preview** (hidden automatically if no preview pack exists), **Pause / Resume** (`Space`), **Stop**, click/drag timeline scrubbing, and **`←` / `→`** arrow-key seeking.
- **Dual-Engine Decoding**: Playback uses native Edge WebView2 decoding first for instant response; if a track uses an encoding WebView2 cannot decode, playback falls back automatically to `程序\ffplay.exe` (auto-extracted from `程序\ffplay.zip` on first fallback).
- **Extract & Replace Audio**: Use **Extract Full Audio / Extract Preview Audio** and **Replace Full Audio / Replace Preview Audio** to export or swap standard **Ogg** or **Wav** tracks.

---

## 3. Cover Specifications & Replacement Workflow

In-game song titles and artist names are drawn directly into the cover artwork; editing the Title/Artist text fields alone does not alter the image.

### 1. Image Format & Dimension Rules
- Must be a **non-interlaced 24-bit or 32-bit PNG**.
- **Width and height must match the song's original cover exactly** (most songs in the library use **`540×116`**); mismatched dimensions are rejected automatically.
- Save as **32-bit PNG** to preserve the transparent alpha region outside the hexagon border.

### 2. Layout Reference (`封面参照.png`)
Refer to [封面参照.png](../封面参照.png) in the repository root (original `540×116` cover for "1234"):
- Horizontal hexagon with a white outline, black interior, and transparent exterior.
- Song title at top-left, artist below it, and character/visual artwork on the right.

### 3. Replacement Steps & Compressed-Texture Protection
1. Open the song `.pak` and click the main-window cover preview for a **1:1 native-resolution inspection**; optionally click **Extract Cover** to export the original image as a reference.
2. Prepare your matching-size 32-bit PNG, click **Replace Cover**, and press **`Ctrl+S`** to save into `preview_<song_name>.pak`.
3. **Compressed-Texture Protection**:
   - **Root Cause**: A small number of stock songs (such as `Astronomia` `540×116` and `B_Day` `512×128`) store their cover as a compressed Unity texture rather than an uncompressed 32-bit texture; writing raw PNG pixels over a compressed texture would corrupt the archive.
   - **How It Works & Outcome**: The tool inspects the existing cover format before replacement and blocks compressed covers with a clear message, keeping your archives intact.

---

## 4. Batch QPS ↔ XML Chart Conversion

### 1. QPS to XML (Importing into TopStar 2)
- Drag one or more `.qps` files (or a folder containing `.qps` files) onto [qps谱面转xml铺面.bat](../qps谱面转xml铺面.bat) in the root folder.
- The script verifies the offline environment and writes a matching `.xml` chart beside each `.qps` file.
- Open the target song pack in TopStar2 Studio and use **Replace Selected Chart** to import the generated `.xml`.

### 2. XML to QPS (Restoring BlueLine Templates)
- Drag one or more `.xml` charts (or a folder) onto [xml铺面转qps谱面.bat](../xml铺面转qps谱面.bat) to generate sibling `.qps` files ready for DP chart tools.
- **BlueLine Template Restoration**: Using the 39 curve templates under `脚本\BlueLine\`, matching XML trajectories automatically restore their original `BlueLine` shapes; unmatched curves convert cleanly to straight lines between endpoints.

---

## 5. Output Layout & Installing Into Game

Place the saved archives back into your TopStar 2 installation using this folder layout:

```text
<GameRoot>\TopStar2\Music\<song_name>\
  <song_name>.pak
  preview_<song_name>.pak
```

- Keep any accompanying video files (`<song_name>.avi` / `preview_<song_name>.avi`) in the same song folder.
- After copying or overwriting `.pak` files, **fully exit and restart TopStar 2** so the game reloads the updated charts, audio, and covers.

---

## 6. FAQ & Troubleshooting

### 1. In-game song list text didn't change after editing Title / Artist?
- **Root Cause**: TopStar 2's song selection screen displays the title and artist artwork baked directly inside the cover PNG rather than rendering live text metadata.
- **Solution**: Export the original cover or use [封面参照.png](../封面参照.png) as a layout guide to create an updated 32-bit PNG, import it via **Replace Cover**, and press `Ctrl+S` to update `preview_<song_name>.pak`.

### 2. Cover replacement blocked due to compressed texture or mismatched size?
- **Root Cause**: Replacement only supports uncompressed 32-bit textures with exact original pixel dimensions; writing raw PNG data into compressed-texture covers (such as `Astronomia` or `B_Day`) would corrupt the pack.
- **Solution**: For dimension mismatches, resize your artwork to the exact dimensions reported in the prompt and export as non-interlaced 32-bit PNG. For compressed textures, the tool intentionally blocks replacement to prevent archive corruption.

### 3. Need the classic Windows file dialog or experiencing picker lag?
- **Root Cause**: On Windows 10 systems with high-refresh-rate monitors (e.g., 240Hz) and high-polling-rate mice, native Windows file dialogs exhibit window drag lag, so this tool defaults to its zero-lag in-app picker.
- **Solution**: Continue using the built-in picker for smooth navigation, or click **System Dialog…** in the bottom-left corner of the picker modal whenever you want the standard Windows dialog.

### 4. Audio preview won't play or reports missing `ffplay`?
- **Root Cause**: When an audio track uses a codec Edge WebView2 cannot decode natively, the app extracts and launches `程序\ffplay.exe` from `程序\ffplay.zip`. If `程序\` was separated or `ffplay.zip` was quarantined by antivirus software, fallback playback cannot start.
- **Solution**: Ensure `程序\ffplay.zip` is intact inside the tool folder (and excluded from false-positive antivirus quarantine), then click Play again to trigger automatic extraction.

### 5. Desktop app fails to launch?
- **Root Cause**: Usually caused by a stale `PATH` in an already-open Command Prompt after Python installation, an incomplete `程序\` directory, or missing `pycryptodome` / `pywebview` packages.
- **Solution**:
  1. Double-click `TopStar2 Studio.bat` once more so [ensure_python.bat](../ensure_python.bat) re-runs offline dependency checks.
  2. Open a **new** Command Prompt window and verify this prints `ok`:
     ```bat
     py -3 -c "import Crypto, webview; print('ok')"
     ```
  3. If `py` or Python is missing: manually run the newer Python installer in `程序\`, check **Add python.exe to PATH**, finish setup, and open a new Command Prompt.
  4. If `Crypto` or `webview` is missing, run this offline install command from the tool root directory:
     ```bat
     py -3 -m pip install --no-index --find-links="程序" pycryptodome pywebview
     ```
  5. If startup still fails, copy the full error output from Command Prompt for diagnosis.
