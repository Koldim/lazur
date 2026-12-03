#!/usr/bin/env python3
"""Generate minimal LAZUR app icons."""

import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "overlay" / "src-tauri" / "icons"
ROOT.mkdir(parents=True, exist_ok=True)


def png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def write_png(path: Path, size: int, rgb: tuple[int, int, int]) -> None:
    r, g, b = rgb
    raw = b""
    for y in range(size):
        raw += b"\x00"
        for x in range(size):
            cx, cy = x - size // 2, y - size // 2
            dist = (cx * cx + cy * cy) ** 0.5
            if dist < size * 0.38:
                raw += bytes([r, g, b, 255])
            elif dist < size * 0.42:
                raw += bytes([30, 45, 65, 255])
            else:
                raw += bytes([12, 18, 28, 0])
    compressed = zlib.compress(raw, 9)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    data = (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", ihdr)
        + png_chunk(b"IDAT", compressed)
        + png_chunk(b"IEND", b"")
    )
    path.write_bytes(data)


write_png(ROOT / "32x32.png", 32, (61, 184, 232))
write_png(ROOT / "128x128.png", 128, (61, 184, 232))
write_png(ROOT / "128x128@2x.png", 256, (61, 184, 232))
write_png(ROOT / "icon.png", 512, (61, 184, 232))

# icns via iconutil on macOS
import subprocess
import shutil
import tempfile

iconset = Path(tempfile.mkdtemp()) / "icon.iconset"
iconset.mkdir()
for s, name in [(16, "16x16"), (32, "32x32"), (64, "32x32@2x"), (128, "128x128"), (256, "128x128@2x"), (512, "256x256@2x")]:
    write_png(iconset / f"icon_{name}.png", s, (61, 184, 232))

icns_out = ROOT / "icon.icns"
if shutil.which("iconutil"):
    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(icns_out)], check=True)
    print(f"Created {icns_out}")
else:
    shutil.copy(ROOT / "128x128.png", icns_out)
    print("iconutil not found, copied PNG as icns placeholder")

shutil.copy(ROOT / "128x128.png", ROOT / "icon.ico")
print("Icons generated in", ROOT)
