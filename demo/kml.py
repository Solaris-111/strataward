"""KML/KMZ 奥维导入解析。后端2 负责。"""
from __future__ import annotations

import io
import math
import re
import zipfile
from xml.etree import ElementTree as ET

from fastapi import HTTPException

from .utils import KML_LIMIT, clean_name

SAMPLE_KML = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>示例数据非真实实测</name>
    <Placemark>
      <name>示例路线 T-01</name>
      <LineString>
        <coordinates>110.1200,34.2500,100 110.1205,34.2503,103 110.1210,34.2507,105</coordinates>
      </LineString>
    </Placemark>
    <Placemark>
      <name>示例站点 S-01</name>
      <Point><coordinates>110.1200,34.2500,100</coordinates></Point>
    </Placemark>
    <Placemark>
      <name>示例站点 S-02</name>
      <Point><coordinates>110.1210,34.2507,105</coordinates></Point>
    </Placemark>
  </Document>
</kml>
"""


def unpack_kml(data, name):
    if name.lower().endswith(".kml"):
        if len(data) > KML_LIMIT:
            raise HTTPException(413, "KML 最大为 2 MiB")
        return data, name
    if not name.lower().endswith(".kmz"):
        raise HTTPException(400, "请选择 .kml 或 .kmz 文件")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            candidates = [
                item for item in archive.infolist()
                if not item.is_dir() and item.filename.lower().endswith(".kml")
            ]
            if not candidates:
                raise HTTPException(400, "KMZ 内没有 KML")
            entry = next(
                (item for item in candidates if item.filename.lower() == "doc.kml"),
                candidates[0],
            )
            if entry.file_size > KML_LIMIT:
                raise HTTPException(413, "KMZ 内的 KML 最大为 2 MiB")
            # 仅在内存中读取选定条目，不解压到文件系统。
            with archive.open(entry) as stream:
                xml = stream.read(KML_LIMIT + 1)
            if len(xml) > KML_LIMIT:
                raise HTTPException(413, "KMZ 内的 KML 最大为 2 MiB")
            return xml, clean_name(entry.filename, "doc.kml")
    except (
        zipfile.BadZipFile, RuntimeError, OSError, NotImplementedError,
        EOFError, ValueError,
    ) as exc:
        raise HTTPException(400, "无法读取 KMZ，文件可能损坏或使用了不支持的压缩方式") from exc


def local_name(element):
    return element.tag.rsplit("}", 1)[-1]


def child_text(element, tag):
    return next(((child.text or "") for child in element if local_name(child) == tag), "")


def coordinate(fields):
    if len(fields) not in (2, 3):
        return None
    try:
        lon, lat = map(float, fields[:2])
        alt = float(fields[2]) if len(fields) == 3 else None
    except ValueError:
        return None
    if not (
        -180 <= lon <= 180 and -90 <= lat <= 90
        and (alt is None or math.isfinite(alt))
    ):
        return None
    return {"lon": lon, "lat": lat, "alt": alt}


def parse_route(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(400, "请将 KML 导出为 UTF-8 编码") from exc
    if "\x00" in text or re.search(r"<!\s*(DOCTYPE|ENTITY)\b", text, re.I):
        raise HTTPException(400, "KML 不能包含 DTD 或实体声明")
    try:
        root = ET.fromstring(text)
    except (ET.ParseError, ValueError) as exc:
        raise HTTPException(400, "KML XML 格式不正确") from exc
    if local_name(root) != "kml":
        raise HTTPException(400, "XML 根元素不是 kml")

    tracks, stations = [], []
    invalid = 0
    total_track_points = 0
    for mark in root.iter():
        if local_name(mark) != "Placemark":
            continue
        title = child_text(mark, "name").strip()[:160]
        note = child_text(mark, "description").strip()[:500]
        for geom in mark.iter():
            kind = local_name(geom)
            if kind in ("Point", "LineString"):
                fields = (
                    token.split(",") for token in child_text(geom, "coordinates").split()
                )
            elif geom.tag == "{http://www.google.com/kml/ext/2.2}Track":
                fields = (
                    (child.text or "").split() for child in geom
                    if child.tag == "{http://www.google.com/kml/ext/2.2}coord"
                )
            else:
                continue

            points = []
            for parts in fields:
                point = coordinate(parts)
                if point is None:
                    invalid += 1
                    continue
                if kind == "Point":
                    if len(stations) >= 500:
                        raise HTTPException(413, "单次导入最多支持 500 个站点")
                    stations.append({
                        "name": title or f"站点 {len(stations) + 1}",
                        "note": note,
                        **point,
                    })
                    break
                points.append(point)
                total_track_points += 1
                if total_track_points > 50_000:
                    raise HTTPException(413, "单次导入最多支持 50,000 个轨迹点")
            if kind != "Point" and points:
                if len(tracks) >= 500:
                    raise HTTPException(413, "单次导入最多支持 500 条轨迹")
                tracks.append({
                    "name": title or f"轨迹 {len(tracks) + 1}",
                    "note": note,
                    "point_count": len(points),
                    "points": points,
                })

    if not tracks and not stations:
        raise HTTPException(400, "未找到带有效坐标的轨迹或站点")
    return tracks, stations, invalid
