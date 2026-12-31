"""坐标系声明与转换单元测试。"""
from __future__ import annotations

import math

import pytest

from demo import coords
from demo.coords import CoordError

BASE_WGS84 = (116.3912, 39.9067)  # 北京天安门附近（示例点）


def test_normalize_source_aliases():
    assert coords.normalize_source(None) == "wgs84"
    assert coords.normalize_source("") == "wgs84"
    assert coords.normalize_source(" WGS-84 ") == "wgs84"
    assert coords.normalize_source("GCJ-02") == "gcj02"
    assert coords.normalize_source("bd_09") == "bd09"
    assert coords.normalize_source("EPSG:4326") == "wgs84"
    assert coords.normalize_source("EPSG:32650") == "epsg:32650"


@pytest.mark.parametrize("value", ["mars", "epsg:abc", "epsg:10", "epsg:9999999", "utm50n"])
def test_normalize_source_rejects_unknown(value):
    with pytest.raises(CoordError):
        coords.normalize_source(value)


def test_is_geographic():
    assert coords.is_geographic("wgs84")
    assert coords.is_geographic("gcj02")
    assert coords.is_geographic("bd09")
    assert not coords.is_geographic("epsg:32650")


def test_wgs84_passthrough_round_trip():
    lon, lat = coords.to_wgs84(*BASE_WGS84, "wgs84")
    assert (lon, lat) == BASE_WGS84


def test_gcj02_round_trip_within_one_centimeter():
    lon, lat = BASE_WGS84
    g_lon, g_lat = coords.wgs84_to_gcj02(lon, lat)
    # 北京一带 GCJ-02 相对 WGS84 的偏移约数百米，必须真实发生
    assert abs(g_lon - lon) > 0.003
    assert abs(g_lat - lat) > 0.0008
    back_lon, back_lat = coords.gcj02_to_wgs84(g_lon, g_lat)
    assert abs(back_lon - lon) < 1e-6  # 1e-6 度 ≈ 0.1 米
    assert abs(back_lat - lat) < 1e-6


def test_gcj02_outside_china_is_unchanged():
    paris = (2.3522, 48.8566)
    assert coords.gcj02_to_wgs84(*paris) == paris
    assert coords.wgs84_to_gcj02(*paris) == paris


def test_bd09_round_trip():
    lon, lat = BASE_WGS84
    g_lon, g_lat = coords.wgs84_to_gcj02(lon, lat)
    b_lon, b_lat = coords.gcj02_to_bd09(g_lon, g_lat)
    back_g = coords.bd09_to_gcj02(b_lon, b_lat)
    assert abs(back_g[0] - g_lon) < 1e-6
    assert abs(back_g[1] - g_lat) < 1e-6
    back_lon, back_lat = coords.to_wgs84(b_lon, b_lat, "bd09")
    assert abs(back_lon - lon) < 1e-6
    assert abs(back_lat - lat) < 1e-6


def test_validate_source_accepts_builtin():
    for source in ("wgs84", "gcj02", "bd09"):
        coords.validate_source(source)


def test_validate_source_rejects_unknown_epsg():
    pyproj = pytest.importorskip("pyproj")
    assert pyproj is not None
    with pytest.raises(CoordError):
        coords.validate_source("epsg:999999")


def test_epsg_projected_coordinates_to_wgs84():
    pytest.importorskip("pyproj")
    from pyproj import Transformer

    forward = Transformer.from_crs("EPSG:4326", "EPSG:32650", always_xy=True)
    x, y = forward.transform(*BASE_WGS84)
    lon, lat = coords.to_wgs84(x, y, "epsg:32650")
    assert abs(lon - BASE_WGS84[0]) < 1e-5
    assert abs(lat - BASE_WGS84[1]) < 1e-5


def test_epsg_transform_non_finite_raises():
    pytest.importorskip("pyproj")
    with pytest.raises(CoordError):
        coords.to_wgs84(float("nan"), 0.0, "epsg:3857")
    with pytest.raises(CoordError):
        coords.to_wgs84(float("inf"), 0.0, "epsg:3857")


def test_transformer_is_cached():
    pytest.importorskip("pyproj")
    first = coords._transformer("epsg:3857")
    second = coords._transformer("epsg:3857")
    assert first is second
    assert math.isfinite(first.transform(0, 0)[0])
