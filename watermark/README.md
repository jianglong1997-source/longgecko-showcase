# LongGecko video watermark

Approved full-frame white tiled LongGecko logo: tile_overlay_v4_white.png.
The PNG already includes its opacity. Apply the whole PNG at 0:0, scaling it to the video dimensions.

Clean, unwatermarked videos for Stories:
/workspace/longgecko-showcase-videos/clean_unwatermarked/<ID>.mp4

Clean posters are in its posters/ subfolder. Previous versions are retained in previous_versions/.
Processing records:
/workspace/longgecko-showcase-videos/watermark_state/manifest.json

These folders are outside the published repository. Do not commit or publish clean sources.
This pipeline does not change Google Drive originals.

## Adding or replacing a video

```sh
cd /workspace/longgecko-showcase
python3 watermark/watermark.py add E015 /path/to/clean.mp4 --poster /path/to/clean-poster.jpg
python3 build.py
```

The add command watermarks the video and poster before placing them in videos/ or picker-lg/videos/.
If --poster is omitted, it creates a poster from the clean video.
Every run of python3 build.py also watermarks new or replaced videos and posters in both directories.
Repeated runs skip files already watermarked with the current overlay.
Compare published media with the watermarking records, not byte-for-byte with clean web/ sources.

```sh
python3 watermark/watermark.py verify
```
