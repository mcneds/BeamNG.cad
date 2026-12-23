"""Compose a 16:9 video thumbnail from an actual gameplay frame, CAD render, headline and optional team logo."""
import argparse
from io import BytesIO
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps


WIDTH, HEIGHT = 1920, 1080


def load_frame(path, at):
    if at is None:
        with Image.open(path) as image:
            return ImageOps.exif_transpose(image).convert("RGB")
    if at < 0:
        raise ValueError("--at must be a nonnegative video timestamp in seconds")
    frame = subprocess.check_output([
        "ffmpeg", "-v", "error", "-ss", str(at), "-i", str(path), "-map", "0:v:0",
        "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-",
    ])
    if not frame:
        raise ValueError(f"No video frame at {at:g} s")
    with Image.open(BytesIO(frame)) as image:
        return image.convert("RGB")


def subject(path, key_left_edge):
    with Image.open(path) as src:
        image = ImageOps.exif_transpose(src).convert("RGBA")
    if key_left_edge:
        # Studio CAD views can have a vertical gradient. Sample background by row.
        rgb = np.asarray(image.convert("RGB"), dtype=float)
        background = np.median(rgb[:, :14], axis=1)[:, None, :]
        difference = np.max(np.abs(rgb - background), axis=2)
        key = np.clip((difference - 4) * 255 / 16, 0, 255)
        alpha = np.minimum(key, np.asarray(image.getchannel("A")))
        image.putalpha(Image.fromarray(alpha.astype(np.uint8)))
    box = image.getchannel("A").getbbox()
    if not box:
        raise ValueError(f"No visible pixels in {path}")
    return image.crop(box)


def fitted_font(path, size, text, max_width, condensed=False):
    while size > 0:
        font = ImageFont.truetype(str(path), size)
        if condensed:
            try:
                axes = font.get_variation_axes()
                values = {b"Weight": 700, b"Width": 88}
                font.set_variation_by_axes([
                    max(a["minimum"], min(a["maximum"], values.get(a["name"], a["default"])))
                    for a in axes
                ])
            except OSError:
                pass  # Static typeface.
        if font.getlength(text) <= max_width:
            return font
        size -= 1
    raise ValueError("Headline does not fit the panel")


def compose(args):
    yy, xx = np.ogrid[:HEIGHT, :WIDTH]
    glow = np.exp(-((xx - 485) / 840) ** 2 - ((yy - 715) / 630) ** 2)
    background = [10, 25, 29] + glow[:, :, None] * np.array([17, 26, 26])
    poster = Image.fromarray(background.astype(np.uint8))
    cad = subject(args.cad, args.key_left_edge)
    cad.thumbnail((885, 580), Image.Resampling.LANCZOS)
    poster.paste(cad, (88, 1032 - cad.height), cad)

    frame = ImageEnhance.Contrast(load_frame(args.footage, args.at)).enhance(1.11)
    scale = args.zoom * max(HEIGHT / frame.height, (WIDTH - 933) / frame.width)
    # Constrain the crop to real footage across the entire diagonal panel.
    fx = np.clip(round(args.focus[0] * frame.width) - 1460 / scale,
                 -933 / scale, frame.width - WIDTH / scale)
    fy = np.clip(round(args.focus[1] * frame.height) - 620 / scale,
                 0, frame.height - HEIGHT / scale)
    shot = frame.transform(poster.size, Image.Transform.AFFINE,
                           (1 / scale, 0, fx, 0, 1 / scale, fy), Image.Resampling.BICUBIC)
    edge = np.uint8(np.clip(xx - (1148 - 215 * yy / HEIGHT), 0, 1) * 255)
    poster.paste(shot, (0, 0), Image.fromarray(edge))
    draw = ImageDraw.Draw(poster)
    draw.line((1148, 0, 933, HEIGHT), fill="#e9bf78", width=5)
    brand_x = 80
    if args.logo:
        logo = subject(args.logo, False)
        logo.thumbnail((87, 87), Image.Resampling.LANCZOS)
        poster.paste(logo, (80, 56), logo)
        brand_x = 190
    if args.team:
        brand_end = 685 if args.partner_logo else 960
        brand = fitted_font(args.team_font, 47, args.team, brand_end - brand_x)
        draw.text((brand_x, 75), args.team, font=brand, fill="#ecf4ef", anchor="lt")
        brand_x += round(brand.getlength(args.team)) + 42
    if args.partner_logo:
        partner = subject(args.partner_logo, False)
        partner.thumbnail((320, 70), Image.Resampling.LANCZOS)
        if args.team or args.logo:
            draw.line((brand_x, 76, brand_x, 122), fill="#69807f", width=2)
            brand_x += 32
        poster.paste(partner, (brand_x, 99 - partner.height // 2), partner)
    for line, pos, size, width, color in [
        (args.title[0], (73, 187), 115, 990, "#edf5ef"),
        (args.title[1], (72, 312), 142, 960, "#ffc075"),
    ]:
        font = fitted_font(args.font, size, line, width, condensed=True)
        draw.text(pos, line, font=font, fill=color, anchor="lt")
    return poster


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cad", type=Path, help="CAD render, optionally transparent")
    p.add_argument("footage", type=Path, help="Still image, or video when --at is given")
    p.add_argument("output", type=Path, help="New .jpg or .png thumbnail")
    p.add_argument("--at", type=float, help="Select a video frame at this many seconds")
    p.add_argument("--title", nargs=2, required=True, metavar=("LINE1", "LINE2"))
    p.add_argument("--team")
    p.add_argument("--logo", type=Path)
    p.add_argument("--partner-logo", type=Path, help="Additional wordmark beside the team in the header")
    p.add_argument("--key-left-edge", action="store_true", help="Key a clean CAD studio background sampled along its left edge")
    p.add_argument("--focus", type=float, nargs=2, default=(.5, .5), metavar=("X", "Y"),
                   help="Normalized position of the subject in the source footage")
    p.add_argument("--zoom", type=float, default=1, help="Magnification above a panel-filling crop")
    p.add_argument("--font", default="bahnschrift.ttf")
    p.add_argument("--team-font", default="segoeuib.ttf")
    args = p.parse_args()
    formats = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG"}
    fmt = formats.get(args.output.suffix.lower())
    if not fmt or not np.isfinite(args.zoom) or args.zoom < 1 or not all(0 <= v <= 1 for v in args.focus):
        p.error("Use .jpg or .png, zoom >= 1 and focus coordinates between 0 and 1.")
    result = compose(args)
    encoded = BytesIO()
    result.save(encoded, format=fmt, **({"quality": 94, "subsampling": 0, "optimize": True} if fmt == "JPEG" else {}))
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("xb") as dest:
        dest.write(encoded.getvalue())

