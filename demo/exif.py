"""EXIF 照片元数据解析。后端1 负责。"""
from __future__ import annotations

import io
import math
import warnings
from numbers import Real

from fastapi import HTTPException
from PIL import Image

GPS_IFD = 0x8825
MAX_PHOTO_PIXELS = 24_000_000


def exif_coordinate(values, ref, refs, maximum):
    if isinstance(ref, bytes):
        ref = ref.decode("ascii")
    if not isinstance(ref, str) or not ref.isascii():
        raise ValueError("Invalid hemisphere")
    ref = ref.strip("\x00 ").upper()
    if ref not in refs:
        raise ValueError("Invalid hemisphere")
    if not isinstance(values, (tuple, list)) or len(values) != 3:
        raise ValueError("Invalid DMS")
    if any(not isinstance(v, Real) or isinstance(v, bool) for v in values):
        raise ValueError("Invalid DMS")
    degree, minute, second = map(float, values)
    if not (0 <= degree <= maximum and 0 <= minute < 60 and 0 <= second < 60):
        raise ValueError("Invalid DMS")
    value = degree + minute / 60 + second / 3600
    if not math.isfinite(value) or value > maximum:
        raise ValueError("Invalid coordinate")
    return round(-value if ref in ("S", "W") else value, 7)


def _read_gps(image):
    try:
        tags = image.getexif().get_ifd(GPS_IFD)
        return {
            "lat": exif_coordinate(tags[2], tags[1], ("N", "S"), 90),
            "lon": exif_coordinate(tags[4], tags[3], ("E", "W"), 180),
        }
    except Exception:
        # 各格式的 EXIF 解析异常不统一；只放弃 GPS，像素解码仍必须通过。
        return None


def photo_metadata(data):
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        # 先检查格式、尺寸与完整性，再重新打开读取 EXIF 和解码像素。
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP", "TIFF"}:
                raise HTTPException(400, "照片仅支持 JPEG、PNG、WebP、TIFF")
            width, height = image.size
            if width * height > MAX_PHOTO_PIXELS:
                raise ValueError("Too many pixels")
            image.verify()
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            # Pillow verify 校验 PNG 数据块；再确认 IEND 之后没有被截断的 CRC。
            stream = io.BytesIO(data)
            with Image.open(stream) as check:
                check.verify()
                if stream.read(4) != b"\xae\x42\x60\x82":
                    raise ValueError("Invalid PNG end chunk")
        with Image.open(io.BytesIO(data)) as image:
            gps = _read_gps(image)
            image.load()  # verify 不一定解码所有像素；拒绝 JPEG/TIFF 等截断像素数据。
            return width, height, gps
