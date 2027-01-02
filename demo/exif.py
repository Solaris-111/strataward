"""EXIF 照片元数据解析。后端1 负责。"""
from __future__ import annotations

import io
import math
import warnings

from fastapi import HTTPException
from PIL import Image

GPS_IFD = 0x8825
Image.MAX_IMAGE_PIXELS = 24_000_000


def exif_coordinate(values, ref, refs, maximum):
    if isinstance(ref, bytes):
        ref = ref.decode("ascii", errors="ignore")
    ref = str(ref).strip("\x00 ").upper()
    if ref not in refs:
        raise ValueError("Invalid hemisphere")
    degree, minute, second = map(float, values)
    if not (0 <= degree <= maximum and 0 <= minute < 60 and 0 <= second < 60):
        raise ValueError("Invalid DMS")
    value = degree + minute / 60 + second / 3600
    if not math.isfinite(value) or value > maximum:
        raise ValueError("Invalid coordinate")
    return round(-value if ref in ("S", "W") else value, 7)


def photo_metadata(data):
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        # verify() 会消耗并关闭底层文件：先校验完整性，再重新打开读取尺寸与 EXIF。
        # 注意 PNG 的 getexif() 也会提前关闭 fp，导致随后 verify() 抛 RuntimeError。
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP", "TIFF"}:
                raise HTTPException(400, "照片仅支持 JPEG、PNG、WebP、TIFF")
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            width, height = image.size
            gps = None
            try:
                tags = image.getexif().get_ifd(GPS_IFD)
                gps = {
                    "lat": exif_coordinate(tags[2], tags[1], ("N", "S"), 90),
                    "lon": exif_coordinate(tags[4], tags[3], ("E", "W"), 180),
                }
            except (KeyError, ValueError, TypeError, ZeroDivisionError, OSError, OverflowError):
                pass
            return width, height, gps
