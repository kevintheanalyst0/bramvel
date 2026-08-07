# Bramvel logo mark

`bramvel-mark.png` is not a redraw -- it's cropped directly (with a
background-removal pass for transparency) from a reference mockup Kevin
generated with ChatGPT and asked to match exactly, 2026-08-06. Source image
lives at `/home/kevin/.claude/image-cache/b046245c-5059-425b-a90a-3e6a98e42c38/1.png`
on his machine (outside this repo).

Extraction: crop to the glyph's bounding box, threshold near-white
background pixels to transparent with a soft edge falloff, trim, upscale
5x with Lanczos for a crisp render at the ~30px sidebar display size. No
Pillow dependency was added to the project for this -- done as a one-off
via `uv run --with pillow`.

Used once, in the platform home's sidebar (`projects/EATP-027/app/static/index.html`'s
`.brand-mark`). If a favicon or a second placement is ever wanted, re-export
from the same source at the needed size rather than upscaling this file
further.
