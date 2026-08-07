"""توليد أيقونات التطبيق (PNG) بدون مكتبات خارجية — تعمل مع PWA والويندوز."""
import os, struct, zlib
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / 'app' / 'static'

NAVY = (19, 28, 51, 255)
ORANGE = (249, 115, 22, 255)
ORANGE_D = (234, 88, 12, 255)
WHITE = (255, 255, 255, 255)


def make_png(size):
    rows = []
    # نصف قطر الزوايا المستديرة
    radius = size * 0.22
    # دائرة "هدَف": خلفية برتقالية + دائرة بيضاء + دائرة برتقالية
    bg = ORANGE
    for y in range(size):
        row = bytearray()
        row.append(0)  # مرشح بلا
        for x in range(size):
            # زوايا مستديرة: خارج الدائرة المحيطة بالركن -> شفاف
            corner = False
            for cx, cy in [(0, 0), (size, 0), (0, size), (size, size)]:
                dx, dy = x - cx, y - cy
                if abs(dx) < radius and abs(dy) < radius and dx * dx + dy * dy > radius * radius:
                    corner = True
                    break
            if corner:
                row += bytes((0, 0, 0, 0))
                continue
            px = bg
            cx = cy = size / 2
            dist = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            r_outer = size * 0.30
            r_inner = size * 0.20
            if dist < r_outer:
                px = WHITE
            if dist < r_inner:
                px = ORANGE_D
            row += bytes(px)
        rows.append(bytes(row))

    raw = b''.join(rows)

    def chunk(tag, data):
        c = tag + data
        return struct.pack('>I', len(data)) + c + struct.pack('>I', zlib.crc32(c) & 0xffffffff)

    ihdr = struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0)
    png = (b'\x89PNG\r\n\x1a\n'
           + chunk(b'IHDR', ihdr)
           + chunk(b'IDAT', zlib.compress(raw, 9))
           + chunk(b'IEND', b''))
    return png


def make_ico():
    """يقسم ملف ICO متعدد الأحجام (PNG داخلي) يدعمه ويندوز وفيستا وما بعده."""
    sizes = [16, 32, 48, 64, 128, 256]
    images = [make_png(s) for s in sizes]
    header = struct.pack('<HHH', 0, 1, len(images))
    entries = b''
    offset = 6 + 16 * len(images)
    for s, png in zip(sizes, images):
        w = 0 if s >= 256 else s
        h = 0 if s >= 256 else s
        entries += struct.pack('<BBBBHHII', w, h, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
    return header + entries + b''.join(images)


for s in (192, 512):
    path = Path(STATIC) / f'icon-{s}.png'
    with open(path, 'wb') as f:
        f.write(make_png(s))
    print('written', path, os.path.getsize(path), 'bytes')

ico_path = Path(__file__).resolve().parent.parent / 'app.ico'
with open(ico_path, 'wb') as f:
    f.write(make_ico())
print('written', ico_path, os.path.getsize(ico_path), 'bytes')
