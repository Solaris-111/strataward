"""坐标系声明与到 WGS84 的转换。后端2 负责。

支持：
- ``wgs84``（默认，等于 EPSG:4326）：直通；
- ``gcj02``：国测局加密坐标（高德/腾讯/奥维导出可选），纯算法逆解到 WGS84；
- ``bd09``：百度坐标，经 GCJ-02 逆解到 WGS84；
- ``EPSG:<code>``：投影/地理坐标系，需要可选依赖 pyproj，未安装时明确报错。

约定：入库坐标一律 WGS84；转换失败或结果越界由调用方计入无效坐标，不猜。
"""
from __future__ import annotations

import math
import re
from functools import lru_cache

PI = math.pi
A = 6378245.0
EE = 0.00669342162296594323

_ALIASES = {
    "wgs84": "wgs84",
    "wgs-84": "wgs84",
    "wgs_84": "wgs84",
    "epsg:4326": "wgs84",
    "gcj02": "gcj02",
    "gcj-02": "gcj02",
    "gcj_02": "gcj02",
    "bd09": "bd09",
    "bd-09": "bd09",
    "bd_09": "bd09",
}
_EPSG_PATTERN = re.compile(r"^epsg:(\d{1,6})$")


class CoordError(ValueError):
    """坐标系声明或坐标转换错误。"""


def normalize_source(value: str | None) -> str:
    """规范化上传时声明的源坐标系；不支持时抛 CoordError。"""
    raw = (value or "wgs84").strip().lower()
    if raw in _ALIASES:
        return _ALIASES[raw]
    match = _EPSG_PATTERN.match(raw)
    if match:
        code = int(match.group(1))
        if 1024 <= code <= 999999:
            return f"epsg:{code}"
    raise CoordError("不支持的坐标系：请使用 wgs84、gcj02、bd09 或 EPSG:<code>")


def is_geographic(source: str) -> bool:
    return source in ("wgs84", "gcj02", "bd09")


def _out_of_china(lon: float, lat: float) -> bool:
    return not (72.004 <= lon <= 137.8347 and 0.8293 <= lat <= 55.8271)


def _transform_lat(x: float, y: float) -> float:
    ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * PI) + 20.0 * math.sin(2.0 * x * PI)) * 2.0 / 3.0
    ret += (20.0 * math.sin(y * PI) + 40.0 * math.sin(y / 3.0 * PI)) * 2.0 / 3.0
    ret += (160.0 * math.sin(y / 12.0 * PI) + 320.0 * math.sin(y * PI / 30.0)) * 2.0 / 3.0
    return ret


def _transform_lon(x: float, y: float) -> float:
    ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * PI) + 20.0 * math.sin(2.0 * x * PI)) * 2.0 / 3.0
    ret += (20.0 * math.sin(x * PI) + 40.0 * math.sin(x / 3.0 * PI)) * 2.0 / 3.0
    ret += (150.0 * math.sin(x / 12.0 * PI) + 300.0 * math.sin(x / 30.0 * PI)) * 2.0 / 3.0
    return ret


def wgs84_to_gcj02(lon: float, lat: float) -> tuple[float, float]:
    if _out_of_china(lon, lat):
        return lon, lat
    dlat = _transform_lat(lon - 105.0, lat - 35.0)
    dlon = _transform_lon(lon - 105.0, lat - 35.0)
    radlat = lat / 180.0 * PI
    magic = math.sin(radlat)
    magic = 1 - EE * magic * magic
    sqrtmagic = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((A * (1 - EE)) / (magic * sqrtmagic) * PI)
    dlon = (dlon * 180.0) / (A / sqrtmagic * math.cos(radlat) * PI)
    return lon + dlon, lat + dlat


def gcj02_to_wgs84(lon: float, lat: float) -> tuple[float, float]:
    """迭代逆解（精度远优于 1e-7 度 ≈ 1 厘米）。中国境外不偏移。"""
    if _out_of_china(lon, lat):
        return lon, lat
    w_lon, w_lat = lon, lat
    for _ in range(40):
        g_lon, g_lat = wgs84_to_gcj02(w_lon, w_lat)
        d_lon = g_lon - lon
        d_lat = g_lat - lat
        w_lon -= d_lon
        w_lat -= d_lat
        if abs(d_lon) < 1e-10 and abs(d_lat) < 1e-10:
            break
    return w_lon, w_lat


def gcj02_to_bd09(lon: float, lat: float) -> tuple[float, float]:
    z = math.sqrt(lon * lon + lat * lat) + 0.00002 * math.sin(lat * PI * 3000.0 / 180.0)
    theta = math.atan2(lat, lon) + 0.000003 * math.cos(lon * PI * 3000.0 / 180.0)
    return z * math.cos(theta) + 0.0065, z * math.sin(theta) + 0.006


def bd09_to_gcj02(lon: float, lat: float) -> tuple[float, float]:
    x = lon - 0.0065
    y = lat - 0.006
    z = math.sqrt(x * x + y * y) - 0.00002 * math.sin(y * PI * 3000.0 / 180.0)
    theta = math.atan2(y, x) - 0.000003 * math.cos(x * PI * 3000.0 / 180.0)
    return z * math.cos(theta), z * math.sin(theta)


def bd09_to_wgs84(lon: float, lat: float) -> tuple[float, float]:
    g_lon, g_lat = bd09_to_gcj02(lon, lat)
    return gcj02_to_wgs84(g_lon, g_lat)


@lru_cache(maxsize=16)
def _transformer(source: str):
    try:
        from pyproj import Transformer
    except ImportError as exc:  # 可选依赖
        raise CoordError(
            f"服务器未安装 pyproj，无法转换 {source}；请改用 wgs84/gcj02/bd09 或安装 pyproj"
        ) from exc
    try:
        return Transformer.from_crs(source.upper(), "EPSG:4326", always_xy=True)
    except Exception as exc:  # pyproj 对非法 EPSG 会抛 CRSError
        raise CoordError(f"无法识别坐标系 {source}") from exc


def validate_source(source: str) -> None:
    """在解析前确认坐标系可用（EPSG 需要已安装 pyproj 且能被识别）。"""
    if source in ("wgs84", "gcj02", "bd09"):
        return
    _transformer(source)


def to_wgs84(lon: float, lat: float, source: str) -> tuple[float, float]:
    """把 source 坐标系下的 (lon, lat) 转到 WGS84；失败抛 CoordError。"""
    if source == "wgs84":
        return lon, lat
    if source == "gcj02":
        return gcj02_to_wgs84(lon, lat)
    if source == "bd09":
        return bd09_to_wgs84(lon, lat)
    transformer = _transformer(source)
    try:
        x, y = transformer.transform(lon, lat)
    except Exception as exc:
        raise CoordError(f"{source} 坐标转换失败") from exc
    if not (math.isfinite(x) and math.isfinite(y)):
        raise CoordError(f"{source} 坐标转换结果无效")
    return float(x), float(y)
