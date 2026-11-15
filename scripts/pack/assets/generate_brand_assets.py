#!/usr/bin/env python3
"""Generate the 新小蝶 brand asset set from the master character artwork.

Input : a single transparent-background PNG of the character (mask/robot).
Output: scripts/pack/assets/brand-xinxiaodie.{png,-avatar.png,-logo-light.png,
        -logo-dark.png,-favicon.svg}

Run from the repo root:
    .venv-byoc/bin/python scripts/pack/assets/generate_brand_assets.py <source.png>

Kept in the repo so the derived assets can be regenerated when the artwork is
revised; the build pipeline (tauri icon + apply_brand.sh) consumes the outputs.
"""

from __future__ import annotations

import base64
import io
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ASSET_DIR = Path(__file__).resolve().parent
FONT_CANDIDATES = [
    ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
    ("/System/Library/Fonts/Hiragino Sans GB.ttc", 0),
]
BRAND_TEXT = "新小蝶"
LIGHT_TEXT = (32, 41, 58, 255)
DARK_TEXT = (245, 247, 250, 255)


def load_character(path: Path) -> Image.Image:
    image = Image.open(path).convert("RGBA")
    bbox = image.getchannel("A").getbbox()
    if bbox is None:
        raise SystemExit("source artwork has no opaque pixels")
    return image.crop(bbox)


def rounded_background(size: int, radius: int) -> Image.Image:
    """Soft brand backdrop so the white character keeps contrast."""
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gradient = Image.new("RGBA", (size, size))
    top, bottom = (242, 248, 255), (214, 231, 255)
    pixels = gradient.load()
    for y in range(size):
        ratio = y / max(size - 1, 1)
        row = tuple(
            int(top[channel] + (bottom[channel] - top[channel]) * ratio)
            for channel in range(3)
        ) + (255,)
        for x in range(size):
            pixels[x, y] = row
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, size - 1, size - 1), radius=radius, fill=255
    )
    canvas.paste(gradient, (0, 0), mask)
    return canvas


def fit(image: Image.Image, max_w: int, max_h: int) -> Image.Image:
    scale = min(max_w / image.width, max_h / image.height)
    return image.resize(
        (max(1, round(image.width * scale)), max(1, round(image.height * scale))),
        Image.LANCZOS,
    )


def build_icon(character: Image.Image) -> Image.Image:
    size = 1024
    canvas = rounded_background(size, radius=192)
    # Leave breathing room: 84% of the tile, optically centred a touch high.
    art = fit(character, int(size * 0.80), int(size * 0.86))
    canvas.alpha_composite(
        art, ((size - art.width) // 2, (size - art.height) // 2 - 12)
    )
    return canvas


def svg_wrapper(png: Image.Image) -> str:
    """Wrap a PNG in an SVG document.

    The app loads `logo-light.svg` / `logo-dark.svg` by extension, and Tauri's
    asset protocol derives the MIME type from that extension — writing PNG
    bytes into a `.svg` path makes the header logo fail to render. Wrapping
    keeps the MIME honest with zero source changes.
    """
    buffer = io.BytesIO()
    png.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{png.width}" '
        f'height="{png.height}" viewBox="0 0 {png.width} {png.height}">'
        f'<image width="{png.width}" height="{png.height}" '
        f'href="data:image/png;base64,{encoded}"/></svg>\n'
    )


def build_favicon(icon: Image.Image) -> str:
    small = icon.resize((256, 256), Image.LANCZOS)
    buffer = io.BytesIO()
    small.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" '
        'viewBox="0 0 256 256">'
        f'<image width="256" height="256" href="data:image/png;base64,{encoded}"/>'
        "</svg>\n"
    )


def build_avatar(icon: Image.Image) -> Image.Image:
    """Keep the complete mascot visible instead of reducing it to a head crop."""
    return icon.resize((120, 120), Image.LANCZOS)


def build_animated_avatar(avatar: Image.Image) -> list[Image.Image]:
    """Create a gentle hover loop that remains legible in the 34px sidebar.

    Keep the artwork itself unchanged: each frame only rotates and translates
    the generated avatar. The inset prevents the antennae from clipping at the
    extremes of the loop.
    """
    size = 120
    frame_count = 32
    inset_avatar = fit(avatar.convert("RGBA"), 96, 96)
    frames: list[Image.Image] = []
    for index in range(frame_count):
        phase = math.tau * index / frame_count
        bob_y = round(7 * math.sin(phase))
        sway_x = round(2.5 * math.sin(phase + math.pi / 2))
        angle = 6 * math.sin(phase + math.pi / 2)
        posed = inset_avatar.rotate(
            angle,
            resample=Image.BICUBIC,
            expand=True,
        )
        frame = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        frame.alpha_composite(
            posed,
            (
                (size - posed.width) // 2 + sway_x,
                (size - posed.height) // 2 + bob_y,
            ),
        )
        frames.append(frame)
    return frames


def save_animated_avatar(avatar: Image.Image, path: Path) -> None:
    frames = build_animated_avatar(avatar)
    frames[0].save(
        path,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=60,
        loop=0,
        disposal=2,
        optimize=True,
    )


def head_crop(character: Image.Image) -> Image.Image:
    """Upper-body/head square: the only part legible at 18px in the header."""
    side = min(character.width, int(character.height * 0.58))
    left = (character.width - side) // 2
    return character.crop((left, 0, left + side, side))


def load_font(size: int) -> ImageFont.FreeTypeFont:
    for path, index in FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size, index=index)
    raise SystemExit("no CJK font found for the wordmark")


def build_wordmark(
    character: Image.Image, text_color: tuple[int, int, int, int]
) -> Image.Image:
    """Horizontal lockup: head badge + 新小蝶 wordmark, tightly cropped.

    The header renders this at 18px height (see index.module.less `.logoImg`),
    so the mark is a head close-up on a tinted rounded tile — the full-body
    character turns into an unreadable blob at that size — and the canvas is
    trimmed to its content instead of padding out to the upstream 770px width.
    """
    tile = 126
    canvas = Image.new("RGBA", (900, 132), (0, 0, 0, 0))
    badge = rounded_background(tile, radius=34)
    head = fit(head_crop(character), int(tile * 0.86), int(tile * 0.86))
    badge.alpha_composite(head, ((tile - head.width) // 2, (tile - head.height) // 2))
    canvas.alpha_composite(badge, (3, (132 - tile) // 2))

    draw = ImageDraw.Draw(canvas)
    font = load_font(96)
    text_x = 3 + tile + 20
    bbox = draw.textbbox((0, 0), BRAND_TEXT, font=font)
    text_y = (132 - (bbox[3] - bbox[1])) // 2 - bbox[1]
    draw.text((text_x, text_y), BRAND_TEXT, font=font, fill=text_color)

    content = canvas.getbbox()
    return canvas.crop((0, 0, content[2] + 4, 132))


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: generate_brand_assets.py <source.png>")
    source = Path(sys.argv[1]).expanduser().resolve()
    character = load_character(source)

    icon = build_icon(character)
    icon.save(ASSET_DIR / "brand-xinxiaodie.png")
    (ASSET_DIR / "brand-xinxiaodie-favicon.svg").write_text(
        build_favicon(icon), encoding="utf-8"
    )

    avatar = build_avatar(icon)
    avatar.save(ASSET_DIR / "brand-xinxiaodie-avatar.png")
    # The desktop sidebar renders this GIF directly, so preserve the animated
    # behaviour of the upstream mascot instead of shipping a static GIF shell.
    save_animated_avatar(
        avatar,
        ASSET_DIR / "brand-xinxiaodie-avatar.gif",
    )

    for theme, colour in (("light", LIGHT_TEXT), ("dark", DARK_TEXT)):
        wordmark = build_wordmark(character, colour)
        wordmark.save(ASSET_DIR / f"brand-xinxiaodie-logo-{theme}.png")
        (ASSET_DIR / f"brand-xinxiaodie-logo-{theme}.svg").write_text(
            svg_wrapper(wordmark), encoding="utf-8"
        )
    print("brand assets written to", ASSET_DIR)


if __name__ == "__main__":
    main()
