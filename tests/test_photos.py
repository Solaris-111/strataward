"""照片上传回归：只使用合成图片和临时 SQLite。"""
import io
import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi import HTTPException, UploadFile
from PIL import Image, TiffImagePlugin

from demo import db, storage
from demo.exif import GPS_IFD
from demo.routers.photos import upload_photo


def picture(fmt="PNG", size=(32, 20), gps=None):
    buf = io.BytesIO()
    options = {}
    if gps is not None:
        exif = Image.Exif()
        exif[GPS_IFD] = gps
        options["exif"] = exif.tobytes()
    with Image.new("L", size) as image:
        image.save(buf, fmt, **options)
    return buf.getvalue()


class PhotoTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        folder = stack.enter_context(TemporaryDirectory())
        stack.enter_context(patch.object(db, "DB_PATH", Path(folder) / "test.db"))
        stack.enter_context(patch.object(db, "INDEX", {}))
        # demo.app 在导入时初始化数据库；必须先隔离数据库和内存索引。
        from demo.app import get_state

        storage.initialize_storage()
        self.get_state = get_state

    async def upload(self, data):
        file = UploadFile(io.BytesIO(data), filename="folder/photo.jpg")
        response = await upload_photo(file)
        self.assertEqual(response["label"], "示例数据非真实实测")
        return response["photo"]

    async def reject(self, data, status):
        before = self.get_state()["photos"]
        with self.assertRaises(HTTPException) as error:
            await self.upload(data)
        self.assertEqual(error.exception.status_code, status)
        self.assertEqual(self.get_state()["photos"], before)
        return error.exception.detail

    async def test_formats_and_persistence(self):
        r = TiffImagePlugin.IFDRational
        gps = {1: "S", 2: (r(34), r(15), r(0)), 3: "W", 4: (r(110), r(7), r(12))}
        photos = []
        for fmt in ("JPEG", "PNG", "WEBP", "TIFF"):
            with self.subTest(fmt=fmt):
                photo = await self.upload(picture(fmt, gps=gps))
                self.assertEqual(photo["name"], "photo.jpg")
                self.assertEqual((photo["width"], photo["height"]), (32, 20))
                self.assertEqual(photo["gps"], {"lat": -34.25, "lon": -110.12})
                self.assertEqual(photo["gps_status"], "已提取 GPS")
                photos.append(photo)
        photos.append(await self.upload(picture()))
        self.assertIsNone(photos[-1]["gps"])
        self.assertEqual(photos[-1]["gps_status"], "无可用 GPS，待补录")
        storage.initialize_storage()
        self.assertEqual(self.get_state()["photos"], photos)

    async def test_invalid_gps_is_not_an_upload_error(self):
        jpeg = picture("JPEG")
        valid = {1: b"N", 2: (90, 0, 0), 3: "E", 4: (180, 0, 0)}
        with patch.object(Image.Exif, "get_ifd", return_value=valid):
            self.assertEqual((await self.upload(jpeg))["gps"], {"lat": 90, "lon": 180})
        for bad in (
            {1: b"N\xff"}, {1: "E"}, {3: "S"}, {2: "123"}, {2: (1, 2)},
            {2: (1, 2, 3, 4)}, {2: (1, 60, 0)}, {4: (0, 0, 60)}, {2: (-1, 0, 0)},
            {2: (90, 0, 1)}, {4: (180, 1, 0)}, {2: (0, float("nan"), 0)},
            {4: (0, 0, float("inf"))}, {2: (1, "2", 3)},
        ):
            with self.subTest(bad=bad), patch.object(Image.Exif, "get_ifd", return_value=valid | bad):
                photo = await self.upload(jpeg)
                self.assertIsNone(photo["gps"])
                self.assertEqual(photo["gps_status"], "无可用 GPS，待补录")
        with patch.object(Image.Exif, "get_ifd", side_effect=IndexError):
            self.assertIsNone((await self.upload(jpeg))["gps"])

    async def test_bad_format_and_corruption(self):
        for data in (b"", b"not a photo", picture("GIF")):
            await self.reject(data, 400)
        for fmt in ("JPEG", "PNG", "TIFF", "WEBP"):
            with self.subTest(fmt=fmt):
                await self.reject(picture(fmt)[:-1], 400)
        png = picture()
        # 翻转 IDAT 的 CRC；像素仍可解码，但文件校验必须失败。
        await self.reject(png[:-13] + bytes([png[-13] ^ 1]) + png[-12:], 400)

    async def test_byte_and_pixel_limits(self):
        data = picture().ljust(12 * 1024 * 1024, b"\0")
        await self.upload(data)
        await self.reject(data + b"\0", 413)
        with patch.object(Image, "MAX_IMAGE_PIXELS", None):
            await self.upload(picture(size=(6000, 4000)))
            await self.reject(picture(size=(6001, 4000)), 400)

    async def test_capacity(self):
        with db.database(write=True) as conn:
            conn.executemany("INSERT INTO photos (id) VALUES (?)", [(str(i),) for i in range(99)])
        await self.upload(picture())
        self.assertEqual(len(self.get_state()["photos"]), 100)
        self.assertNotIn("重启", await self.reject(picture(), 409))
