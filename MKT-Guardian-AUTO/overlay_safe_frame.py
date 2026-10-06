"""Enquadra o personagem fora da faixa da headline e dos cards."""

from __future__ import annotations

from PIL import Image, ImageFilter, ImageEnhance


def cover_resize(image: Image.Image, width: int, height: int) -> Image.Image:
    """Preenche o canvas sem distorcer, cortando o excesso."""
    src = image.convert("RGB")
    scale = max(width / src.width, height / src.height)
    new_size = (max(1, int(src.width * scale)), max(1, int(src.height * scale)))
    fitted = src.resize(new_size, Image.Resampling.LANCZOS)
    left = max(0, (fitted.width - width) // 2)
    top = max(0, (fitted.height - height) // 2)
    return fitted.crop((left, top, left + width, top + height))


def estimate_face_box(image: Image.Image) -> tuple[int, int, int, int] | None:
    """Aproxima o rosto por densidade de pele no terço superior."""
    rgb = image.convert("RGB")
    sample_w = 96
    sample_h = max(1, int(sample_w * rgb.height / rgb.width))
    small = rgb.resize((sample_w, sample_h), Image.Resampling.BILINEAR)
    pixels = small.load()
    counts = [0] * sample_h
    cols = [0] * sample_w
    limit_y = int(sample_h * 0.78)
    for y in range(limit_y):
        for x in range(sample_w):
            red, green, blue = pixels[x, y]
            if (
                red > 95
                and green > 40
                and blue > 20
                and red > green
                and red > blue
                and abs(red - green) > 12
            ):
                counts[y] += 1
                cols[x] += 1
    threshold = max(6, int(sample_w * 0.10))
    runs: list[tuple[int, int]] = []
    start = None
    for y, count in enumerate(counts):
        if count >= threshold:
            if start is None:
                start = y
        elif start is not None:
            runs.append((start, y))
            start = None
    if start is not None:
        runs.append((start, limit_y))
    upper_runs = [run for run in runs if run[0] <= int(sample_h * 0.55) and run[1] - run[0] >= 3]
    if not upper_runs:
        return None
    y0, y1 = min(upper_runs, key=lambda item: item[0])
    y1 = min(y1, y0 + max(6, int(sample_h * 0.28)))
    useful_cols = [x for x, count in enumerate(cols) if count >= max(3, (y1 - y0) // 6)]
    if not useful_cols:
        return None
    x0, x1 = useful_cols[0], useful_cols[-1] + 1
    scale_x = rgb.width / sample_w
    scale_y = rgb.height / sample_h
    return (
        int(x0 * scale_x),
        int(y0 * scale_y),
        int(x1 * scale_x),
        int(y1 * scale_y),
    )


def _fill_band(canvas: Image.Image, source: Image.Image, band: int) -> None:
    if band <= 0:
        return
    strip = source.crop((0, 0, source.width, min(source.height, max(band * 2, 8))))
    strip = strip.resize((canvas.width, band), Image.Resampling.LANCZOS)
    strip = strip.filter(ImageFilter.GaussianBlur(radius=16))
    strip = ImageEnhance.Brightness(strip).enhance(0.42)
    canvas.paste(strip, (0, 0))


def reframe_subject_for_overlay(
    image: Image.Image,
    width: int,
    height: int,
    headline_band: float = 0.22,
    card_top: float = 0.66,
) -> Image.Image:
    """Coloca rosto e celular na faixa central, abaixo da headline e acima dos cards."""
    covered = cover_resize(image, width, height)
    face = estimate_face_box(covered)
    band_px = int(height * headline_band)
    safe_top = band_px + max(8, int(height * 0.02))
    safe_bottom = int(height * card_top) - max(8, int(height * 0.02))
    if safe_bottom - safe_top < int(height * 0.28):
        safe_bottom = min(height, safe_top + int(height * 0.32))

    if face:
        face_top = face[1]
        shift = max(0, safe_top - face_top)
    else:
        shift = int(height * 0.10)

    if abs(shift) < 4:
        return covered

    canvas = _backdrop(covered, width, height)
    _fill_band(canvas, covered, max(band_px, shift, 0))
    canvas.paste(covered, (0, shift))
    return canvas


def _backdrop(source: Image.Image, width: int, height: int) -> Image.Image:
    blurred = source.filter(ImageFilter.GaussianBlur(radius=32))
    blurred = ImageEnhance.Brightness(blurred).enhance(0.38)
    return blurred.resize((width, height), Image.Resampling.LANCZOS)


def headline_band_from_template(template: dict | None) -> float:
    template = template or {}
    return float(template.get("headline_band", 0.22))


def card_top_from_template(template: dict | None) -> float:
    template = template or {}
    regions = template.get("card_regions") or ((0.04, 0.665, 0.96, 0.755),)
    return float(regions[0][1])
