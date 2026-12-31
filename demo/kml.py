"""KML/KMZ 奥维导入解析。后端2 负责。

支持：
- 几何：``Point``（站点）、``LineString``（轨迹）、``gx:Track``（带逐点时间的轨迹）、
  ``gx:MultiTrack``（其子 ``gx:Track`` 会被逐个解析）；
- 时间：Placemark 级 ``TimeStamp/when``、``TimeSpan/begin|end``；``gx:Track`` 的
  ``<when>`` 与 ``<gx:coord>`` 按序号配对。缺失/无法解析时标「待补录」，不猜时间；
- 坐标：按上传声明的源坐标系（wgs84/gcj02/bd09/EPSG:<code>）统一转为 WGS84；无效坐标
  与无法解析的时间分别计数，无效坐标不参与上图。
"""
from __future__ import annotations

import io
import math
import re
import zipfile
from xml.etree import ElementTree as ET

from fastapi import HTTPException

from . import coords
from .times import TIME_INVALID, TIME_MISSING, TIME_OK, normalize_iso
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

MAX_STATIONS = 500
MAX_TRACKS = 500
MAX_TRACK_POINTS = 50_000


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


def coordinate(fields, source="wgs84"):
    """解析单个 KML 坐标三元组并转 WGS84；无效返回 None。"""
    if len(fields) not in (2, 3):
        return None
    try:
        lon, lat = float(fields[0]), float(fields[1])
        alt = float(fields[2]) if len(fields) == 3 else None
    except ValueError:
        return None
    if not (math.isfinite(lon) and math.isfinite(lat)):
        return None
    if alt is not None and not math.isfinite(alt):
        return None
    # 地理坐标系先做源范围检查，再转换；投影坐标系（EPSG:xxxx）先转换再检查范围。
    if coords.is_geographic(source) and not (-180 <= lon <= 180 and -90 <= lat <= 90):
        return None
    try:
        lon, lat = coords.to_wgs84(lon, lat, source)
    except (coords.CoordError, OverflowError, ZeroDivisionError):
        return None
    if not (math.isfinite(lon) and math.isfinite(lat)):
        return None
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        return None
    return {"lon": round(lon, 7), "lat": round(lat, 7), "alt": alt}


def _placemark_time(mark):
    """Placemark 级时间：TimeStamp/when 优先，其次 TimeSpan/begin、TimeSpan/end。"""
    for child in mark:
        if local_name(child) != "TimeStamp":
            continue
        raw = child_text(child, "when").strip()
        if raw:
            parsed = normalize_iso(raw)
            return (parsed, TIME_OK) if parsed else (None, TIME_INVALID)
    for child in mark:
        if local_name(child) != "TimeSpan":
            continue
        for tag in ("begin", "end"):
            raw = child_text(child, tag).strip()
            if raw:
                parsed = normalize_iso(raw)
                return (parsed, TIME_OK) if parsed else (None, TIME_INVALID)
    return None, TIME_MISSING


def _placemark_span(mark):
    """轨迹的 Placemark 级时间范围：TimeStamp 优先，其次 TimeSpan 的 begin/end 各自解析。

    返回 ``(start_time, end_time, time_status)``；TimeSpan 任一端存在但无法解析时整段标
    TIME_INVALID，不拿另一端猜补。
    """
    for child in mark:
        if local_name(child) != "TimeStamp":
            continue
        raw = child_text(child, "when").strip()
        if raw:
            parsed = normalize_iso(raw)
            return (parsed, parsed, TIME_OK) if parsed else (None, None, TIME_INVALID)
    for child in mark:
        if local_name(child) != "TimeSpan":
            continue
        begin_raw = child_text(child, "begin").strip()
        end_raw = child_text(child, "end").strip()
        if not begin_raw and not end_raw:
            continue
        start = normalize_iso(begin_raw) if begin_raw else None
        end = normalize_iso(end_raw) if end_raw else None
        if (begin_raw and start is None) or (end_raw and end is None):
            return None, None, TIME_INVALID
        return start, end, TIME_OK
    return None, None, TIME_MISSING


def _track_span(points, placemark_start, placemark_end, placemark_status):
    """汇总轨迹时间：逐点时间首末非空值优先；没有任何逐点时间时退回 Placemark 级时间范围。"""
    times = [point["time"] for point in points if point.get("time")]
    if times:
        return times[0], times[-1], TIME_OK
    if placemark_start or placemark_end:
        return placemark_start, placemark_end, TIME_OK
    return None, None, placemark_status if placemark_status == TIME_INVALID else TIME_MISSING


def parse_route(data, coord_sys="wgs84"):
    """解析 KML 字节串。

    返回 ``(tracks, stations, invalid_coordinates, invalid_times)``。
    """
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
    invalid_time = 0
    total_track_points = 0

    def add_track(name, note, points, start_time, end_time, time_status):
        nonlocal total_track_points
        if len(tracks) >= MAX_TRACKS:
            raise HTTPException(413, f"单次导入最多支持 {MAX_TRACKS} 条轨迹")
        tracks.append({
            "name": name or f"轨迹 {len(tracks) + 1}",
            "note": note,
            "point_count": len(points),
            "points": points,
            "start_time": start_time,
            "end_time": end_time,
            "time_status": time_status,
        })

    for mark in root.iter():
        if local_name(mark) != "Placemark":
            continue
        title = child_text(mark, "name").strip()[:160]
        note = child_text(mark, "description").strip()[:500]
        mark_time, mark_time_status = _placemark_time(mark)
        span_start, span_end, span_status = _placemark_span(mark)

        for geom in mark.iter():
            kind = local_name(geom)
            if kind == "Point":
                tokens = child_text(geom, "coordinates").split()
                if not tokens:
                    invalid += 1
                    continue
                for token in tokens:
                    point = coordinate(token.split(","), coord_sys)
                    if point is None:
                        invalid += 1
                        continue
                    if len(stations) >= MAX_STATIONS:
                        raise HTTPException(413, f"单次导入最多支持 {MAX_STATIONS} 个站点")
                    stations.append({
                        "name": title or f"站点 {len(stations) + 1}",
                        "note": note,
                        "lon": point["lon"],
                        "lat": point["lat"],
                        "alt": point["alt"],
                        "time": mark_time,
                        "time_status": mark_time_status,
                    })
                    break

            elif kind == "LineString":
                tokens = child_text(geom, "coordinates").split()
                if not tokens:
                    invalid += 1
                    continue
                points = []
                for token in tokens:
                    point = coordinate(token.split(","), coord_sys)
                    if point is None:
                        invalid += 1
                        continue
                    total_track_points += 1
                    if total_track_points > MAX_TRACK_POINTS:
                        raise HTTPException(413, f"单次导入最多支持 {MAX_TRACK_POINTS:,} 个轨迹点")
                    points.append({**point, "time": None})
                if points:
                    start, end, status = _track_span(points, span_start, span_end, span_status)
                    add_track(title, note, points, start, end, status)

            elif kind == "Track":
                # gx:Track：<when> 与 <gx:coord> 按序号配对（KML 允许先列全部 when 再列 coord）。
                whens = [
                    (child.text or "").strip()
                    for child in geom if local_name(child) == "when"
                ]
                coord_tokens = [
                    (child.text or "").split()
                    for child in geom if local_name(child) == "coord"
                ]
                if not coord_tokens:
                    invalid += 1
                    continue
                points = []
                for index, token in enumerate(coord_tokens):
                    if index < len(whens) and whens[index]:
                        parsed = normalize_iso(whens[index])
                        if parsed is None:
                            invalid_time += 1
                        point_time = parsed
                    else:
                        point_time = None
                    point = coordinate(token, coord_sys)
                    if point is None:
                        invalid += 1
                        continue
                    total_track_points += 1
                    if total_track_points > MAX_TRACK_POINTS:
                        raise HTTPException(413, f"单次导入最多支持 {MAX_TRACK_POINTS:,} 个轨迹点")
                    points.append({**point, "time": point_time})
                # 多出来的 <when> 没有对应坐标：只统计无法解析的，不凭空造点。
                for extra in whens[len(coord_tokens):]:
                    if extra and normalize_iso(extra) is None:
                        invalid_time += 1
                if points:
                    start, end, status = _track_span(points, span_start, span_end, span_status)
                    if status != TIME_OK and any(tok and normalize_iso(tok) is None for tok in whens):
                        status = TIME_INVALID
                    add_track(title, note, points, start, end, status)

    if not tracks and not stations:
        raise HTTPException(400, "未找到带有效坐标的轨迹或站点")
    return tracks, stations, invalid, invalid_time
