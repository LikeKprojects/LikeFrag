"""Генератор иконки LikeFrag без сторонних зависимостей: PNG + ICO."""

from __future__ import annotations

import math
import os
import struct
import zlib
from typing import List, Sequence, Tuple

MASTER = 1024
OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "likefrag", "assets")

BG_TOP = (0x1A, 0x21, 0x38)
BG_BOTTOM = (0x0D, 0x12, 0x22)
RING = (0x2C, 0x38, 0x5C)
BOLT = (0x8E, 0xF1, 0x7A)
BOLT_DARK = (0x5A, 0xC4, 0x5A)

BOLT_POINTS: Sequence[Tuple[float, float]] = (
    (0.575, 0.055),
    (0.245, 0.565),
    (0.452, 0.565),
    (0.372, 0.945),
    (0.762, 0.435),
    (0.545, 0.435),
    (0.640, 0.055),
)


def _rounded_rect_row(y: float, size: float, radius: float, margin: float) -> Tuple[float, float]:
    left = margin
    right = size - margin
    top = margin
    bottom = size - margin
    if y < top or y > bottom:
        return size, -1
    if y < top + radius:
        dy = (top + radius) - y
        dx = math.sqrt(max(0.0, radius * radius - dy * dy))
        return left + radius - dx, right - radius + dx
    if y > bottom - radius:
        dy = y - (bottom - radius)
        dx = math.sqrt(max(0.0, radius * radius - dy * dy))
        return left + radius - dx, right - radius + dx
    return left, right


def _poly_scanline(points: Sequence[Tuple[float, float]], y: float, size: float) -> List[float]:
    xs: List[float] = []
    n = len(points)
    for i in range(n):
        x1, y1 = points[i][0] * size, points[i][1] * size
        x2, y2 = points[(i + 1) % n][0] * size, points[(i + 1) % n][1] * size
        if (y1 <= y < y2) or (y2 <= y < y1):
            t = (y - y1) / (y2 - y1)
            xs.append(x1 + t * (x2 - x1))
    xs.sort()
    return xs


def render_master() -> bytearray:
    size = MASTER
    radius = size * 0.215
    margin = size * 0.035
    buf = bytearray(size * size * 4)
    for y in range(size):
        # фон с градиентом и скруглением
        x1, x2 = _rounded_rect_row(y + 0.5, size, radius, margin)
        t = y / (size - 1)
        r = int(BG_TOP[0] + (BG_BOTTOM[0] - BG_TOP[0]) * t)
        g = int(BG_TOP[1] + (BG_BOTTOM[1] - BG_TOP[1]) * t)
        b = int(BG_TOP[2] + (BG_BOTTOM[2] - BG_TOP[2]) * t)
        y0, y1 = max(0, int(x1)), min(size, int(math.ceil(x2)))
        for x in range(y0, y1):
            i = (y * size + x) * 4
            buf[i] = r
            buf[i + 1] = g
            buf[i + 2] = b
            buf[i + 3] = 255
        # тонкая внутренняя рамка
        for edge in (0.012, 0.0):
            bx1, bx2 = _rounded_rect_row(y + 0.5, size, radius * (1 - edge), margin + size * edge)
            for x in (int(bx1), int(bx2) - 1):
                if 0 <= x < size:
                    i = (y * size + x) * 4
                    buf[i], buf[i + 1], buf[i + 2], buf[i + 3] = *RING, 255

    # молния: заливка построчно
    for y in range(size):
        xs = _poly_scanline(BOLT_POINTS, y + 0.5, size)
        for k in range(0, len(xs) - 1, 2):
            xa, xb = int(xs[k]), int(math.ceil(xs[k + 1]))
            for x in range(max(0, xa), min(size, xb)):
                i = (y * size + x) * 4
                # лёгкий вертикальный оттенок молнии
                shade = 0.0 + 0.35 * (x / size)
                col = tuple(int(BOLT[c] + (BOLT_DARK[c] - BOLT[c]) * shade) for c in range(3))
                buf[i], buf[i + 1], buf[i + 2], buf[i + 3] = col[0], col[1], col[2], 255
    return buf


def downsample(buf: bytearray, size: int, factor: int) -> bytes:
    out = bytearray(size * size * 4)
    area = factor * factor
    for y in range(size):
        for x in range(size):
            r = g = b = a = 0
            for dy in range(factor):
                for dx in range(factor):
                    i = (((y * factor + dy) * MASTER) + (x * factor + dx)) * 4
                    r += buf[i]
                    g += buf[i + 1]
                    b += buf[i + 2]
                    a += buf[i + 3]
            o = (y * size + x) * 4
            out[o] = r // area
            out[o + 1] = g // area
            out[o + 2] = b // area
            out[o + 3] = a // area
    return bytes(out)


def png_bytes(rgba: bytes, size: int) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = bytearray()
    for y in range(size):
        raw.append(0)
        raw += rgba[y * size * 4:(y + 1) * size * 4]
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def dib_bytes(rgba: bytes, size: int) -> bytes:
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, size * size * 4, 0, 0, 0, 0)
    rows = []
    for y in range(size - 1, -1, -1):
        row = rgba[y * size * 4:(y + 1) * size * 4]
        fixed = bytearray()
        for x in range(size):
            r, g, b, a = row[x * 4:x * 4 + 4]
            fixed += bytes((b, g, r, a))
        rows.append(bytes(fixed))
    mask_row = (size + 31) // 32 * 4
    mask = b"\x00" * (mask_row * size)
    return header + b"".join(rows) + mask


def ico_bytes(images: List[Tuple[int, bytes]], sizes: List[int]) -> bytes:
    count = len(images)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    entries = b""
    data = b""
    for (size, dib), _ in zip(images, sizes):
        entries += struct.pack("<BBBBHHII", size if size < 256 else 0, size if size < 256 else 0,
                               0, 0, 1, 32, len(dib), offset + len(data))
        data += dib
    return header + entries + data


def resize(buf: bytearray, size: int) -> bytes:
    """Усреднение по блокам мастер-изображения в произвольный размер (для PWA)."""
    out = bytearray(size * size * 4)
    for y in range(size):
        y0 = y * MASTER // size
        y1 = max(y0 + 1, (y + 1) * MASTER // size)
        for x in range(size):
            x0 = x * MASTER // size
            x1 = max(x0 + 1, (x + 1) * MASTER // size)
            r = g = b = a = 0
            count = 0
            for sy in range(y0, y1):
                base = sy * MASTER
                for sx in range(x0, x1):
                    i = (base + sx) * 4
                    r += buf[i]
                    g += buf[i + 1]
                    b += buf[i + 2]
                    a += buf[i + 3]
                    count += 1
            o = (y * size + x) * 4
            out[o] = r // count
            out[o + 1] = g // count
            out[o + 2] = b // count
            out[o + 3] = a // count
    return bytes(out)


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    master = render_master()
    sizes = [256, 128, 64, 48, 32, 16]
    images: List[Tuple[int, bytes]] = []
    png256 = None
    for size in sizes:
        rgba = downsample(master, size, MASTER // size)
        images.append((size, dib_bytes(rgba, size)))
        if size == 256:
            png256 = png_bytes(rgba, size)
    ico = ico_bytes(images, sizes)
    ico_path = os.path.join(OUT_DIR, "likefrag.ico")
    png_path = os.path.join(OUT_DIR, "likefrag.png")
    with open(ico_path, "wb") as fh:
        fh.write(ico)
    with open(png_path, "wb") as fh:
        fh.write(png256 or b"")

    for pwa_size in (192, 512):
        path = os.path.join(OUT_DIR, f"icon-{pwa_size}.png")
        with open(path, "wb") as fh:
            fh.write(png_bytes(resize(master, pwa_size), pwa_size))

    print(f"готово: {ico_path} ({len(ico)} байт), {png_path}, icon-192.png, icon-512.png")


if __name__ == "__main__":
    main()
