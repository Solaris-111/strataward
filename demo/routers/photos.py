"""照片野簿：照片上传。后端1 负责。"""
from __future__ import annotations

import io
import struct
from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image, TiffImagePlugin

from .. import storage, utils
from ..exif import GPS_IFD, photo_metadata

router = APIRouter()


@router.post("/api/photos")
async def upload_photo(file: UploadFile = File(...)):
    name = utils.clean_name(file.filename, "photo")
    data = await utils.read_upload(file, 12 * utils.MB)
    try:
        width, height, gps = photo_metadata(data)
    except (
        OSError, SyntaxError, ValueError, TypeError, EOFError,
        ArithmeticError, LookupError, struct.error,
        Image.DecompressionBombError, Image.DecompressionBombWarning,
    ) as exc:
        raise HTTPException(400, "无法读取照片，文件可能损坏或像素过大") from exc

    photo = {
        "id": uuid4().hex,
        "name": name,
        "width": width,
        "height": height,
        "gps": gps,
        "gps_status": "已提取 GPS" if gps else "无可用 GPS，待补录",
    }
    storage.append_limited("photos", photo, 100)
    return utils.result(photo=photo)


@router.get("/samples/sample.jpg", include_in_schema=False)
def sample_photo():
    from PIL import ImageDraw

    image = Image.new("RGB", (640, 360), "#34495e")
    draw = ImageDraw.Draw(image)
    draw.rectangle((28, 28, 612, 332), outline="white", width=3)
    draw.text((48, 72), "StrataWard / SYNTHETIC DEMO IMAGE", fill="white")
    draw.text((48, 104), "NOT FIELD DATA / S-01", fill="white")
    rational = TiffImagePlugin.IFDRational
    exif = Image.Exif()
    exif[270] = "Synthetic demo image; not field data."
    exif[GPS_IFD] = {
        1: "N",
        2: (rational(34), rational(15), rational(0)),
        3: "E",
        4: (rational(110), rational(7), rational(12)),
    }
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    return Response(buffer.getvalue(), media_type="image/jpeg")
