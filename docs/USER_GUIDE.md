[中文](使用教程.md) | **English** · [← Back to README](README_EN.md)

# TopStar2 Studio User Guide

Keep the entire folder together. Do not separate or move individual files out of it.

For first-time use, complete **1. Installation** first. Once installed, you can go straight to **2. Edit Songs**.

## 1. Installation

Before launching, all three `.bat` files automatically check whether Python, `pycryptodome`, and `pywebview` are installed:

- If Python is missing, they automatically install the newer installer in the `程序` folder. Wait for the installer window to finish without changing any options.
- If `pycryptodome` or `pywebview` is missing, they automatically install them **offline** from the `.whl` packages bundled in the `程序` folder (**no internet connection required**; Windows 10/11 includes WebView2 Runtime).

If everything is already installed, this check is skipped automatically and the tool opens immediately.

## 2. Edit Songs

1. Double-click `TopStar2 Studio.bat`, then click **Open PAK / AssetBundle** (`Ctrl+O`) or drag `<song_name>.pak` directly into the window (you can also drop a `.pak` onto `TopStar2 Studio.bat`).
2. Keep the preview pack in the same folder named `preview_<song_name>.pak` so the cover, song title, artist, levels, and preview audio load together.
3. When finished, click **Save** (`Ctrl+S`). It writes `.pak` if you opened a `.pak`, or `.assetbundle` if you opened an `.assetbundle`.

Saving writes the following files:

- `<song_name>.pak`: Charts and full audio.
- `preview_<song_name>.pak`: Song title, artist, levels, cover, and preview audio. The preview pack is only rewritten if any of these fields or assets were modified.

To install into the game, place both `.pak` files inside `Music\<song_name>\` and restart the game.

### Interface & Controls

- **Top Bar Toggles:** Switch between **`中文 / EN`** and **Light / Dark (`☀ / ☾`)** themes in real time from the top-right pills. Preferences are saved automatically to `脚本\ui_config.json`.
- **Open PAK / AssetBundle (`Ctrl+O`) & Built-in Picker:** All open, unpack-folder, extract, and replace file/folder dialogs use the built-in Style C zero-lag picker modal (with Quick Access + auto-detected `TopStar2 Music`, clickable breadcrumbs, editable path bar, live filename filtering, overwrite confirmation, and a **System Dialog…** fallback button). You can also drop another pack anywhere onto the window at any time to switch songs.
- **Unpack PAK:** Extracts `.assetbundle` files from both the main pack and adjacent preview pack into sibling `upack` folders.
- **Extract Chart:** Select a difficulty row first, then export its `.xml` chart file.
- **Extract Full Audio / Extract Preview Audio:** Export embedded Ogg or Wav audio (preview buttons are hidden when no preview pack is present).
- **Extract Cover / Replace Cover:** Read [COVER_REQUIREMENTS.md](COVER_REQUIREMENTS.md) first—replacement PNG dimensions must match the original cover exactly. The cover displays clearly in the main window; **click the cover preview to inspect it at 1:1 original resolution**.
- **Apply Song Info (or press `Enter` in any input):** Applies Song ID, Title, Artist, and the selected difficulty's Chart Name, Level, and BPM. Note that the text shown in the in-game song list is rendered inside the cover image—editing text fields does not alter the cover image.
- **Audio Player & Progress Bar:** Includes **Play Audio**, **Play Preview**, **Pause / Resume** (`Space` shortcut), **Stop**, and an interactive scrubbable progress bar (click or drag to seek, even while paused). Playback uses native Edge WebView2 decoding by default and automatically falls back to bundled `ffplay.exe` (extracted from `程序\ffplay.zip`) if needed.
- **Replace Selected Chart:** Replaces the selected difficulty with your `.xml` chart. For an empty slot, you can fill in Name, Level, and BPM and load a new chart.
- **Delete Selected Chart:** Removes the chart so the song will no longer appear in the song list for that difficulty.
- **Replace Full Audio / Replace Preview Audio:** Replaces embedded audio with an Ogg or Wav file.

## 3. Other Tools

- **Chart Conversion (QPS → XML):** Drag one or more `.qps` files (or an entire folder) onto `qps谱面转xml铺面.bat`. A matching `.xml` file is generated beside each `.qps`, ready to import via **Replace Selected Chart** in TopStar2 Studio.
- **Reverse Conversion (XML → QPS):** Drag one or more `.xml` charts (or an entire folder) onto `xml铺面转qps谱面.bat`. A matching `.qps` file is generated beside each `.xml` for opening in the DP chart tool. Blue lines whose points and shapes match are restored to their original shapes; unmatched ones become straight lines between their endpoints.

## 4. Troubleshooting

Check these steps in order:

1. Run any `.bat` file again so it can automatically install missing components.
2. Open a **new** Command Prompt window after installation (existing windows keep stale environment variables).
3. Run the following check in the new Command Prompt and verify it prints `ok`:

```bat
py -3 -c "import Crypto, webview; print('ok')"
```

4. If Python is not found: double-click the newer Python installer in `程序`, check **Add python.exe to PATH**, complete installation, and open a new Command Prompt.
5. If `Crypto` or `webview` is missing, run this offline install command from the tool root folder:

```bat
py -3 -m pip install --no-index --find-links="程序" pycryptodome pywebview
```

6. If it still won't open, share the exact error output from Command Prompt.
