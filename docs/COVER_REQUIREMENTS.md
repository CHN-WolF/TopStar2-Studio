[中文](封面要求.md) | **English** · [← Back to README](README_EN.md)

# TopStar2 Studio Cover Requirements

The song title and artist shown in the in-game song list are drawn directly in the cover image. Changing the **Title** or **Artist** text fields in the tool will not alter this image.

## Image Format

- Must be a non-interlaced 24-bit or 32-bit PNG file.
- Width and height must match the song's original cover exactly; the tool will reject images with different dimensions.
- Among existing songs, 44 covers are **540×116**.
- The area outside the frame must be transparent. Save as a 32-bit PNG to preserve transparency outside the hexagon.

## Layout

Refer to `封面参照.png`, which is the original 540×116 cover for "1234".

- Horizontal hexagon with a white border.
- Song title at the top-left, artist name below it.
- Character/portrait on the right.
- Black background inside the hexagon, transparent outside the border.

## Replacing in the Tool

1. Open `TopStar2 Studio.bat`, then open the song `.pak`.
2. To use the current cover as a reference, click **Extract cover** to export the song's existing cover.
3. Prepare your PNG with the exact dimensions above and click **Replace cover**.
4. Click **Save**. The cover is written into the adjacent `preview_<song_name>.pak`.

## Non-replaceable Covers

The covers for **Astronomia** and **B_Day** use compressed textures and cannot be replaced by the tool.

- Astronomia: 540×116, compressed format.
- B_Day: 512×128, compressed format.
